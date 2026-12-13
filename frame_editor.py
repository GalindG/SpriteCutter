"""Ventana principal de selección y procesamiento de hojas de sprites."""

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from frame_tools import Ajustes, EXTENSIONES, analizar, exportar_lote, orden_natural


FONDO = "#141922"
SUPERFICIE = "#202935"
TEXTO = "#edf1f7"
SUAVE = "#aab7ca"
ACENTO = "#81dfbc"


class EditorFrames:
    def __init__(self, root, abrir_rig):
        self.root = root
        self.abrir_rig = abrir_rig
        self.hojas = []
        self.revisiones = {}
        self.ruta = None
        self.imagen = None
        self.frames = []
        self.incluidos = []
        self.ajustes_vista = None
        self.mensajes = queue.Queue()
        self.ocupado = False
        self.redibujo = None
        self.foto = None
        self.transformacion = None

        root.title("SpriteCutter")
        root.geometry("1170x730")
        root.minsize(820, 625)
        self.modo = tk.StringVar(value="Figuras")
        self.fondo = tk.StringVar(value="Automático")
        self.tolerancia = tk.StringVar(value="24")
        self.unir = tk.StringVar(value="1")
        self.area = tk.StringVar(value="6")
        self.ancho = tk.StringVar(value="64")
        self.alto = tk.StringVar(value="64")
        self.espacio = tk.StringVar(value="0")
        self.margen_x = tk.StringVar(value="0")
        self.margen_y = tk.StringVar(value="0")
        self.salida = tk.StringVar(value="Lienzo uniforme")
        self.relleno = tk.StringVar(value="0")
        self.estado = tk.StringVar(value="Abre una o varias hojas para detectar sus figuras.")
        self.titulo = tk.StringVar(value="Vista previa")
        self.seleccion = tk.StringVar(value="")
        self._estilos()
        self._construir()
        root.bind("<Control-o>", lambda _: self.abrir_archivos())

    def _estilos(self):
        estilo = ttk.Style(self.root)
        if "clam" in estilo.theme_names():
            estilo.theme_use("clam")
        estilo.configure("Frames.TFrame", background=FONDO)
        estilo.configure("Sidebar.TFrame", background=SUPERFICIE)
        estilo.configure("Frames.TLabel", background=FONDO, foreground=TEXTO, font=("Segoe UI", 10))
        estilo.configure("Titulo.Frames.TLabel", font=("Segoe UI Semibold", 18))
        estilo.configure("Ayuda.Frames.TLabel", foreground=SUAVE)
        estilo.configure("Sidebar.TLabel", background=SUPERFICIE, foreground=TEXTO, font=("Segoe UI", 9))
        estilo.configure("Seccion.Sidebar.TLabel", foreground=ACENTO, font=("Segoe UI Semibold", 10))
        estilo.configure("Frames.TButton", background=SUPERFICIE, foreground=TEXTO, padding=(9, 6))
        estilo.map("Frames.TButton", background=[("active", "#344559")],
                   foreground=[("disabled", "#778598")])
        estilo.configure("Primario.Frames.TButton", background=ACENTO, foreground="#142a23",
                         font=("Segoe UI Semibold", 10))
        estilo.map("Primario.Frames.TButton", background=[("active", "#adf2d4"), ("disabled", "#34544c")])

    def _construir(self):
        contenido = ttk.Frame(self.root, padding=14, style="Frames.TFrame")
        contenido.pack(fill="both", expand=True)
        barra = ttk.Frame(contenido, style="Frames.TFrame")
        barra.pack(fill="x", pady=(0, 11))
        ttk.Label(barra, text="SpriteCutter", style="Titulo.Frames.TLabel").pack(side="left", padx=(0, 15))
        ttk.Button(barra, text="Abrir hojas…", command=self.abrir_archivos,
                   style="Primario.Frames.TButton").pack(side="left", padx=4)
        ttk.Button(barra, text="Abrir carpeta…", command=self.abrir_carpeta,
                   style="Frames.TButton").pack(side="left", padx=4)
        ttk.Button(barra, text="Editor de partes y pivotes", command=self.abrir_rig,
                   style="Frames.TButton").pack(side="right")

        cuerpo = ttk.Frame(contenido, style="Frames.TFrame")
        cuerpo.pack(fill="both", expand=True)
        cuerpo.columnconfigure(1, weight=1)
        cuerpo.rowconfigure(0, weight=1)
        biblioteca = ttk.Frame(cuerpo, padding=9, style="Sidebar.TFrame")
        biblioteca.grid(row=0, column=0, sticky="ns", padx=(0, 9))
        ttk.Label(biblioteca, text="Hojas", style="Seccion.Sidebar.TLabel").pack(anchor="w", pady=(0, 8))
        hojas = ttk.Frame(biblioteca, style="Sidebar.TFrame")
        hojas.pack(fill="both", expand=True)
        self.lista = tk.Listbox(hojas, width=19, bg=SUPERFICIE, fg=TEXTO,
                               selectbackground="#375a50", selectforeground=TEXTO,
                               font=("Segoe UI", 10), borderwidth=0, highlightthickness=0,
                               exportselection=False, activestyle="none")
        scroll = ttk.Scrollbar(hojas, orient="vertical", command=self.lista.yview)
        self.lista.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.lista.pack(side="left", fill="both", expand=True)
        self.lista.bind("<<ListboxSelect>>", self._cambiar_hoja)
        ttk.Button(biblioteca, text="Quitar de la lista", style="Frames.TButton",
                   command=self.quitar_hoja).pack(fill="x", pady=(8, 0))

        vista = ttk.Frame(cuerpo, style="Frames.TFrame")
        vista.grid(row=0, column=1, sticky="nsew")
        ttk.Label(vista, textvariable=self.titulo, style="Frames.TLabel").pack(anchor="w")
        self.canvas = tk.Canvas(vista, bg="#10151e", highlightthickness=0, width=1, height=1)
        self.canvas.pack(fill="both", expand=True, pady=7)
        self.canvas.bind("<Configure>", self._reponer_vista)
        self.canvas.bind("<Button-1>", self._marcar)
        pie_vista = ttk.Frame(vista, style="Frames.TFrame")
        pie_vista.pack(fill="x")
        ttk.Label(pie_vista, textvariable=self.seleccion, style="Ayuda.Frames.TLabel").pack(side="left")
        ttk.Button(pie_vista, text="Incluir todos", style="Frames.TButton",
                   command=self._incluir_todos).pack(side="right")

        lateral = ttk.Frame(cuerpo, padding=10, style="Sidebar.TFrame")
        lateral.grid(row=0, column=2, sticky="nsew", padx=(9, 0))
        lateral.columnconfigure(1, weight=1)
        ttk.Label(lateral, text="Detección", style="Seccion.Sidebar.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))
        modo = self._selector(lateral, 1, "Método", self.modo, ("Figuras", "Cuadrícula"))
        modo.bind("<<ComboboxSelected>>", self._mostrar_cuadricula)
        self._selector(lateral, 2, "Fondo", self.fondo, (
            "Automático", "Transparencia", "Color del borde", "Conservar fondo"))
        self._numero(lateral, 3, "Tolerancia", self.tolerancia)
        self._numero(lateral, 4, "Unir huecos (px)", self.unir)
        self._numero(lateral, 5, "Área mínima", self.area)
        self.controles_grid = ttk.Frame(lateral, style="Sidebar.TFrame")
        self.controles_grid.grid(row=6, column=0, columnspan=2, sticky="ew")
        for i, (titulo, variable) in enumerate((
            ("Ancho de celda", self.ancho), ("Alto de celda", self.alto),
            ("Espacio entre celdas", self.espacio), ("Margen X", self.margen_x), ("Margen Y", self.margen_y)
        )):
            self._numero(self.controles_grid, i, titulo, variable)
        self._mostrar_cuadricula()
        ttk.Button(lateral, text="Volver a detectar", style="Frames.TButton",
                   command=self.detectar).grid(row=7, column=0, columnspan=2, sticky="ew", pady=(7, 12))

        ttk.Label(lateral, text="Exportación · PNG", style="Seccion.Sidebar.TLabel").grid(
            row=8, column=0, columnspan=2, sticky="w", pady=(0, 6))
        self._selector(lateral, 9, "Tamaño", self.salida, (
            "Lienzo uniforme", "Recorte ajustado", "Conservar celda"))
        self._numero(lateral, 10, "Relleno (px)", self.relleno)
        self.boton_hoja = ttk.Button(lateral, text="Exportar esta hoja…", style="Frames.TButton",
                                    command=lambda: self._exportar(False))
        self.boton_hoja.grid(row=11, column=0, columnspan=2, sticky="ew", pady=(9, 5))
        self.boton_todas = ttk.Button(lateral, text="Exportar todas…", style="Primario.Frames.TButton",
                                     command=lambda: self._exportar(True))
        self.boton_todas.grid(row=12, column=0, columnspan=2, sticky="ew")
        ttk.Label(contenido, textvariable=self.estado, style="Ayuda.Frames.TLabel", wraplength=770).pack(
            anchor="w", pady=(10, 0))
        self._acciones()

    @staticmethod
    def _selector(padre, fila, nombre, var, valores):
        ttk.Label(padre, text=nombre, style="Sidebar.TLabel").grid(row=fila, column=0, sticky="w", padx=(0, 7))
        control = ttk.Combobox(padre, width=15, textvariable=var, values=valores, state="readonly")
        control.grid(row=fila, column=1, sticky="ew", pady=2)
        return control

    @staticmethod
    def _numero(padre, fila, nombre, var):
        ttk.Label(padre, text=nombre, style="Sidebar.TLabel").grid(row=fila, column=0, sticky="w", padx=(0, 7))
        ttk.Entry(padre, width=5, textvariable=var).grid(row=fila, column=1, sticky="w", pady=2)

    def _mostrar_cuadricula(self, _=None):
        if self.modo.get() == "Cuadrícula":
            self.controles_grid.grid()
        else:
            self.controles_grid.grid_remove()

    @staticmethod
    def _valor(variable, nombre, minimo, maximo):
        try:
            valor = int(variable.get())
        except ValueError:
            valor = minimo - 1
        if not minimo <= valor <= maximo:
            raise ValueError(f"{nombre} debe estar entre {minimo} y {maximo}.")
        return valor

    def _ajustes(self):
        valor = self._valor
        grid = self.modo.get() == "Cuadrícula"
        return Ajustes(
            self.fondo.get(), valor(self.tolerancia, "Tolerancia", 0, 255),
            valor(self.unir, "Unir huecos", 0, 256), valor(self.area, "Área mínima", 1, 65536),
            (valor(self.ancho, "Ancho", 1, 8192), valor(self.alto, "Alto", 1, 8192)) if grid else (),
            (valor(self.margen_x, "Margen X", 0, 8192), valor(self.margen_y, "Margen Y", 0, 8192)) if grid else (0, 0),
            valor(self.espacio, "Espacio", 0, 8192) if grid else 0)

    def abrir_archivos(self):
        rutas = filedialog.askopenfilenames(parent=self.root, title="Abrir hojas de sprites",
            filetypes=[("Imágenes", " ".join(f"*{x}" for x in sorted(EXTENSIONES))), ("Todos", "*")])
        self._agregar(Path(ruta) for ruta in rutas)

    def abrir_carpeta(self):
        ruta = filedialog.askdirectory(parent=self.root, title="Añadir hojas de una carpeta")
        if not ruta:
            return
        try:
            self._agregar(p for p in Path(ruta).iterdir() if p.is_file() and p.suffix.lower() in EXTENSIONES)
        except OSError as exc:
            self.estado.set(str(exc))

    def _agregar(self, rutas):
        rutas = list(dict.fromkeys(p.resolve() for p in rutas if p.suffix.lower() in EXTENSIONES))
        nuevos = sorted(set(rutas).difference(self.hojas), key=lambda p: orden_natural(p.name))
        if not nuevos:
            return
        indice = len(self.hojas)
        self.hojas.extend(nuevos)
        for ruta in nuevos:
            self.lista.insert("end", ruta.name)
        self.lista.selection_clear(0, "end")
        self.lista.selection_set(indice)
        self.lista.see(indice)
        self._cambiar_hoja()

    def quitar_hoja(self):
        seleccion = self.lista.curselection()
        if not seleccion:
            return
        indice = seleccion[0]
        ruta = self.hojas.pop(indice)
        self.revisiones.pop(ruta, None)
        self.lista.delete(indice)
        if self.hojas:
            self.lista.selection_set(min(indice, len(self.hojas) - 1))
        self._cambiar_hoja()

    def _cambiar_hoja(self, _=None):
        seleccion = self.lista.curselection()
        self.ruta = self.hojas[seleccion[0]] if seleccion else None
        self.titulo.set(self.ruta.name if self.ruta else "Vista previa")
        self.detectar()

    def detectar(self):
        self.imagen, self.frames, self.incluidos, self.ajustes_vista = None, [], [], None
        if self.ruta:
            try:
                ajustes = self._ajustes()
                self.imagen, self.frames, fondo = analizar(self.ruta, ajustes)
                self.ajustes_vista = ajustes
                guardado = self.revisiones.get(self.ruta)
                if guardado and guardado[0] == ajustes:
                    self.incluidos = [i for i in guardado[1] if i < len(self.frames)]
                else:
                    self.incluidos = list(range(len(self.frames)))
                self.estado.set(f"{fondo} · Clic en un marco para incluirlo u omitirlo." if self.frames
                                else f"{fondo} · Ajusta la detección o prueba la cuadrícula.")
            except (OSError, ValueError, Image.DecompressionBombError) as exc:
                self.estado.set(str(exc))
        else:
            self.estado.set("Abre una o varias hojas para detectar sus figuras.")
        self._dibujar()
        self._acciones()

    def _reponer_vista(self, _=None):
        if self.redibujo:
            self.root.after_cancel(self.redibujo)
        self.redibujo = self.root.after(35, self._dibujar)

    def _dibujar(self):
        self.redibujo = None
        self.canvas.delete("all")
        self.transformacion = None
        ancho, alto = self.canvas.winfo_width(), self.canvas.winfo_height()
        self.seleccion.set(f"{len(self.incluidos)} de {len(self.frames)} frames" if self.ruta else "")
        if self.imagen is None:
            self.canvas.create_text(ancho / 2, alto / 2, text="Abre una hoja de sprites",
                                    fill=SUAVE, font=("Segoe UI", 13))
            return
        w, h = self.imagen.size
        escala = max(.001, min(8, (ancho - 20) / w, (alto - 20) / h))
        dw, dh = max(1, round(w * escala)), max(1, round(h * escala))
        x, y = (ancho - dw) // 2, (alto - dh) // 2
        self.transformacion = x, y, dw / w, dh / h
        base = Image.new("RGBA", (dw, dh), "#283342")
        from PIL import ImageDraw
        dibujo = ImageDraw.Draw(base)
        for yy in range(0, dh, 10):
            for xx in range((yy // 10 % 2) * 10, dw, 20):
                dibujo.rectangle((xx, yy, xx + 9, yy + 9), fill="#344352")
        filtro = Image.Resampling.NEAREST if hasattr(Image, "Resampling") else Image.NEAREST
        base.alpha_composite(self.imagen.resize((dw, dh), filtro))
        self.foto = ImageTk.PhotoImage(base)
        self.canvas.create_image(x, y, anchor="nw", image=self.foto)
        numerados = {indice: numero for numero, indice in enumerate(self.incluidos, 1)}
        for i, frame in enumerate(self.frames):
            a, b, c, d = frame.zona
            rect = x + a * dw / w, y + b * dh / h, x + c * dw / w, y + d * dh / h
            numero = numerados.get(i)
            color = ACENTO if numero else "#e3a180"
            self.canvas.create_rectangle(rect, width=2, outline=color, dash=() if numero else (4, 3))
            if numero and rect[2] - rect[0] >= 27 and rect[3] - rect[1] >= 20:
                self.canvas.create_rectangle(rect[0], rect[1], rect[0] + 24, rect[1] + 16, fill="#142522", outline="")
                self.canvas.create_text(rect[0] + 12, rect[1] + 8, text=str(numero), fill=color, font=("Segoe UI", 8))

    def _marcar(self, evento):
        if not self.transformacion:
            return
        x, y, sx, sy = self.transformacion
        px, py = (evento.x - x) / sx, (evento.y - y) / sy
        for i, frame in enumerate(self.frames):
            a, b, c, d = frame.zona
            if a <= px < c and b <= py < d:
                if i in self.incluidos:
                    self.incluidos.remove(i)
                else:
                    self.incluidos.append(i)
                    self.incluidos.sort()
                self._guardar_revision()
                break

    def _incluir_todos(self):
        if self.ruta and self.ajustes_vista:
            self.incluidos = list(range(len(self.frames)))
            self._guardar_revision()

    def _guardar_revision(self):
        self.revisiones[self.ruta] = self.ajustes_vista, tuple(self.incluidos)
        self._dibujar()
        self._acciones()

    def _acciones(self):
        self.boton_hoja.configure(state="normal" if self.incluidos and not self.ocupado else "disabled")
        self.boton_todas.configure(state="normal" if self.hojas and not self.ocupado else "disabled")

    def _exportar(self, todas):
        if self.ocupado:
            return
        try:
            ajustes = self._ajustes()
            relleno = self._valor(self.relleno, "Relleno", 0, 256)
        except ValueError as exc:
            self.estado.set(str(exc))
            return
        if self.ajustes_vista != ajustes:
            self.detectar()
        if not todas and not self.incluidos:
            return
        destino = filedialog.askdirectory(parent=self.root, title="Carpeta de exportación")
        if not destino:
            return
        seleccion = []
        for ruta in (self.hojas if todas else [self.ruta]):
            revision = self.revisiones.get(ruta)
            indices = revision[1] if revision and revision[0] == ajustes else None
            seleccion.append((ruta, indices))
        modo = self.salida.get()
        self.ocupado = True
        self._acciones()

        def trabajo():
            try:
                resultado = exportar_lote(seleccion, destino, ajustes, modo, relleno,
                                           lambda fase, archivo: self.mensajes.put(("status", f"{fase} · {archivo}")))
                self.mensajes.put(("result", resultado))
            except (OSError, ValueError, Image.DecompressionBombError) as exc:
                self.mensajes.put(("error", str(exc)))

        threading.Thread(target=trabajo).start()
        self.root.after(100, self._ver_exportacion)

    def _ver_exportacion(self):
        while not self.mensajes.empty():
            evento, valor = self.mensajes.get()
            if evento == "status":
                self.estado.set(valor)
                continue
            self.ocupado = False
            self._acciones()
            if evento == "error":
                self.estado.set(valor)
                messagebox.showerror("Error de exportación", valor, parent=self.root)
                return
            raiz, cantidad, avisos = valor
            texto = f"{cantidad} frames guardados en {raiz}" if raiz else "No se exportaron frames."
            self.estado.set(texto)
            if avisos:
                messagebox.showwarning("Exportación", "\n".join([texto, *avisos[:8]]), parent=self.root)
            return
        self.root.after(100, self._ver_exportacion)
