"""Load the artwork shared by the Windows executable, windows, and tray."""

from functools import cache
import tkinter as tk

from PIL import Image, ImageOps, ImageTk

from .config import PROJECT_ROOT


@cache
def load_app_icon() -> Image.Image:
    with Image.open(PROJECT_ROOT / "assets" / "app_icon1.png") as artwork:
        return ImageOps.pad(artwork.convert("RGBA"), (256, 256), Image.Resampling.LANCZOS)


def set_window_icon(window: tk.Tk | tk.Toplevel) -> None:
    artwork = load_app_icon()
    icons = [
        ImageTk.PhotoImage(artwork.resize((size, size), Image.Resampling.LANCZOS), master=window)
        for size in (16, 24, 32, 48, 64)
    ]
    window.iconphoto(False, *icons)
