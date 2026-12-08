"""Render the tray icon (drawn with Qt in ui.draw_icon) to Recaster.ico for the exe."""
import io, os, sys

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtWidgets import QApplication

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))
import ui

app = QApplication([])
from PIL import Image


def png(n):
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    ui.draw_icon(n).save(buf, "PNG")
    return Image.open(io.BytesIO(bytes(buf.data()))).convert("RGBA")


sizes = [16, 24, 32, 48, 64, 128, 256]
im = png(256)
out = os.path.join(ROOT, "assets", "Recaster.ico")
im.save(out, sizes=[(n, n) for n in sizes], append_images=[png(n) for n in sizes if n != 256])
print("wrote", out)
