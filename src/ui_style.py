"""Shared styling for the explanation card and Saved Terms window."""

import tkinter as tk
from tkinter import ttk

BG_CARD = "#18181B"
BG_HEADER = "#202024"
BG_BUTTON = "#27272A"
BG_BUTTON_HOVER = "#3F3F46"
BG_PIN_ACTIVE = "#2563EB"
BORDER_COLOR = "#3F3F46"
TEXT_PRIMARY = "#F4F4F5"
TEXT_MUTED = "#A1A1AA"
TEXT_WARNING = "#FBBF24"


def add_vertical_scrollbar(parent: tk.Misc, content: tk.Canvas | tk.Text) -> None:
    style = ttk.Style(parent)
    scrollbar_style = "Qmf.Vertical.TScrollbar"
    track = "Qmf.Scrollbar.trough"
    thumb = "Qmf.Scrollbar.thumb"
    if thumb not in style.element_names():
        # The Windows theme paints its own scrollbar colors. Reuse clam's
        # configurable elements here without changing the rest of the theme.
        style.element_create(track, "from", "clam", "Vertical.Scrollbar.trough")
        style.element_create(thumb, "from", "clam", "Vertical.Scrollbar.thumb")
        style.layout(scrollbar_style, [(track, {"sticky": "ns", "children": [(thumb, {"sticky": "nswe"})]})])
        style.configure(
            scrollbar_style, arrowsize=8, gripcount=0, troughcolor=BG_BUTTON,
            background="#71717A", bordercolor=BG_BUTTON,
            lightcolor="#71717A", darkcolor="#71717A",
        )
        thumb_states = [("pressed", TEXT_MUTED), ("active", "#868691")]
        style.map(scrollbar_style, background=thumb_states, lightcolor=thumb_states, darkcolor=thumb_states)

    scrollbar = ttk.Scrollbar(parent, orient="vertical", style=scrollbar_style, command=content.yview)

    def update(first: str, last: str) -> None:
        scrollbar.set(first, last)
        if float(first) <= 0 and float(last) >= 1:
            scrollbar.pack_forget()
        elif not scrollbar.winfo_manager():
            scrollbar.pack(side="right", fill="y", padx=(4, 0), before=content)

    content.configure(yscrollcommand=update)
