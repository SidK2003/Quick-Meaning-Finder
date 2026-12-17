"""Shared styling for the app's Tk windows."""

import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

BG_CARD = "#18181B"
BG_HEADER = "#202024"
BG_BUTTON = "#27272A"
BG_BUTTON_HOVER = "#3F3F46"
BG_PIN_ACTIVE = "#2563EB"
BORDER_COLOR = "#3F3F46"
TEXT_PRIMARY = "#F4F4F5"
TEXT_MUTED = "#A1A1AA"
TEXT_WARNING = "#FBBF24"


def _style_setup_checkbox(style: ttk.Style, outline: str) -> None:
    """Draw a tick and an empty box with the same outline and spacing."""
    size = style.master.winfo_pixels("10p")
    images = {}
    for disabled, selected in ((False, False), (False, True), (True, False), (True, True)):
        image = Image.new("RGBA", (84, 64))
        draw = ImageDraw.Draw(image)
        fill = ("#52525B" if disabled else BG_PIN_ACTIVE) if selected else BG_HEADER
        draw.rounded_rectangle(
            (3, 3, 61, 61), radius=8, fill=fill, outline=fill if selected else outline, width=4,
        )
        if selected:
            draw.line(((15, 33), (27, 44), (48, 21)), fill=TEXT_MUTED if disabled else TEXT_PRIMARY, width=7)
        image = image.resize((round(size * 84 / 64), size), Image.Resampling.LANCZOS)
        images[disabled, selected] = ImageTk.PhotoImage(image, master=style.master)

    # Tk stores image names, so retain the Python wrappers for the life of setup.
    style._setup_checkbox_images = images
    style.element_create(
        "Setup.Checkbutton.indicator", "image", images[False, False],
        ("disabled", "selected", images[True, True]),
        ("disabled", images[True, False]), ("selected", images[False, True]),
    )
    layout = style.layout("TCheckbutton")
    children = layout[0][1]["children"]
    children[0] = ("Setup.Checkbutton.indicator", children[0][1])
    style.layout("TCheckbutton", layout)


def style_dark_setup(style: ttk.Style) -> None:
    """Use colorable ttk controls for the setup window."""
    style.theme_use("clam")
    control_border = "#71717A"
    focus_ring = "#82AAFF"
    style.configure(
        ".", background=BG_CARD, foreground=TEXT_PRIMARY, bordercolor=BORDER_COLOR,
        lightcolor=BG_CARD, darkcolor=BG_CARD, focuscolor=focus_ring, focusthickness=1,
    )
    style.map(".", foreground=[("disabled", TEXT_MUTED)])
    style.configure("TLabelframe", relief="solid", borderwidth=1)
    style.configure("TLabelframe.Label", background=BG_CARD, foreground=TEXT_PRIMARY)
    style.configure("SetupHint.TLabel", foreground=TEXT_MUTED)

    style.configure(
        "TEntry", fieldbackground=BG_HEADER, insertcolor=TEXT_PRIMARY, padding=(6, 3),
        selectbackground=BG_PIN_ACTIVE, selectforeground=TEXT_PRIMARY, bordercolor=control_border,
    )
    style.map(
        "TEntry", background=[("readonly", BG_HEADER)], fieldbackground=[("disabled", BG_CARD)],
        bordercolor=[("focus", focus_ring)], lightcolor=[("focus", BG_HEADER)], darkcolor=[("focus", BG_HEADER)],
    )

    _style_setup_checkbox(style, control_border)
    style.map("TCheckbutton", background=[("active", "!disabled", BG_HEADER)])
    style.configure(
        "TRadiobutton", indicatorsize="10p", indicatormargin=(1, 1, 7, 1),
        indicatorbackground=BG_HEADER, indicatorforeground=TEXT_PRIMARY,
        upperbordercolor=control_border, lowerbordercolor=control_border,
    )
    style.map(
        "TRadiobutton", background=[("active", "!disabled", BG_HEADER)],
        indicatorbackground=[
            ("disabled", "selected", "#52525B"), ("disabled", BG_HEADER),
            ("selected", BG_PIN_ACTIVE), ("active", BG_BUTTON_HOVER),
        ],
        indicatorforeground=[("disabled", TEXT_MUTED)],
    )

    style.configure("TButton", background=BG_BUTTON, relief="solid", padding=(10, 4))
    style.map(
        "TButton", background=[("disabled", BG_HEADER), ("pressed", BG_CARD), ("active", BG_BUTTON_HOVER)],
        bordercolor=[("focus", focus_ring)], lightcolor=[("pressed", BG_CARD)], darkcolor=[("pressed", BG_CARD)],
    )
    style.configure("SetupPrimary.TButton", background=BG_PIN_ACTIVE, bordercolor=BG_PIN_ACTIVE)
    style.map(
        "SetupPrimary.TButton", background=[("disabled", BG_HEADER), ("pressed", "#1E40AF"), ("active", "#1D4ED8")],
        bordercolor=[("focus", focus_ring), ("disabled", BORDER_COLOR)],
    )
    style.configure(
        "Horizontal.TProgressbar", background=BG_PIN_ACTIVE, troughcolor=BG_HEADER,
        lightcolor=BG_PIN_ACTIVE, darkcolor=BG_PIN_ACTIVE,
    )


def add_vertical_scrollbar(parent: tk.Misc, content: tk.Canvas | tk.Text | tk.Listbox) -> None:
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
