"""A searchable, resizable window for saved explanations."""

from collections import Counter
from datetime import date, datetime, timedelta
import sqlite3
from textwrap import shorten
import tkinter as tk
from tkinter import messagebox
from typing import Callable

from PIL import Image, ImageDraw, ImageTk

from .branding import APP_NAME
from .windows_theme import darken_window_frame, high_contrast_enabled
from .app_icon import set_window_icon
from .saved_terms import SavedTerm, SavedTermsStore, SavedTermsView
from .ui_style import (
    ACTION_FONT, BG_BUTTON, BG_BUTTON_HOVER, BG_CARD, BG_HEADER, BODY_FONT,
    BRASS, FIELD_EDGE, FOCUS_RING, HINT_FONT, QUESTION_FONT, SEMIBOLD, TITLE_FONT,
    SAVED_CARD_BORDER, TEXT_MUTED, TEXT_PRIMARY, add_vertical_scrollbar,
)


PAGE_SIZE = 40


def _preview(text: str, width: int) -> str:
    compact = " ".join(text.split())
    if len(compact) <= width:
        return compact
    return shorten(compact, width=width, placeholder="…")[:-1].rstrip(". …") + "…"


def _dropdown_arrow(window: tk.Toplevel) -> ImageTk.PhotoImage:
    # Leave space between the text and the arrow, even at high DPI.
    image = Image.new("RGBA", (80, 48))
    ImageDraw.Draw(image).polygon([(36, 14), (76, 14), (56, 36)], fill=TEXT_MUTED)
    size = window.winfo_pixels("9p")
    return ImageTk.PhotoImage(image.resize((round(size * 5 / 3), size), Image.Resampling.LANCZOS), master=window)


def _date_label(day: date, today: date) -> str:
    if day == today:
        return "Today"
    if day == today - timedelta(days=1):
        return "Yesterday"
    return f"{day.day} {day:%b %Y}"


def _button(parent: tk.Misc, text: str, command: Callable[[], None], **style) -> tk.Button:
    return tk.Button(
        parent, text=text, command=command, fg=TEXT_PRIMARY, activeforeground=TEXT_PRIMARY,
        activebackground=BG_BUTTON_HOVER, bd=0, highlightcolor=FOCUS_RING, highlightthickness=1,
        highlightbackground=BG_HEADER, cursor="hand2",
        **{"bg": BG_BUTTON, "font": ACTION_FONT, "padx": 8, "pady": 4, **style},
    )


