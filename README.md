# SpriteCutter

**Convierte hojas de sprites en secuencias PNG con transparencia.**

Abre una o varias hojas, deja que SpriteCutter detecte las figuras y decide cuáles incluir desde la vista previa. Puedes exportar toda una carpeta en una operación y conservar un lienzo consistente para animar los frames.

## Inicio rápido

```bash
python -m pip install -r requirements.txt
python sprite_cutter.py
```

Necesitas Python 3.8 o posterior, **Tkinter** y **Pillow**. Tkinter suele venir con el instalador de Python para Windows. En distribuciones Linux que lo empaquetan por separado, instala el paquete `python3-tk`.

1. Abre **Abrir hojas…** o **Abrir carpeta…**. El modo **Figuras** detecta los límites visibles automáticamente en hojas con transparencia o fondo plano.
2. Revisa los marcos numerados. Haz clic sobre un marco para omitirlo o volver a incluirlo. El orden es de izquierda a derecha y de arriba abajo.
3. Para hojas con figuras pegadas o una distribución fija, elige **Cuadrícula**. Ajusta ancho, alto, márgenes y espacio entre celdas. Usa **Volver a detectar** tras cambiar los ajustes.
4. Elige **Exportar esta hoja…** o **Exportar todas…**. Cada hoja queda en su propia carpeta con PNG numerados y un `frames.json` con las coordenadas originales. Las exportaciones crean una carpeta nueva.

## Elegir el recorte adecuado

| Ajuste | Cuándo usarlo |
| --- | --- |
| **Automático** | Conserva el alfa existente o detecta un color de fondo dominante en los bordes. |
| **Color del borde** | Para hojas opacas con fondo de color sólido. Sube la tolerancia si aparecen restos del fondo. El recorte sigue los píxeles del borde conectados al exterior. |
| **Unir huecos** | Junta partes separadas por pocos píxeles. Bájalo si dos frames cercanos se juntan. |
| **Lienzo uniforme** | Todos los PNG del lote comparten medidas. El contenido se centra horizontalmente y se alinea abajo. |
| **Recorte ajustado** | Cada PNG se ajusta al contorno de su propio contenido. |
| **Conservar celda** | En modo cuadrícula, mantiene el lugar original de la figura dentro de su celda. |

El modo **Figuras** se apoya en los huecos de la imagen. Usa **Cuadrícula** para separaciones difíciles, figuras que se tocan o fondos con textura. La vista previa permite confirmar la detección antes de exportar.

## Partes, máscaras y pivotes

Abre **Editor de partes y pivotes** para recortar piezas individuales, pintar o borrar zonas de una máscara y definir el pivote. Puedes guardar y cargar plantillas `.json`, aplicarlas a otras hojas con la misma cuadrícula y abrir el ensamblador. También puedes iniciar ese editor directamente con `python sprite_cutter.py --rig`.

## Implementación

La interfaz está hecha con **Python y Tkinter**. **Pillow** procesa transparencia, fondos y píxeles, genera la vista previa y exporta PNG. El análisis vive en `frame_tools.py`, separado de la ventana de recorte por lote de `frame_editor.py`. Los PNG se recortan sin cambiar la escala de sus píxeles.

Ejecuta las pruebas con `python -m unittest discover -s tests`.

## Autor y licencia

Creado por **Guillermo Galindo López**. Código bajo la [licencia MIT](LICENSE).
