#!/usr/bin/env python3
"""
SpriteCutter Pro - Recortador de partes de sprite para rigs esqueléticos (Godot/Spine).
Incluye: Pincel, Borrador, Rectángulo, Auto-Máscara por Umbral, Marcador de Pivote,
         Sistema de Transformación de Máscara (Copiar/Pegar/Voltear/Rotar),
         y Ensamblador de Partes con relleno automático de huecos y selector de variante/sexo.
"""
import ctypes
import json
import os
import re
import sys
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from PIL import Image, ImageDraw, ImageTk, ImageChops, ImageFilter
from collections import deque
from frame_editor import EditorFrames

# --------------------------------------------------------------------------
# CONFIGURACIÓN Y LÓGICA PURA
# --------------------------------------------------------------------------
DEFAULT_CELL_W = 64
DEFAULT_CELL_H = 64
IMG_EXTS = (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif", ".tga")
ANATOMY_KEYWORDS = {"Upper", "Lower", "Left", "Right", "Front", "Back", "Both",
                    "Top", "Bottom", "Inner", "Outer"}

def build_mask(cell_w, cell_h, ops):
    """Construye una máscara 'L' (0/255) a partir de una lista de operaciones de rectángulo."""
    mask = Image.new("L", (cell_w, cell_h), 0)
    draw = ImageDraw.Draw(mask)
    for op in ops:
        color = 255 if op["mode"] == "add" else 0
        x0, y0, x1, y1 = op["x0"], op["y0"], op["x1"], op["y1"]
        x0 = max(0, min(cell_w, x0))
        x1 = max(0, min(cell_w, x1))
        y0 = max(0, min(cell_h, y0))
        y1 = max(0, min(cell_h, y1))
        if x1 > x0 and y1 > y0:
            draw.rectangle([x0, y0, x1 - 1, y1 - 1], fill=color)
    return mask

def crop_cell(image, row, col, cell_w, cell_h):
    """Recorta la celda (row, col) de una imagen."""
    x0 = col * cell_w
    y0 = row * cell_h
    return image.crop((x0, y0, x0 + cell_w, y0 + cell_h))

def apply_mask(cell_img, mask):
    """Aplica la máscara al canal alfa de la celda."""
    cell_img = cell_img.convert("RGBA")
    r, g, b, a = cell_img.split()
    new_a = ImageChops.multiply(a, mask)
    return Image.merge("RGBA", (r, g, b, new_a))

def apply_threshold_mask(cell_img, threshold):
    """Genera una máscara basada en el canal alfa de la imagen."""
    if cell_img.mode != "RGBA":
        cell_img = cell_img.convert("RGBA")
    alpha = cell_img.getchannel("A")
    mask = alpha.point(lambda p: 255 if p >= threshold else 0)
    return mask

def bottom_to_top(y_bottom, cell_h):
    """Convierte un índice/rango medido desde abajo hacia arriba."""
    return cell_h - y_bottom

def batch_apply_template(tmpl, input_dir, output_dir):
    """Aplica una plantilla a todas las imágenes de input_dir."""
    os.makedirs(output_dir, exist_ok=True)
    cw, ch = tmpl["cell_w"], tmpl["cell_h"]
    mask = build_mask(cw, ch, tmpl["ops"])
    saved = 0
    errors = 0
    x0 = tmpl["col"] * cw
    y0 = tmpl["row"] * ch
    mapping_lines = []
    for fname in sorted(os.listdir(input_dir)):
        if not fname.lower().endswith(IMG_EXTS):
            continue
        src = os.path.join(input_dir, fname)
        try:
            img = Image.open(src).convert("RGBA")
        except Exception:
            errors += 1
            continue
        if img.width < x0 + cw or img.height < y0 + ch:
            errors += 1
            continue
        cell = img.crop((x0, y0, x0 + cw, y0 + ch))
        result = apply_mask(cell, mask)
        if tmpl.get("trim"):
            bbox = result.getbbox()
            if bbox:
                result = result.crop(bbox)
        out_name = f"{tmpl['name']}{saved + 1}.png"
        try:
            result.save(os.path.join(output_dir, out_name))
            saved += 1
            mapping_lines.append(f"{out_name}  <-  {fname}")
        except Exception:
            errors += 1
    if mapping_lines:
        try:
            with open(os.path.join(output_dir, "_mapeo_origen.txt"), "w", encoding="utf-8") as f:
                f.write("\n".join(mapping_lines) + "\n")
        except Exception:
            pass
    return saved, errors

def make_checker(w, h, tile=16):
    """Fondo tipo 'ajedrez' para visualizar transparencia."""
    img = Image.new("RGBA", (max(1, w), max(1, h)), (255, 255, 255, 255))
    draw = ImageDraw.Draw(img)
    light = (222, 222, 222, 255)
    for ty in range(0, h, tile):
        for tx in range(0, w, tile):
            if ((tx // tile) + (ty // tile)) % 2 == 0:
                draw.rectangle([tx, ty, tx + tile - 1, ty + tile - 1], fill=light)
    return img

def parse_template_name(name):
    """
    Analiza un nombre de plantilla y extrae:
    - base: nombre base (ej: ArmLeftUpper)
    - variant: variante libre (ej: Skin, Clothes1)
    - gender: sexo (_1, _2, o vacío)
    - direction: dirección (Front, Back, Left, Right, Both)
    """
    directions = ["Front", "Back", "Left", "Right", "Both"]
    direction = None
    for d in directions:
        if name.endswith(d):
            direction = d
            name_without_dir = name[:-len(d)]
            break

    if direction is None:
        return {"base": name, "variant": "", "gender": "", "direction": ""}

    gender_match = re.search(r'_([12])$', name_without_dir)
    if gender_match:
        gender = gender_match.group(1)
        name_without_gender = name_without_dir[:gender_match.start()]
    else:
        gender = ""
        name_without_gender = name_without_dir

    caps_positions = [i for i in range(1, len(name_without_gender))
                      if name_without_gender[i].isupper() and not name_without_gender[i-1].isupper()]

    if caps_positions:
        last_cap = caps_positions[-1]
        candidate_variant = name_without_gender[last_cap:]
        if candidate_variant in ANATOMY_KEYWORDS:
            base = name_without_gender
            variant = ""
        else:
            base = name_without_gender[:last_cap]
            variant = candidate_variant
    else:
        base = name_without_gender
        variant = ""

    return {
        "base": base,
        "variant": variant,
        "gender": gender,
        "direction": direction
    }

# --------------------------------------------------------------------------
# GUI
# --------------------------------------------------------------------------
class SpriteCutterApp:
    def __init__(self, root):
        self.root = root
        self.root.title("SpriteCutter Pro - Rig Body Parts Extractor")
        self.root.geometry("1400x850")
        self.root.minsize(1200, 750)

        self.img = None
        self.img_path = None
        self.cell_w, self.cell_h = DEFAULT_CELL_W, DEFAULT_CELL_H
        self.cols, self.rows = 0, 0
        self.current_cell = {"row": 0, "col": 0}

        self.mask = None
        self.tool = "brush"
        self.brush_size = 5
        self.last_pos = None
        self.rect_start = None

        self.clipboard_mask = None
        self.clipboard_pivot = None

        self.templates = []
        self.active_template = None

        self.zoom = 8
        self.threshold_var = tk.IntVar(value=128)
        self.trim_var = tk.BooleanVar(value=False)
        self.pivot = {"x": 32, "y": 32}

        self._build_ui()
        self._bind_shortcuts()

    def _build_ui(self):
        # TOP BAR
        top = ttk.Frame(self.root, padding=5)
        top.pack(side="top", fill="x")

        ttk.Button(top, text="📂 Cargar Sprite Sheet", command=self.load_image).pack(side="left")
        self.file_label = ttk.Label(top, text="Ninguna imagen cargada", foreground="gray")
        self.file_label.pack(side="left", padx=10)

        ttk.Separator(top, orient="vertical").pack(side="left", fill="y", padx=10)
        ttk.Label(top, text="Celda:").pack(side="left")
        self.cell_w_var = tk.IntVar(value=self.cell_w)
        ttk.Entry(top, textvariable=self.cell_w_var, width=4).pack(side="left")
        ttk.Label(top, text="x").pack(side="left")
        self.cell_h_var = tk.IntVar(value=self.cell_h)
        ttk.Entry(top, textvariable=self.cell_h_var, width=4).pack(side="left")
        ttk.Button(top, text="Aplicar", command=self.apply_cell_size).pack(side="left", padx=5)

        # MAIN LAYOUT
        main_pane = ttk.Panedwindow(self.root, orient="horizontal")
        main_pane.pack(side="top", fill="both", expand=True, padx=5, pady=5)

        # LEFT PANE
        left = ttk.LabelFrame(main_pane, text="Partes del Rig (Plantillas)", padding=5)
        main_pane.add(left, weight=1)

        self.parts_list = tk.Listbox(left, font=("Consolas", 10), selectmode=tk.SINGLE)
        self.parts_list.pack(fill="both", expand=True, pady=5)
        self.parts_list.bind("<<ListboxSelect>>", self.on_part_select)

        btn_frame = ttk.Frame(left)
        btn_frame.pack(fill="x")
        ttk.Button(btn_frame, text="💾 Guardar Actual", command=self.save_template).pack(fill="x", pady=2)
        ttk.Button(btn_frame, text="🗑️ Eliminar", command=self.delete_template).pack(fill="x", pady=2)
        ttk.Separator(left).pack(fill="x", pady=5)
        ttk.Button(left, text="Guardar Proyecto (.json)", command=self.save_project).pack(fill="x", pady=2)
        ttk.Button(left, text="Cargar Proyecto (.json)", command=self.load_project).pack(fill="x", pady=2)

        # CENTER PANE
        center = ttk.Frame(main_pane)
        main_pane.add(center, weight=4)

        self.overview_frame = ttk.LabelFrame(center, text="Vista General (Clic para seleccionar celda)", padding=2)
        self.overview_frame.pack(fill="x", pady=(0, 5))
        self.overview_canvas = tk.Canvas(self.overview_frame, height=150, bg="#2b2b2b", highlightthickness=0)
        self.overview_canvas.pack(fill="x")
        self.overview_canvas.bind("<Button-1>", self.on_overview_click)

        self.editor_frame = ttk.LabelFrame(center, text="Editor de Máscara", padding=2)
        self.editor_frame.pack(fill="both", expand=True)

        self.editor_canvas = tk.Canvas(self.editor_frame, bg="#1e1e1e", highlightthickness=0)
        self.editor_canvas.pack(fill="both", expand=True)

        self.editor_canvas.bind("<ButtonPress-1>", self.on_editor_press)
        self.editor_canvas.bind("<B1-Motion>", self.on_editor_drag)
        self.editor_canvas.bind("<ButtonRelease-1>", self.on_editor_release)
        self.editor_canvas.bind("<Motion>", self.on_editor_hover)
        self.editor_canvas.bind("<Button-3>", self.on_editor_right_click)

        self.status_var = tk.StringVar(value="Carga una imagen para empezar.")
        ttk.Label(center, textvariable=self.status_var, foreground="#4ade80").pack(anchor="w", pady=2)

        # RIGHT PANE
        right = ttk.LabelFrame(main_pane, text="Herramientas y Propiedades", padding=10)
        main_pane.add(right, weight=1)

        # Tools
        ttk.Label(right, text="Herramienta Activa:", font=("", 10, "bold")).pack(anchor="w")
        self.tool_var = tk.StringVar(value="brush")
        tools_frame = ttk.Frame(right)
        tools_frame.pack(fill="x", pady=5)
        ttk.Radiobutton(tools_frame, text="️ Pincel (B)", variable=self.tool_var, value="brush", command=self.update_tool).pack(side="left", expand=True)
        ttk.Radiobutton(tools_frame, text="🧽 Borrador (E)", variable=self.tool_var, value="eraser", command=self.update_tool).pack(side="left", expand=True)
        ttk.Radiobutton(tools_frame, text="📐 Rect (R)", variable=self.tool_var, value="rect", command=self.update_tool).pack(side="left", expand=True)
        ttk.Radiobutton(tools_frame, text="📍 Pivote (P)", variable=self.tool_var, value="pivot", command=self.update_tool).pack(side="left", expand=True)

        ttk.Label(right, text="Tamaño Pincel:").pack(anchor="w", pady=(10,0))
        self.brush_var = tk.IntVar(value=self.brush_size)
        ttk.Scale(right, from_=1, to=30, variable=self.brush_var, orient="horizontal", command=self.update_brush_size).pack(fill="x")

        ttk.Separator(right).pack(fill="x", pady=10)

        # Auto Mask
        ttk.Label(right, text="Auto-Máscara (Umbral Alpha):", font=("", 10, "bold")).pack(anchor="w")
        ttk.Label(right, text="Desliza para mascar automáticamente los píxeles opacos de la celda actual.", foreground="gray").pack(anchor="w")
        ttk.Scale(right, from_=0, to=255, variable=self.threshold_var, orient="horizontal", command=self.apply_threshold).pack(fill="x", pady=5)
        ttk.Button(right, text="🪄 Aplicar Umbral", command=self.apply_threshold).pack(fill="x")

        ttk.Separator(right).pack(fill="x", pady=10)

        # Transformar Máscara
        transform_frame = ttk.LabelFrame(right, text="🔄 Transformar Máscara", padding=5)
        transform_frame.pack(fill="x", pady=5)

        copy_paste_frame = ttk.Frame(transform_frame)
        copy_paste_frame.pack(fill="x", pady=2)
        ttk.Button(copy_paste_frame, text=" Copiar", command=self.copy_mask).pack(side="left", expand=True, padx=2)
        ttk.Button(copy_paste_frame, text=" Pegar", command=self.paste_mask).pack(side="left", expand=True, padx=2)
        ttk.Button(copy_paste_frame, text="️ Limpiar", command=self.clear_mask).pack(side="left", expand=True, padx=2)

        flip_frame = ttk.Frame(transform_frame)
        flip_frame.pack(fill="x", pady=2)
        ttk.Button(flip_frame, text="↔️ Voltear X", command=self.flip_mask_horizontal).pack(side="left", expand=True, padx=2)
        ttk.Button(flip_frame, text="↕️ Voltear Y", command=self.flip_mask_vertical).pack(side="left", expand=True, padx=2)

        rotate_frame = ttk.Frame(transform_frame)
        rotate_frame.pack(fill="x", pady=2)
        ttk.Button(rotate_frame, text="↺ 90°", command=lambda: self.rotate_mask(90)).pack(side="left", expand=True, padx=2)
        ttk.Button(rotate_frame, text="↻ 180°", command=lambda: self.rotate_mask(180)).pack(side="left", expand=True, padx=2)
        ttk.Button(rotate_frame, text="↺ 270°", command=lambda: self.rotate_mask(270)).pack(side="left", expand=True, padx=2)

        self.clipboard_info = ttk.Label(transform_frame, text="Portapapeles: vacío", foreground="gray", font=("", 8))
        self.clipboard_info.pack(anchor="w", pady=(5, 0))

        ttk.Separator(right).pack(fill="x", pady=10)

        # Properties
        ttk.Label(right, text="Propiedades de Exportación:", font=("", 10, "bold")).pack(anchor="w")
        ttk.Checkbutton(right, text="Recortar al contenido (Trim)", variable=self.trim_var).pack(anchor="w", pady=5)

        self.pivot_label = ttk.Label(right, text="Pivote: X:32, Y:32", foreground="#facc15")
        self.pivot_label.pack(anchor="w", pady=5)
        ttk.Label(right, text="(Clic izquierdo para mover, Clic derecho para resetear)", foreground="gray", wraplength=200).pack(anchor="w")

        ttk.Separator(right).pack(fill="x", pady=10)

        # Batch Actions
        ttk.Label(right, text="Exportación en Lote:", font=("", 10, "bold")).pack(anchor="w")
        ttk.Button(right, text="🚀 Aplicar TODAS a Carpeta...", command=self.batch_apply_all).pack(fill="x", pady=5)

        ttk.Separator(right).pack(fill="x", pady=10)

        # Ensamblador
        assembler_frame = ttk.LabelFrame(right, text="🔧 Ensamblador de Partes", padding=5)
        assembler_frame.pack(fill="x", pady=5)
        ttk.Label(assembler_frame, text="Une las partes recortadas en imágenes finales", foreground="gray", font=("", 8)).pack(anchor="w")
        ttk.Button(assembler_frame, text="🎨 Abrir Ensamblador...", command=self.open_assembler_dialog).pack(fill="x", pady=5)

    def _bind_shortcuts(self):
        self.root.bind("b", lambda e: self.set_tool("brush"))
        self.root.bind("e", lambda e: self.set_tool("eraser"))
        self.root.bind("r", lambda e: self.set_tool("rect"))
        self.root.bind("p", lambda e: self.set_tool("pivot"))
        self.root.bind("<Control-z>", lambda e: self.undo())
        self.root.bind("<equal>", lambda e: self.adjust_brush(1))
        self.root.bind("<minus>", lambda e: self.adjust_brush(-1))
        self.root.bind("<Control-c>", lambda e: self.copy_mask())
        self.root.bind("<Control-v>", lambda e: self.paste_mask())
        self.root.bind("<Control-h>", lambda e: self.flip_mask_horizontal())
        self.root.bind("<Control-j>", lambda e: self.flip_mask_vertical())

    def set_tool(self, tool):
        self.tool_var.set(tool)
        self.update_tool()

    def update_tool(self):
        self.tool = self.tool_var.get()
        self.editor_canvas.config(cursor="crosshair" if self.tool != "pivot" else "target")

    def update_brush_size(self, val=None):
        self.brush_size = self.brush_var.get()

    def adjust_brush(self, delta):
        self.brush_size = max(1, min(30, self.brush_size + delta))
        self.brush_var.set(self.brush_size)

    def load_image(self):
        path = filedialog.askopenfilename(filetypes=[("Imágenes", "*.png *.jpg *.jpeg *.bmp *.webp")])
        if not path: return
        try:
            self.img = Image.open(path).convert("RGBA")
            self.img_path = path
            self.file_label.config(text=f"{os.path.basename(path)} ({self.img.width}x{self.img.height})", foreground="white")
            self._recompute_grid()
            self._init_mask()
            self.redraw_all()
        except Exception as e:
            messagebox.showerror("Error", str(e))

    def apply_cell_size(self):
        try:
            w, h = int(self.cell_w_var.get()), int(self.cell_h_var.get())
            if w <= 0 or h <= 0: raise ValueError
            self.cell_w, self.cell_h = w, h
            self._recompute_grid()
            self._init_mask()
            self.redraw_all()
        except:
            messagebox.showerror("Error", "Tamaños inválidos.")

    def _recompute_grid(self):
        self.cols = self.img.width // self.cell_w
        self.rows = self.img.height // self.cell_h

    def _init_mask(self):
        self.mask = Image.new("L", (self.cell_w, self.cell_h), 0)
        self.pivot = {"x": self.cell_w // 2, "y": self.cell_h // 2}

    def _canvas_to_cell(self, cx, cy):
        x = int(cx / self.zoom)
        y = int(cy / self.zoom)
        return max(0, min(self.cell_w - 1, x)), max(0, min(self.cell_h - 1, y))

    def on_editor_press(self, event):
        if not self.img: return
        x, y = self._canvas_to_cell(event.x, event.y)

        if self.tool == "pivot":
            self.pivot = {"x": x, "y": y}
            self.pivot_label.config(text=f"Pivote: X:{x}, Y:{y}")
            self.redraw_editor()
        elif self.tool in ["brush", "eraser"]:
            self.last_pos = (x, y)
            self._paint(x, y)
        elif self.tool == "rect":
            self.rect_start = (x, y)

    def on_editor_drag(self, event):
        if not self.img: return
        x, y = self._canvas_to_cell(event.x, event.y)

        if self.tool in ["brush", "eraser"] and self.last_pos:
            self._paint_line(self.last_pos[0], self.last_pos[1], x, y)
            self.last_pos = (x, y)
        elif self.tool == "rect" and self.rect_start:
            self._draw_rect_preview(self.rect_start[0], self.rect_start[1], x, y)

        self._update_status(x, y)

    def on_editor_release(self, event):
        if not self.img: return
        x, y = self._canvas_to_cell(event.x, event.y)

        if self.tool == "rect" and self.rect_start:
            x0, y0 = self.rect_start
            xa, xb = sorted((x0, x))
            ya, yb = sorted((y0, y))
            draw = ImageDraw.Draw(self.mask)
            draw.rectangle([xa, ya, xb, yb], fill=255)
            self.rect_start = None
            self.redraw_editor()

        self.last_pos = None

    def on_editor_right_click(self, event):
        if self.tool == "pivot":
            self.pivot = {"x": self.cell_w // 2, "y": self.cell_h // 2}
            self.pivot_label.config(text=f"Pivote: X:{self.pivot['x']}, Y:{self.pivot['y']}")
            self.redraw_editor()

    def on_editor_hover(self, event):
        if not self.img: return
        x, y = self._canvas_to_cell(event.x, event.y)
        self._update_status(x, y)

    def _update_status(self, x, y):
        y_bottom = self.cell_h - 1 - y
        self.status_var.set(f"X: {x}  |  Y (Arriba): {y}  |  Y (Abajo): {y_bottom}  |  Celda: {self.current_cell['row']},{self.current_cell['col']}")

    def _paint(self, x, y):
        draw = ImageDraw.Draw(self.mask)
        color = 255 if self.tool == "brush" else 0
        r = self.brush_size // 2
        draw.ellipse([x - r, y - r, x + r, y + r], fill=color)
        self.redraw_editor()

    def _paint_line(self, x0, y0, x1, y1):
        draw = ImageDraw.Draw(self.mask)
        color = 255 if self.tool == "brush" else 0
        draw.line([(x0, y0), (x1, y1)], fill=color, width=self.brush_size)
        r = self.brush_size // 2
        draw.ellipse([x1 - r, y1 - r, x1 + r, y1 + r], fill=color)
        self.redraw_editor()

    def _draw_rect_preview(self, x0, y0, x1, y1):
        self.editor_canvas.delete("rect_preview")
        xa, xb = sorted((x0, x1))
        ya, yb = sorted((y0, y1))
        self.editor_canvas.create_rectangle(
            xa * self.zoom, ya * self.zoom, (xb + 1) * self.zoom, (yb + 1) * self.zoom,
            outline="#4ade80", width=2, dash=(4, 4), tags="rect_preview"
        )

    def apply_threshold(self, val=None):
        if not self.img: return
        cell = self._get_current_cell_img()
        self.mask = apply_threshold_mask(cell, self.threshold_var.get())
        self.redraw_editor()

    def undo(self):
        self._init_mask()
        self.redraw_editor()

    def copy_mask(self):
        if not self.mask:
            messagebox.showinfo("Aviso", "No hay máscara para copiar.")
            return
        self.clipboard_mask = self.mask.copy()
        self.clipboard_pivot = self.pivot.copy()
        self.clipboard_info.config(text=f"Portapapeles: {self.clipboard_mask.size[0]}x{self.clipboard_mask.size[1]}", foreground="#4ade80")
        self.status_var.set("Máscara copiada al portapapeles.")

    def paste_mask(self):
        if not self.clipboard_mask:
            messagebox.showinfo("Aviso", "El portapapeles está vacío. Usa Ctrl+C para copiar primero.")
            return

        if self.clipboard_mask.size != (self.cell_w, self.cell_h):
            if messagebox.askyesno("Dimensiones diferentes",
                                   f"La máscara copiada es {self.clipboard_mask.size[0]}x{self.clipboard_mask.size[1]} pero la celda actual es {self.cell_w}x{self.cell_h}.\n\n¿Redimensionar al pegar?"):
                self.mask = self.clipboard_mask.resize((self.cell_w, self.cell_h), Image.NEAREST)
            else:
                new_mask = Image.new("L", (self.cell_w, self.cell_h), 0)
                src_w, src_h = self.clipboard_mask.size
                x_offset = max(0, (self.cell_w - src_w) // 2)
                y_offset = max(0, (self.cell_h - src_h) // 2)
                src_x = max(0, (src_w - self.cell_w) // 2)
                src_y = max(0, (src_h - self.cell_h) // 2)
                paste_w = min(src_w, self.cell_w)
                paste_h = min(src_h, self.cell_h)
                new_mask.paste(self.clipboard_mask.crop((src_x, src_y, src_x + paste_w, src_y + paste_h)),
                               (x_offset, y_offset))
                self.mask = new_mask
        else:
            self.mask = self.clipboard_mask.copy()

        if self.clipboard_pivot:
            if self.clipboard_mask.size != (self.cell_w, self.cell_h):
                scale_x = self.cell_w / self.clipboard_mask.size[0]
                scale_y = self.cell_h / self.clipboard_mask.size[1]
                self.pivot = {
                    "x": int(self.clipboard_pivot["x"] * scale_x),
                    "y": int(self.clipboard_pivot["y"] * scale_y)
                }
            else:
                self.pivot = self.clipboard_pivot.copy()
            self.pivot_label.config(text=f"Pivote: X:{self.pivot['x']}, Y:{self.pivot['y']}")

        self.redraw_editor()
        self.status_var.set("Máscara pegada desde el portapapeles.")

    def clear_mask(self):
        if not self.mask:
            return
        if messagebox.askyesno("Limpiar máscara", "¿Borrar toda la máscara de esta celda?"):
            self._init_mask()
            self.redraw_editor()
            self.status_var.set("Máscara limpiada.")

    def flip_mask_horizontal(self):
        if not self.mask:
            messagebox.showinfo("Aviso", "No hay máscara para voltear.")
            return
        self.mask = self.mask.transpose(Image.FLIP_LEFT_RIGHT)
        self.pivot["x"] = self.cell_w - 1 - self.pivot["x"]
        self.pivot_label.config(text=f"Pivote: X:{self.pivot['x']}, Y:{self.pivot['y']}")
        self.redraw_editor()
        self.status_var.set("Máscara volteada horizontalmente.")

    def flip_mask_vertical(self):
        if not self.mask:
            messagebox.showinfo("Aviso", "No hay máscara para voltear.")
            return
        self.mask = self.mask.transpose(Image.FLIP_TOP_BOTTOM)
        self.pivot["y"] = self.cell_h - 1 - self.pivot["y"]
        self.pivot_label.config(text=f"Pivote: X:{self.pivot['x']}, Y:{self.pivot['y']}")
        self.redraw_editor()
        self.status_var.set("Máscara volteada verticalmente.")

    def rotate_mask(self, angle):
        if not self.mask:
            messagebox.showinfo("Aviso", "No hay máscara para rotar.")
            return

        if angle in [90, 270]:
            if self.cell_w != self.cell_h:
                if not messagebox.askyesno("Celda no cuadrada",
                                           f"La celda es {self.cell_w}x{self.cell_h} (no cuadrada). Al rotar 90°/270°, las dimensiones se intercambiarán.\n\n¿Continuar?"):
                    return
                self.cell_w, self.cell_h = self.cell_h, self.cell_w
                self.cell_w_var.set(self.cell_w)
                self.cell_h_var.set(self.cell_h)

        if angle == 90:
            self.mask = self.mask.transpose(Image.ROTATE_90)
        elif angle == 180:
            self.mask = self.mask.transpose(Image.ROTATE_180)
        elif angle == 270:
            self.mask = self.mask.transpose(Image.ROTATE_270)

        old_x, old_y = self.pivot["x"], self.pivot["y"]
        if angle == 90:
            self.pivot["x"] = old_y
            self.pivot["y"] = self.cell_h - 1 - old_x
        elif angle == 180:
            self.pivot["x"] = self.cell_w - 1 - old_x
            self.pivot["y"] = self.cell_h - 1 - old_y
        elif angle == 270:
            self.pivot["x"] = self.cell_w - 1 - old_y
            self.pivot["y"] = old_x

        self.pivot_label.config(text=f"Pivote: X:{self.pivot['x']}, Y:{self.pivot['y']}")
        self.redraw_all()
        self.status_var.set(f"Máscara rotada {angle}°.")

    def redraw_all(self):
        self.redraw_overview()
        self.redraw_editor()

    def redraw_overview(self):
        if not self.img: return
        self.overview_canvas.delete("all")
        max_w = self.overview_canvas.winfo_width() or 400
        scale = min(max_w / self.img.width, 150 / self.img.height, 2.0)
        disp_w, disp_h = int(self.img.width * scale), int(self.img.height * scale)

        thumb = self.img.resize((disp_w, disp_h), Image.NEAREST)
        checker = make_checker(disp_w, disp_h, tile=8)
        composed = Image.alpha_composite(checker, thumb)

        draw = ImageDraw.Draw(composed)
        for c in range(self.cols + 1):
            x = int(c * self.cell_w * scale)
            draw.line([(x, 0), (x, disp_h)], fill=(50, 50, 50), width=1)
        for r in range(self.rows + 1):
            y = int(r * self.cell_h * scale)
            draw.line([(0, y), (disp_w, y)], fill=(50, 50, 50), width=1)

        cx, cy = self.current_cell["col"], self.current_cell["row"]
        draw.rectangle(
            [cx * self.cell_w * scale, cy * self.cell_h * scale,
             (cx + 1) * self.cell_w * scale, (cy + 1) * self.cell_h * scale],
            outline="#facc15", width=2
        )

        self._overview_photo = ImageTk.PhotoImage(composed)
        self.overview_canvas.create_image(0, 0, anchor="nw", image=self._overview_photo)
        self.overview_canvas.config(width=disp_w, height=disp_h)
        self._overview_scale = scale

    def on_overview_click(self, event):
        if not self.img: return
        scale = self._overview_scale
        col = int((event.x / scale) // self.cell_w)
        row = int((event.y / scale) // self.cell_h)
        col = max(0, min(self.cols - 1, col))
        row = max(0, min(self.rows - 1, row))

        if row != self.current_cell["row"] or col != self.current_cell["col"]:
            self.current_cell = {"row": row, "col": col}
            self._init_mask()
            self.redraw_all()

    def redraw_editor(self):
        if not self.img: return
        self.editor_canvas.delete("all")

        cell = self._get_current_cell_img()
        cw, ch = self.cell_w, self.cell_h
        big_w, big_h = cw * self.zoom, ch * self.zoom

        checker = make_checker(big_w, big_h, tile=16)
        cell_big = cell.resize((big_w, big_h), Image.NEAREST)
        base = Image.alpha_composite(checker, cell_big)

        if self.mask:
            tint = Image.new("RGBA", (cw, ch), (74, 222, 128, 100))
            tint_big = tint.resize((big_w, big_h), Image.NEAREST)
            mask_big = self.mask.resize((big_w, big_h), Image.NEAREST)
            base = Image.composite(tint_big, base, mask_big)

        draw = ImageDraw.Draw(base)
        for gx in range(0, cw + 1):
            x = gx * self.zoom
            color = (80, 80, 80) if gx % 8 != 0 else (40, 40, 40)
            draw.line([(x, 0), (x, big_h)], fill=color, width=1)
        for gy in range(0, ch + 1):
            y = gy * self.zoom
            color = (80, 80, 80) if gy % 8 != 0 else (40, 40, 40)
            draw.line([(0, y), (big_w, y)], fill=color, width=1)

        px, py = self.pivot["x"] * self.zoom, self.pivot["y"] * self.zoom
        draw.ellipse([px-6, py-6, px+6, py+6], fill="#facc15", outline="#000", width=2)
        draw.line([(px-10, py), (px+10, py)], fill="#000", width=2)
        draw.line([(px, py-10), (px, py+10)], fill="#000", width=2)

        self._editor_photo = ImageTk.PhotoImage(base)
        self.editor_canvas.create_image(0, 0, anchor="nw", image=self._editor_photo)
        self.editor_canvas.config(scrollregion=(0, 0, big_w, big_h), width=big_w, height=big_h)

    def _get_current_cell_img(self):
        x0 = self.current_cell["col"] * self.cell_w
        y0 = self.current_cell["row"] * self.cell_h
        return self.img.crop((x0, y0, x0 + self.cell_w, y0 + self.cell_h))

    def save_template(self):
        if not self.img: return
        name = simpledialog.askstring("Guardar Parte", "Nombre del hueso/parte (ej: ArmLeftUpper):",
                                      initialvalue=self.active_template or "")
        if not name: return

        mask_dir = os.path.join(os.path.dirname(self.img_path) or ".", "_masks")
        os.makedirs(mask_dir, exist_ok=True)
        mask_path = os.path.join(mask_dir, f"{name}.png")
        self.mask.save(mask_path)

        tmpl = {
            "name": name,
            "row": self.current_cell["row"],
            "col": self.current_cell["col"],
            "cell_w": self.cell_w,
            "cell_h": self.cell_h,
            "trim": self.trim_var.get(),
            "pivot": self.pivot,
            "mask_file": mask_path
        }

        existing = next((t for t in self.templates if t["name"] == name), None)
        if existing:
            self.templates[self.templates.index(existing)] = tmpl
        else:
            self.templates.append(tmpl)

        self.active_template = name
        self._refresh_parts_list()
        self.status_var.set(f"Parte '{name}' guardada.")

    def on_part_select(self, event):
        sel = self.parts_list.curselection()
        if not sel: return
        tmpl = self.templates[sel[0]]
        self.active_template = tmpl["name"]
        self.current_cell = {"row": tmpl["row"], "col": tmpl["col"]}
        self.trim_var.set(tmpl.get("trim", False))
        self.pivot = tmpl.get("pivot", {"x": self.cell_w//2, "y": self.cell_h//2})

        if os.path.exists(tmpl["mask_file"]):
            self.mask = Image.open(tmpl["mask_file"]).convert("L")
        else:
            self._init_mask()

        self.redraw_all()

    def delete_template(self):
        sel = self.parts_list.curselection()
        if not sel: return
        tmpl = self.templates[sel[0]]
        if messagebox.askyesno("Eliminar", f"¿Eliminar '{tmpl['name']}'?"):
            if os.path.exists(tmpl["mask_file"]):
                os.remove(tmpl["mask_file"])
            self.templates.pop(sel[0])
            self._refresh_parts_list()

    def _refresh_parts_list(self):
        self.parts_list.delete(0, "end")
        for t in self.templates:
            self.parts_list.insert("end", f"{t['name']} (F:{t['row']} C:{t['col']})")

    def save_project(self):
        if not self.templates: return
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON", "*.json")])
        if not path: return
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"templates": self.templates}, f, indent=2)
        self.status_var.set("Proyecto guardado.")

    def load_project(self):
        path = filedialog.askopenfilename(filetypes=[("JSON", "*.json")])
        if not path: return
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.templates = data.get("templates", [])
        self._refresh_parts_list()
        self.status_var.set("Proyecto cargado.")

    def batch_apply_all(self):
        if not self.templates:
            messagebox.showinfo("Aviso", "No hay plantillas guardadas.")
            return
        input_dir = filedialog.askdirectory(title="Carpeta con las Sprite Sheets (ej: ropas)")
        if not input_dir: return
        output_dir = filedialog.askdirectory(title="Carpeta de Salida")
        if not output_dir: return

        total_ok, total_err = 0, 0
        for tmpl in self.templates:
            sub_out = os.path.join(output_dir, tmpl["name"])
            os.makedirs(sub_out, exist_ok=True)

            if os.path.exists(tmpl["mask_file"]):
                mask = Image.open(tmpl["mask_file"]).convert("L")
            else:
                continue

            cw, ch = tmpl["cell_w"], tmpl["cell_h"]
            x0, y0 = tmpl["col"] * cw, tmpl["row"] * ch

            for fname in sorted(os.listdir(input_dir)):
                if not fname.lower().endswith(IMG_EXTS): continue
                try:
                    img = Image.open(os.path.join(input_dir, fname)).convert("RGBA")
                    if img.width < x0 + cw or img.height < y0 + ch: continue

                    cell = img.crop((x0, y0, x0 + cw, y0 + ch))
                    result = apply_mask(cell, mask)

                    if tmpl.get("trim"):
                        bbox = result.getbbox()
                        if bbox: result = result.crop(bbox)

                    result.save(os.path.join(sub_out, f"{tmpl['name']}_{fname}"))
                    total_ok += 1
                except:
                    total_err += 1

        messagebox.showinfo("Listo", f"Procesado.\nOK: {total_ok}\nErrores/Omitidos: {total_err}")

    def open_assembler_dialog(self):
        """Abre el diálogo del ensamblador de partes con selector de variante y sexo."""
        if not self.templates:
            messagebox.showinfo("Aviso", "Primero debes cargar un proyecto (.json) con plantillas guardadas.")
            return
        if self.img is None:
            messagebox.showinfo("Aviso", "Primero debes cargar una imagen sprite sheet.")
            return

        dlg = tk.Toplevel(self.root)
        dlg.title("🔧 Ensamblador de Partes (con Variante y Sexo)")
        dlg.geometry("820x780")
        dlg.minsize(760, 560)
        dlg.resizable(True, True)
        dlg.transient(self.root)
        dlg.grab_set()

        main_frame = ttk.Frame(dlg, padding=15)
        main_frame.pack(fill="both", expand=True)

        ttk.Label(main_frame, text="Usando imagen cargada y plantillas del JSON",
                  foreground="gray", font=("", 9)).pack(anchor="w", pady=(0, 10))

        name_frame = ttk.LabelFrame(main_frame, text="1. Nombre base de salida", padding=10)
        name_frame.pack(fill="x", pady=5)
        ttk.Label(name_frame, text="Nombre:").pack(side="left")
        output_name_var = tk.StringVar(value="ensamblado")
        ttk.Entry(name_frame, textvariable=output_name_var, width=30).pack(side="left", padx=5)

        output_frame = ttk.LabelFrame(main_frame, text="2. Carpeta de salida (única para todas las partes)", padding=10)
        output_frame.pack(fill="x", pady=5)
        output_dir_var = tk.StringVar()
        ttk.Entry(output_frame, textvariable=output_dir_var, width=50, state="readonly").pack(side="left", padx=5)
        ttk.Button(output_frame, text="📂 Seleccionar...",
                   command=lambda: self._select_output_dir(output_dir_var)).pack(side="left")

        # --- Zona inferior anclada (siempre visible, aunque la ventana sea chica) ---
        btn_frame = ttk.Frame(main_frame)
        btn_frame.pack(side="bottom", fill="x", pady=(10, 0))

        options_frame = ttk.LabelFrame(main_frame, text="4. Opciones", padding=10)
        options_frame.pack(side="bottom", fill="x", pady=5)

        example_frame = ttk.LabelFrame(main_frame, text="Ejemplo de nombres buscados", padding=10)
        example_frame.pack(side="bottom", fill="x", pady=5)

        parts_frame = ttk.LabelFrame(main_frame, text="3. Partes a ensamblar (puedes activar varias a la vez, ej: Upper y Lower)", padding=10)
        parts_frame.pack(side="top", fill="both", expand=True, pady=5)

        header_row = ttk.Frame(parts_frame)
        header_row.pack(fill="x", pady=(0, 4))
        ttk.Label(header_row, text="Parte", width=20, font=("", 9, "bold")).pack(side="left")
        ttk.Label(header_row, text="Variante", width=17, font=("", 9, "bold")).pack(side="left", padx=5)
        ttk.Label(header_row, text="Sexo", width=10, font=("", 9, "bold")).pack(side="left", padx=5)

        parts_canvas = tk.Canvas(parts_frame, height=280)
        scrollbar = ttk.Scrollbar(parts_frame, orient="vertical", command=parts_canvas.yview)
        scrollable_frame = ttk.Frame(parts_canvas)

        scrollable_frame.bind("<Configure>",
                              lambda e: parts_canvas.configure(scrollregion=parts_canvas.bbox("all")))
        parts_canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        parts_canvas.configure(yscrollcommand=scrollbar.set)

        parts_canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        available_bases = {}
        available_variants = {}
        available_genders = set()
        available_genders_by_base = {}

        for tmpl in self.templates:
            parsed = parse_template_name(tmpl["name"])
            base = parsed["base"]
            variant = parsed["variant"]
            gender = parsed["gender"]

            if base not in available_bases:
                available_bases[base] = set()
                available_variants[base] = set()
                available_genders_by_base[base] = set()

            if variant:
                available_variants[base].add(variant)
            if gender:
                available_genders.add(gender)
            available_genders_by_base[base].add(gender)

        part_controls = {}

        for idx, base_name in enumerate(sorted(available_bases.keys())):
            control_frame = ttk.Frame(scrollable_frame)
            control_frame.pack(fill="x", pady=3)

            enabled_var = tk.BooleanVar(value=True)
            ttk.Checkbutton(control_frame, text=base_name, variable=enabled_var,
                            width=20, onvalue=True, offvalue=False).pack(side="left")

            variant_var = tk.StringVar()
            variant_values = sorted(available_variants[base_name])
            variant_combo = ttk.Combobox(control_frame, textvariable=variant_var, width=15,
                                         values=variant_values)
            variant_combo.pack(side="left", padx=5)
            if variant_values:
                variant_combo.set(variant_values[0])

            gender_var = tk.StringVar(value="")
            gender_options = sorted(set(list(available_genders) + ["", "1", "2"]))
            gender_combo = ttk.Combobox(control_frame, textvariable=gender_var,
                                        values=gender_options, width=8, state="readonly")
            gender_combo.pack(side="left", padx=5)
            base_genders = available_genders_by_base.get(base_name, {""})
            if "1" in base_genders:
                default_gender = "1"
            elif base_genders - {""}:
                default_gender = sorted(base_genders - {""})[0]
            else:
                default_gender = ""
            gender_combo.set(default_gender)

            part_controls[base_name] = {
                "enabled": enabled_var,
                "variant": variant_var,
                "gender": gender_var
            }

        ttk.Label(
            example_frame,
            text=("Si eliges  ArmLeftUpper + Skin + _1  se generará UNA imagen con 4 frames de 64x64\n"
                  "(Front, Back, Left, Right) buscando las plantillas:\n"
                  "ArmLeftUpperSkin_1Front, ArmLeftUpperSkin_1Back,\n"
                  "ArmLeftUpperSkin_1Left, ArmLeftUpperSkin_1Right\n"
                  "(si una dirección no existe, se usa el respaldo ...Both)\n"
                  "Todas las partes activadas (ej: Upper y Lower) se guardan juntas en la misma carpeta."),
            foreground="#facc15", justify="left"
        ).pack(anchor="w")

        fill_holes_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(options_frame, text="✓ Rellenar huecos automáticamente (no aplica a variantes 'Base')",
                        variable=fill_holes_var).pack(anchor="w")
        outline_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(options_frame, text="✓ Agregar línea de contorno (fina en 'Base', sólida en Piel/Ropa)",
                        variable=outline_var).pack(anchor="w")

        def on_assemble():
            if not output_dir_var.get():
                messagebox.showerror("Error", "Selecciona la carpeta de salida.", parent=dlg)
                return

            selected_parts = []
            for base_name, controls in part_controls.items():
                if controls["enabled"].get():
                    selected_parts.append({
                        "base": base_name,
                        "variant": controls["variant"].get().strip(),
                        "gender": controls["gender"].get().strip()
                    })

            if not selected_parts:
                messagebox.showerror("Error", "Selecciona al menos una parte.", parent=dlg)
                return

            dlg.destroy()
            self._assemble_parts_with_variant(output_dir_var.get(),
                                              output_name_var.get(),
                                              selected_parts,
                                              fill_holes_var.get(),
                                              outline_var.get())

        ttk.Button(btn_frame, text="🚀 Procesar y Ensamblar",
                   command=on_assemble).pack(fill="x", pady=5)
        ttk.Button(btn_frame, text="Cancelar", command=dlg.destroy).pack(fill="x")

    def _select_output_dir(self, var):
        path = filedialog.askdirectory(title="Seleccionar carpeta de salida")
        if path:
            var.set(path)

    def _find_template_for_direction(self, base_name, variant, gender, direction):
        def build(g, d):
            n = base_name
            if variant:
                n += variant
            if g:
                n += f"_{g}"
            n += d
            return n

        genders_to_try = []
        for g in [gender, "", "1", "2"]:
            if g not in genders_to_try:
                genders_to_try.append(g)

        for g in genders_to_try:
            for d in [direction, "Both"]:
                tmpl = next((t for t in self.templates if t["name"] == build(g, d)), None)
                if tmpl is not None:
                    return tmpl
        return None

    def _assemble_parts_with_variant(self, output_dir, output_name, selected_parts, fill_holes, add_outline=True):
        if self.img is None:
            messagebox.showerror("Error", "No hay imagen cargada.")
            return
        if not output_dir:
            messagebox.showerror("Error", "Selecciona la carpeta de salida.")
            return

        final_output_dir = os.path.join(output_dir, output_name) if output_name else output_dir
        try:
            os.makedirs(final_output_dir, exist_ok=True)
        except Exception as e:
            messagebox.showerror("Error", f"No se pudo crear la carpeta de salida:\n{e}")
            return

        directions = ["Front", "Back", "Left", "Right"]
        total_processed = 0
        total_errors = 0
        total_parts_missing = 0
        empty_parts = []

        for part_info in selected_parts:
            base_name = part_info["base"]
            variant = part_info["variant"]
            gender = part_info["gender"]

            variant_lower = (variant or "").lower()
            is_base_variant = "base" in variant_lower

            frame_tmpls = []
            for direction in directions:
                tmpl = self._find_template_for_direction(base_name, variant, gender, direction)
                frame_tmpls.append(tmpl)
                if tmpl is None:
                    total_parts_missing += 1

            found = [t for t in frame_tmpls if t is not None]
            if not found:
                empty_parts.append(f"{base_name}{variant}")
                continue

            cw = max(t["cell_w"] for t in found)
            ch = max(t["cell_h"] for t in found)
            strip = Image.new("RGBA", (cw * len(directions), ch), (0, 0, 0, 0))
            frames_drawn = 0

            for idx, tmpl in enumerate(frame_tmpls):
                if tmpl is None:
                    continue
                try:
                    tw, th = tmpl["cell_w"], tmpl["cell_h"]
                    x0 = tmpl["col"] * tw
                    y0 = tmpl["row"] * th

                    if self.img.width < x0 + tw or self.img.height < y0 + th:
                        total_errors += 1
                        continue

                    cell = self.img.crop((x0, y0, x0 + tw, y0 + th))
                    mask = None
                    if "ops" in tmpl:
                        mask = build_mask(tw, th, tmpl["ops"])
                    elif tmpl.get("mask_file") and os.path.exists(tmpl["mask_file"]):
                        mask = Image.open(tmpl["mask_file"]).convert("L")

                    if mask is None:
                        total_errors += 1
                        continue

                    part = apply_mask(cell, mask)

                    if fill_holes and not is_base_variant:
                        part = self._fill_internal_holes(part)

                    if add_outline:
                        part = self._draw_contour_outline(part, thin=is_base_variant)

                    if (tw, th) != (cw, ch):
                        part = part.resize((cw, ch), Image.NEAREST)

                    strip.paste(part, (idx * cw, 0), part)
                    frames_drawn += 1
                except Exception as e:
                    print(f"Error procesando '{base_name}{variant}' ({directions[idx]}): {e}")
                    total_errors += 1

            if frames_drawn == 0:
                empty_parts.append(f"{base_name}{variant}")
                continue

            safe_variant = variant if variant else ""
            gender_tag = f"_{gender}" if gender else ""
            part_fname = f"{output_name}_{base_name}{safe_variant}{gender_tag}.png"
            out_path = os.path.join(final_output_dir, part_fname)
            try:
                strip.save(out_path)
                total_processed += 1
            except Exception as e:
                print(f"Error guardando {part_fname}: {e}")
                total_errors += 1

        msg = (f"Ensamblado completado.\n\n"
               f"Imágenes generadas: {total_processed} (cada una con 4 frames de 64x64)\n"
               f"Frames de plantilla no encontrados: {total_parts_missing}\n"
               f"Errores: {total_errors}\n")
        if empty_parts:
            msg += f"\nPartes sin ninguna plantilla encontrada:\n- " + "\n- ".join(empty_parts)
        msg += f"\n\nCarpeta de salida:\n{final_output_dir}"

        messagebox.showinfo("¡Listo!", msg, parent=self.root)
        self.status_var.set(f"Ensamblado completado: {total_processed} imágenes generadas en {final_output_dir}.")

    def _draw_contour_outline(self, img, thin=False, color=None, thickness=1):
        """Dibuja una línea de contorno alrededor de la silueta alfa de la imagen.
        Si thin=True (variantes 'Base'), solo agrega una línea fina de referencia
        sin rellenar el interior. Si thin=False, agrega un contorno más marcado
        (útil para piel/ropa) además del relleno ya aplicado antes de llamar aquí."""
        if img.mode != "RGBA":
            img = img.convert("RGBA")

        width, height = img.size
        if width == 0 or height == 0:
            return img

        alpha = img.getchannel("A")
        bw = alpha.point(lambda p: 255 if p > 10 else 0)
        dilated = bw.filter(ImageFilter.MaxFilter(3))
        edge = ImageChops.subtract(dilated, bw)

        result = img.copy()
        px = result.load()
        edge_px = edge.load()

        if color is None:
            color = (90, 90, 90, 150) if thin else (25, 25, 25, 220)

        for y in range(height):
            for x in range(width):
                if edge_px[x, y] > 0:
                    px[x, y] = color

        return result

    def _fill_internal_holes(self, img, max_search_radius=5):
        if img.mode != "RGBA":
            img = img.convert("RGBA")

        width, height = img.size
        if width == 0 or height == 0:
            return img

        pixels = img.load()

        visited = set()
        queue = deque()

        for x in range(width):
            for y in [0, height-1]:
                if pixels[x, y][3] == 0:
                    queue.append((x, y))
                    visited.add((x, y))
        for y in range(height):
            for x in [0, width-1]:
                if pixels[x, y][3] == 0:
                    queue.append((x, y))
                    visited.add((x, y))

        while queue:
            x, y = queue.popleft()
            for dx, dy in [(-1,0), (1,0), (0,-1), (0,1)]:
                nx, ny = x+dx, y+dy
                if 0 <= nx < width and 0 <= ny < height and (nx, ny) not in visited:
                    if pixels[nx, ny][3] == 0:
                        visited.add((nx, ny))
                        queue.append((nx, ny))

        result = img.copy()
        result_pixels = result.load()

        for y in range(height):
            for x in range(width):
                if pixels[x, y][3] == 0 and (x, y) not in visited:
                    neighbors = []
                    for dx in range(-max_search_radius, max_search_radius + 1):
                        for dy in range(-max_search_radius, max_search_radius + 1):
                            nx, ny = x+dx, y+dy
                            if 0 <= nx < width and 0 <= ny < height:
                                if pixels[nx, ny][3] > 128:
                                    dist = abs(dx) + abs(dy)
                                    if dist <= max_search_radius:
                                        neighbors.append((pixels[nx, ny][:3], dist))

                    if neighbors:
                        total_weight = 0
                        avg_r, avg_g, avg_b = 0, 0, 0
                        for color, dist in neighbors:
                            weight = max_search_radius - dist + 1
                            avg_r += color[0] * weight
                            avg_g += color[1] * weight
                            avg_b += color[2] * weight
                            total_weight += weight

                        if total_weight > 0:
                            avg_r //= total_weight
                            avg_g //= total_weight
                            avg_b //= total_weight
                            result_pixels[x, y] = (avg_r, avg_g, avg_b, 255)

        return result

def _fix_windows_dpi():
    if sys.platform != "win32": return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except:
            pass

def main():
    _fix_windows_dpi()
    root = tk.Tk()

    if sys.platform == "win32":
        try:
            hdc = ctypes.windll.user32.GetDC(0)
            dpi = ctypes.windll.gdi32.GetDeviceCaps(hdc, 88)
            ctypes.windll.user32.ReleaseDC(0, hdc)
            root.tk.call("tk", "scaling", dpi / 72)
        except:
            pass

    try:
        style = ttk.Style()
        if "clam" in style.theme_names():
            style.theme_use("clam")
    except:
        pass

    if "--rig" in sys.argv:
        SpriteCutterApp(root)
    else:
        def abrir_rig():
            root.withdraw()
            ventana = tk.Toplevel(root)
            SpriteCutterApp(ventana)

            def volver():
                ventana.destroy()
                root.deiconify()

            ventana.protocol("WM_DELETE_WINDOW", volver)

        EditorFrames(root, abrir_rig)
    root.mainloop()

if __name__ == "__main__":
    main()