class SavedTermsWindow:
    def __init__(self, root: tk.Tk, store: SavedTermsStore) -> None:
        self._store = store
        self._items: list[SavedTerm] = []
        self._page_size = PAGE_SIZE
        self._expanded: set[int] = set()
        self._wrap_widgets: list[tk.Misc] = []
        self._load_error = ""

        prefs = store.load_view()
        self.window = window = tk.Toplevel(root, background=BG_CARD)
        window.withdraw()
        set_window_icon(window)
        window.title(f"Saved Terms | {APP_NAME}")
        def style_title_bar(event: tk.Event) -> None:
            if event.widget is window and not high_contrast_enabled():
                darken_window_frame(int(window.wm_frame(), 0))

        window.bind("<Map>", style_title_bar)
        width = min(max(460, prefs.width), window.winfo_screenwidth())
        height = min(max(320, prefs.height), window.winfo_screenheight() - 60)
        window.geometry(f"{width}x{height}")
        window.protocol("WM_DELETE_WINDOW", self.close)
        window.bind("<Escape>", lambda _event: self.close())

        header = tk.Frame(window, bg=BG_HEADER, padx=20, pady=14)
        header.pack(fill="x")
        tk.Label(header, text="Saved Terms", bg=BG_HEADER, fg=TEXT_PRIMARY,
                 font=(SEMIBOLD, 18)).pack(side="left")
        self._count = tk.Label(header, bg=BG_HEADER, fg=TEXT_MUTED, font=BODY_FONT)
        self._count.pack(side="right")

        toolbar = tk.Frame(window, bg=BG_CARD, padx=20, pady=12)
        toolbar.pack(fill="x")
        toolbar.columnconfigure(0, weight=1)
        self._query = tk.StringVar(window)
        self._sort = tk.StringVar(window, prefs.sort if prefs.sort == "A to Z" else "By date")
        self._density = tk.StringVar(window, prefs.density if prefs.density == "Full meanings" else "Compact")
        for column, label in enumerate(("Search saved terms", "Sort", "View")):
            tk.Label(toolbar, text=label, bg=BG_CARD, fg=TEXT_MUTED,
                     font=HINT_FONT).grid(row=0, column=column, sticky="w", padx=(8 if column else 0, 0), pady=(0, 4))
        self._search = tk.Entry(
            toolbar, textvariable=self._query, bg=BG_BUTTON, fg=TEXT_PRIMARY, insertbackground=BRASS,
            relief="flat", font=BODY_FONT, highlightthickness=1, width=1,
            highlightbackground=FIELD_EDGE, highlightcolor=FOCUS_RING,
        )
        self._search.grid(row=1, column=0, sticky="ew", ipady=5)
        self._arrow = _dropdown_arrow(window)
        for column, variable, options in (
            (1, self._sort, ("By date", "A to Z")),
            (2, self._density, ("Compact", "Full meanings")),
        ):
            selector = tk.OptionMenu(toolbar, variable, *options)
            selector.configure(
                bg=BG_BUTTON, fg=TEXT_PRIMARY, activebackground=BG_BUTTON_HOVER, activeforeground=TEXT_PRIMARY,
                bd=0, relief="flat", anchor="w", font=HINT_FONT, takefocus=True,
                indicatoron=False, image=self._arrow, compound="right", padx=8,
                highlightthickness=1, highlightbackground=FIELD_EDGE, highlightcolor=FOCUS_RING,
            )
            selector["menu"].configure(
                bg=BG_BUTTON, fg=TEXT_PRIMARY, activebackground=BG_BUTTON_HOVER, activeforeground=TEXT_PRIMARY,
                font=HINT_FONT,
            )
            # With an image, Tk measures width in pixels. Reserve the longest option.
            selector.configure(width=max(window.tk.call("font", "measure", HINT_FONT, value)
                                         for value in options) + self._arrow.width())
            selector.grid(row=1, column=column, sticky="nsew", padx=(8, 0))

        # The search column expands to fill spare space. At high DPI its label
        # and the two selectors must still fit at the narrowest window size.
        toolbar.update_idletasks()
        window.minsize(max(460, toolbar.winfo_reqwidth()), 320)

        body = tk.Frame(window, bg=BG_CARD)
        body.pack(fill="both", expand=True, padx=(20, 10), pady=(0, 12))
        self._canvas = tk.Canvas(body, background=BG_CARD, bd=0, highlightthickness=0, yscrollincrement=24)
        self._canvas.pack(side="left", fill="both", expand=True)
        add_vertical_scrollbar(body, self._canvas)
        self._list = tk.Frame(self._canvas, bg=BG_CARD, padx=1)
        self._list_id = self._canvas.create_window((0, 0), window=self._list, anchor="nw")
        self._list.bind("<Configure>", self._update_scroll_region)
        self._canvas.bind("<Configure>", self._resize_list)
        window.bind("<MouseWheel>", self._scroll)
        window.bind("<Control-f>", lambda _event: self._search.focus_set())
        for value in (self._query, self._sort, self._density):
            value.trace_add("write", self._reset_list)

    def show(self) -> None:
        self.refresh()
        self.window.deiconify()
        self.window.lift()
        self._search.focus_force()

    def close(self) -> None:
        if self.window.state() == "withdrawn":
            return
        try:
            self._store.save_view(SavedTermsView(
                self._sort.get(), self._density.get(), self.window.winfo_width(), self.window.winfo_height(),
            ))
        except (OSError, sqlite3.Error) as error:
            print(f"[saved terms] Could not save the window preferences: {error}")
        self.window.withdraw()

    def refresh(self) -> None:
        try:
            self._items = self._store.list()
            self._load_error = ""
        except (OSError, sqlite3.Error) as error:
            self._items = []
            self._load_error = "Saved terms could not be opened. Try reopening this window."
            print(f"[saved terms] {error}")
        self._reset_list()

    def _reset_list(self, *_args) -> None:
        self._page_size = PAGE_SIZE
        self._expanded.clear()
        self._render()
        self._canvas.yview_moveto(0)

    def _render(self) -> None:
        for child in self._list.winfo_children():
            child.destroy()
        self._wrap_widgets.clear()
        query = self._query.get().strip().casefold()
        items = [entry for entry in self._items if query in entry.text.casefold() or query in entry.meaning.casefold()]
        by_date = self._sort.get() == "By date"
        if not by_date:
            items.sort(key=lambda entry: entry.text.strip().casefold())
        self._count.config(text=f"{len(items)} of {len(self._items)} saved" if query else f"{len(items)} saved")

        if not items:
            empty = "No matching terms." if query else "Use Save in an explanation popup to add your first term."
            tk.Label(self._list, text=self._load_error or empty, bg=BG_CARD, fg=TEXT_MUTED,
                     font=BODY_FONT).pack(anchor="w", pady=16)
            return

        days = Counter(datetime.fromtimestamp(entry.saved_at).date() for entry in items) if by_date else {}
        today = date.today()
        previous_day = None
        for entry in items[:self._page_size]:
            if by_date:
                day = datetime.fromtimestamp(entry.saved_at).date()
                if day != previous_day:
                    heading = f"{_date_label(day, today)}  ·  {days[day]} saved"
                    tk.Label(self._list, text=heading, bg=BG_CARD, fg=TEXT_MUTED,
                             font=QUESTION_FONT).pack(anchor="w", pady=(12, 6))
                    previous_day = day
            self._add_entry(entry)
        if len(items) > self._page_size:
            _button(self._list, "Show more", self._show_more).pack(anchor="w", pady=8)

    def _add_entry(self, entry: SavedTerm) -> None:
        row = tk.Frame(self._list, bg=BG_HEADER, pady=6, padx=9, highlightthickness=1,
                       highlightbackground=SAVED_CARD_BORDER, highlightcolor=SAVED_CARD_BORDER)
        row.pack(fill="x", pady=(0, 5))
        preview = _preview(entry.meaning, 140)
        short_title = _preview(entry.text, 84)
        actions = tk.Frame(row, bg=BG_HEADER)
        title = _button(
            row, short_title, lambda: self._toggle_entry(entry, title, meaning, actions, short_title, preview),
            bg=BG_HEADER, anchor="w", justify="left", font=TITLE_FONT, padx=2,
        )
        title.pack(fill="x")
        meaning = tk.Label(row, bg=BG_HEADER, fg=TEXT_PRIMARY, anchor="w", justify="left",
                           font=BODY_FONT, padx=3, pady=3)
        meaning.pack(fill="x")
        source = tk.Label(actions, text=entry.source or "Source unknown", bg=BG_HEADER, fg=TEXT_MUTED,
                          anchor="w", justify="left", font=HINT_FONT, padx=3)
        source.pack(fill="x")
        buttons = tk.Frame(actions, bg=BG_HEADER)
        buttons.pack(fill="x", pady=(4, 0))
        _button(buttons, "Copy text", lambda: self._copy(entry.text)).pack(side="left")
        _button(buttons, "Copy meaning", lambda: self._copy(entry.meaning)).pack(side="left", padx=6)
        _button(buttons, "Remove", lambda: self._remove(entry)).pack(side="right")
        self._wrap_widgets.extend((title, meaning, source))
        for widget in (title, meaning, source):
            widget.configure(wraplength=max(220, self._canvas.winfo_width() - 28))
        self._show_entry(entry, title, meaning, actions, short_title, preview)
        def shade(color: str) -> None:
            for widget in (row, title, meaning, actions, buttons, source):
                widget.configure(bg=color)
            title.configure(highlightbackground=color)

        row.bind("<Enter>", lambda _: shade(BG_BUTTON_HOVER))
        row.bind("<Leave>", lambda _: shade(BG_HEADER))
        meaning.configure(cursor="hand2")
        meaning.bind("<Button-1>", lambda _event: title.invoke())
        title.bind("<Return>", lambda _event: title.invoke())

    def _toggle_entry(self, entry, title, meaning, actions, short_title, preview) -> None:
        if entry.id in self._expanded:
            self._expanded.remove(entry.id)
        else:
            self._expanded.add(entry.id)
        self._show_entry(entry, title, meaning, actions, short_title, preview)

    def _show_entry(self, entry, title, meaning, actions, short_title, preview) -> None:
        expanded = entry.id in self._expanded
        full = expanded or self._density.get() == "Full meanings"
        title.config(text=entry.text if full else short_title)
        meaning.config(text=entry.meaning if full else preview)
        if expanded:
            actions.pack(fill="x", pady=(5, 0))
        else:
            actions.pack_forget()

    def _show_more(self) -> None:
        offset = self._canvas.canvasy(0)
        self._page_size += PAGE_SIZE
        self._render()
        self.window.update_idletasks()
        bounds = self._canvas.bbox(self._list_id)
        if bounds and bounds[3]:
            self._canvas.yview_moveto(offset / bounds[3])

    def _remove(self, entry: SavedTerm) -> None:
        if messagebox.askyesno("Remove saved term", "Remove this saved explanation?", parent=self.window):
            try:
                self._store.delete(entry.id)
            except (OSError, sqlite3.Error):
                messagebox.showerror("Saved Terms", "This saved term could not be removed.", parent=self.window)
            else:
                self.refresh()

    def _copy(self, text: str) -> None:
        self.window.clipboard_clear()
        self.window.clipboard_append(text)

    def _resize_list(self, event: tk.Event) -> None:
        self._canvas.itemconfigure(self._list_id, width=event.width)
        for widget in self._wrap_widgets:
            widget.configure(wraplength=max(220, event.width - 28))
        self._update_scroll_region(event)

    def _update_scroll_region(self, _event: tk.Event) -> None:
        _, _, right, bottom = self._canvas.bbox(self._list_id)
        # A region shorter than the viewport lets Tk move the content within it.
        self._canvas.configure(scrollregion=(0, 0, right, max(bottom, self._canvas.winfo_height())))

    def _scroll(self, event: tk.Event) -> None:
        first, last = self._canvas.yview()
        if first > 0 or last < 1:
            self._canvas.yview_scroll(-int(event.delta / 120) * 3, "units")
