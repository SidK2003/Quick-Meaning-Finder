"""Shared colors for the explanation card and Saved Terms window."""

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
    scrollbar = ttk.Scrollbar(parent, orient="vertical", command=content.yview)

    def update(first: str, last: str) -> None:
        scrollbar.set(first, last)
        if float(first) <= 0 and float(last) >= 1:
            scrollbar.pack_forget()
        elif not scrollbar.winfo_manager():
            scrollbar.pack(side="right", fill="y", padx=(4, 0))

    content.configure(yscrollcommand=update)
