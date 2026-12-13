import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from frame_tools import Ajustes, analizar, exportar_lote, preparar_imagen


class RecorteTests(unittest.TestCase):
    def setUp(self):
        self.temporal = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporal.cleanup)
        self.base = Path(self.temporal.name)

    def guardar(self, nombre, medidas, rectangulos):
        imagen = Image.new("RGBA", medidas)
        dibujo = ImageDraw.Draw(imagen)
        for rect in rectangulos:
            dibujo.rectangle(rect, fill=(14, 150, 210, 131))
        ruta = self.base / nombre
        imagen.save(ruta)
        return ruta

    def test_frames_ordenados_en_filas_con_alfa_original(self):
        ruta = self.guardar("demo.png", (100, 75),
            [(6, 8, 20, 24), (46, 10, 63, 24), (7, 43, 21, 60), (45, 44, 61, 60)])
        imagen, frames, _ = analizar(ruta, Ajustes())
        self.assertEqual([f.contenido for f in frames],
            [(6, 8, 21, 25), (46, 10, 64, 25), (7, 43, 22, 61), (45, 44, 62, 61)])
        self.assertEqual(imagen.getpixel((10, 10)), (14, 150, 210, 131))

    def test_fondo_opaco_exterior_y_mismos_colores_en_el_interior(self):
        imagen = Image.new("RGB", (40, 30), (230, 220, 220))
        dibujo = ImageDraw.Draw(imagen)
        dibujo.rectangle((5, 5, 25, 24), fill="#36384a")
        dibujo.rectangle((10, 10, 15, 14), fill=(230, 220, 220))
        salida, _ = preparar_imagen(imagen, "Automático", 10)
        self.assertEqual(salida.getpixel((0, 0))[3], 0)
        self.assertEqual(salida.getpixel((12, 12)), (230, 220, 220, 255))
        self.assertEqual(salida.getbbox(), (5, 5, 26, 25))

    def test_cuadricula_separa_frames_en_contacto_y_conserva_coordenadas(self):
        ruta = self.guardar("pegados.png", (38, 18), [(2, 3, 20, 16), (21, 3, 36, 16)])
        _, frames, _ = analizar(ruta, Ajustes(celda=(18, 18), margen=(2, 0)))
        self.assertEqual([f.zona for f in frames], [(2, 0, 20, 18), (20, 0, 38, 18)])
        self.assertEqual([f.contenido for f in frames], [(2, 3, 20, 17), (20, 3, 37, 17)])

    def test_lote_lienzo_uniforme_y_exclusion(self):
        primera = self.guardar("hoja2.png", (48, 32), [(2, 3, 12, 17), (19, 2, 32, 18)])
        segunda = self.guardar("hoja10.png", (48, 32), [(5, 6, 15, 28)])
        argumentos = ([(primera, (0,)), (segunda, None)], self.base, Ajustes(), "Lienzo uniforme", 2)
        raiz, total, avisos = exportar_lote(*argumentos)
        self.assertEqual(total, 2)
        self.assertFalse(avisos)
        self.assertFalse((raiz / "hoja2" / "002.png").exists())
        for hoja in (primera, segunda):
            carpeta = raiz / hoja.stem
            with Image.open(carpeta / "001.png") as imagen:
                self.assertEqual(imagen.size, (15, 27))
                self.assertEqual(imagen.getchannel("A").getextrema(), (0, 131))
                self.assertEqual(imagen.getbbox()[3], 25)
            datos = json.loads((carpeta / "frames.json").read_text(encoding="utf-8"))
            self.assertEqual(datos["hoja"], hoja.name)
            self.assertEqual(datos["frames"][0]["archivo"], "001.png")
        siguiente, *_ = exportar_lote(*argumentos)
        self.assertNotEqual(raiz, siguiente)

    def test_informa_hoja_vacia_sin_crear_exportacion(self):
        ruta = self.guardar("vacia.png", (32, 32), [])
        destino, cantidad, avisos = exportar_lote([(ruta, None)], self.base, Ajustes(), "Recorte ajustado", 0)
        self.assertIsNone(destino)
        self.assertEqual(cantidad, 0)
        self.assertEqual(len(avisos), 1)
