"""Detección y exportación de frames, independientes de la interfaz."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

EXTENSIONES = {".png", ".webp", ".bmp", ".jpg", ".jpeg", ".tga", ".gif"}


@dataclass(frozen=True)
class Ajustes:
    fondo: str = "Automático"
    tolerancia: int = 24
    unir_huecos: int = 1
    area_minima: int = 6
    celda: tuple = ()
    margen: tuple = (0, 0)
    espacio: int = 0


@dataclass(frozen=True)
class Frame:
    zona: tuple
    contenido: tuple


def orden_natural(nombre):
    return tuple(int(x) if i % 2 else x.casefold()
                 for i, x in enumerate(re.split(r"(\d+)", nombre)))


def preparar_imagen(imagen, modo, tolerancia):
    """Quita únicamente el fondo de color que comunica con el borde."""
    imagen = imagen.convert("RGBA")
    if modo == "Conservar fondo":
        return imagen, "Fondo conservado"
    if modo == "Transparencia" or (modo == "Automático" and imagen.getchannel("A").getextrema()[0] < 255):
        return imagen, "Canal alfa"
    rgb = imagen.convert("RGB")
    ancho, alto = imagen.size
    esquinas = [rgb.getpixel(p) for p in (
        (0, 0), (ancho - 1, 0), (0, alto - 1), (ancho - 1, alto - 1))]

    def coincide(a, b):
        return max(abs(x - y) for x, y in zip(a, b)) <= tolerancia

    color = max(esquinas, key=lambda c: sum(coincide(c, otro) for otro in esquinas))
    diferencia = ImageChops.difference(rgb, Image.new("RGB", imagen.size, color))
    rojo, verde, azul = diferencia.split()
    fondo = ImageChops.lighter(ImageChops.lighter(rojo, verde), azul).point(
        lambda n: 255 if n <= tolerancia else 0)
    if modo == "Automático":
        votos = sum(coincide(color, otro) for otro in esquinas)
        borde = sum(fondo.getpixel((x, y)) == 255
                    for x in range(ancho) for y in (0, alto - 1))
        borde += sum(fondo.getpixel((x, y)) == 255
                     for y in range(1, alto - 1) for x in (0, ancho - 1))
        if votos < 2 or borde * 2 < 2 * ancho + 2 * max(0, alto - 2):
            return imagen, "Fondo variable · prueba la cuadrícula"

    for x in range(ancho):
        for y in (0, alto - 1):
            if fondo.getpixel((x, y)) == 255:
                ImageDraw.floodfill(fondo, (x, y), 128)
    for y in range(1, alto - 1):
        for x in (0, ancho - 1):
            if fondo.getpixel((x, y)) == 255:
                ImageDraw.floodfill(fondo, (x, y), 128)
    quitar = fondo.point(lambda n: 0 if n == 128 else 255)
    imagen.putalpha(ImageChops.multiply(imagen.getchannel("A"), quitar))
    return imagen, "Fondo de borde eliminado"


def franjas(proyeccion, unir):
    """Agrupa tramos visibles separados por un máximo de `unir` píxeles."""
    inicio = ultimo = None
    for i, visible in enumerate(proyeccion):
        if not visible:
            continue
        if ultimo is not None and i - ultimo - 1 > unir:
            yield inicio, ultimo + 1
            inicio = i
        if inicio is None:
            inicio = i
        ultimo = i
    if inicio is not None:
        yield inicio, ultimo + 1


def zonas(mascara, ajustes):
    ancho, alto = mascara.size
    if ajustes.celda:
        w, h = ajustes.celda
        mx, my = ajustes.margen
        for y in range(my, alto - h + 1, h + ajustes.espacio):
            for x in range(mx, ancho - w + 1, w + ajustes.espacio):
                yield x, y, x + w, y + h
        return
    _, filas = mascara.getprojection()
    for arriba, abajo in franjas(filas, ajustes.unir_huecos):
        columnas, _ = mascara.crop((0, arriba, ancho, abajo)).getprojection()
        for izquierda, derecha in franjas(columnas, ajustes.unir_huecos):
            yield izquierda, arriba, derecha, abajo


def analizar(ruta, ajustes):
    with Image.open(ruta) as archivo:
        imagen, fondo = preparar_imagen(archivo, ajustes.fondo, ajustes.tolerancia)
    mascara = imagen.getchannel("A").point(lambda n: 255 if n > 0 else 0)
    frames = []
    for zona in zonas(mascara, ajustes):
        parte = mascara.crop(zona)
        limites = parte.getbbox()
        if limites and parte.histogram()[255] >= ajustes.area_minima:
            x0, y0, x1, y1 = limites
            x, y = zona[:2]
            frames.append(Frame(zona, (x + x0, y + y0, x + x1, y + y1)))
    return imagen, frames, fondo


def tamano(zona):
    x0, y0, x1, y1 = zona
    return x1 - x0, y1 - y0


def carpeta_unica(padre, nombre):
    numero = 1
    while True:
        destino = padre / (nombre if numero == 1 else f"{nombre}-{numero}")
        try:
            destino.mkdir()
            return destino
        except FileExistsError:
            numero += 1


def exportar_lote(hojas, destino, ajustes, modo, relleno, progreso=lambda *_: None):
    """Exporta en carpetas nuevas. Cada entrada guarda índices revisados o None."""
    planes = []
    avisos = []
    for ruta, seleccion in hojas:
        progreso("Detectando", ruta.name)
        try:
            _, frames, _ = analizar(ruta, ajustes)
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            avisos.append(f"{ruta.name}: {exc}")
            continue
        if seleccion is not None:
            frames = [frames[i] for i in seleccion if 0 <= i < len(frames)]
        if not frames:
            avisos.append(f"{ruta.name}: no hay frames seleccionados")
            continue
        planes.append((ruta, frames))
    if not planes:
        return None, 0, avisos

    uniforme = None
    if modo == "Lienzo uniforme":
        medidas = [tamano(f.contenido) for _, frames in planes for f in frames]
        uniforme = (max(w for w, _ in medidas), max(h for _, h in medidas))
    raiz = carpeta_unica(Path(destino), "SpriteCutter")
    total = 0
    for ruta, frames in planes:
        progreso("Exportando", ruta.name)
        try:
            with Image.open(ruta) as archivo:
                imagen, _ = preparar_imagen(archivo, ajustes.fondo, ajustes.tolerancia)
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            avisos.append(f"{ruta.name}: {exc}")
            continue
        directorio = carpeta_unica(raiz, ruta.stem)
        catalogo = []
        for i, frame in enumerate(frames, 1):
            zona = frame.zona if modo == "Conservar celda" else frame.contenido
            recorte = imagen.crop(zona)
            w, h = uniforme or recorte.size
            x = relleno + (w - recorte.width) // 2
            y = relleno + h - recorte.height
            lienzo = Image.new("RGBA", (w + 2 * relleno, h + 2 * relleno))
            lienzo.paste(recorte, (x, y))
            nombre = f"{i:03d}.png"
            lienzo.save(directorio / nombre)
            catalogo.append({"archivo": nombre, "origen": zona, "contenido": frame.contenido,
                             "offset": [x, y], "tamano": lienzo.size})
        (directorio / "frames.json").write_text(
            json.dumps({"hoja": ruta.name, "frames": catalogo}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
        total += len(catalogo)
    return raiz, total, avisos
