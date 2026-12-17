"""Search the bundled list by code, English name or native name."""

import tkinter as tk
from tkinter import messagebox
from typing import Callable

from .languages import LANGUAGES
from .ui_style import BG_BUTTON, BG_CARD, BG_PIN_ACTIVE, TEXT_MUTED, TEXT_PRIMARY, add_vertical_scrollbar


def choose_language(root: tk.Tk, current: str, save: Callable[[str], None]) -> None:
    existing = root.children.get("languages")
    if existing is not None:
        existing.lift()
        existing.children["search"].focus_force()
        return
    win = tk.Toplevel(root, name="languages", bg=BG_CARD, padx=18, pady=16)
    win.title("Explanation Language")
    win.attributes("-topmost", True)
    win.minsize(365, 390)
    style = dict(bg=BG_CARD, fg=TEXT_PRIMARY)
    tk.Label(win, text="Explain in", font=("Segoe UI", 14, "bold"), **style).pack(anchor="w")
    tk.Label(win, text="Search by English or native name", **style).pack(anchor="w", pady=(6, 4))
    query = tk.StringVar(win)
    search = tk.Entry(win, name="search", textvariable=query, bg=BG_BUTTON, fg=TEXT_PRIMARY,
                      insertbackground=TEXT_PRIMARY, font=("Segoe UI", 11), relief="flat")
    search.pack(fill="x", ipady=5)
    frame = tk.Frame(win, bg=BG_CARD)
    frame.pack(fill="both", expand=True, pady=10)
    choices = tk.Listbox(frame, font=("Segoe UI", 11), height=12, exportselection=False,
                         selectbackground=BG_PIN_ACTIVE, selectforeground=TEXT_PRIMARY,
                         relief="flat", highlightthickness=0, **style)
    choices.pack(fill="both", expand=True)
    add_vertical_scrollbar(frame, choices)
    tk.Label(win, text="Other languages require local AI. Quality varies by model.",
             bg=BG_CARD, fg=TEXT_MUTED, wraplength=340, justify="left").pack(anchor="w")
    codes = []

    def select(index):
        choices.selection_clear(0, "end")
        choices.selection_set(index)
        choices.activate(index)
        choices.see(index)

    def move(event):
        if codes:
            delta = 1 if event.keysym == "Down" else -1
            index = choices.index("active") + delta
            select(max(0, min(index, len(codes) - 1)))
        return "break"

    def refresh(*_args):
        needle = query.get().strip().casefold()
        choices.delete(0, "end")
        codes.clear()
        for code, (name, native) in sorted(LANGUAGES.items(), key=lambda item: item[1]):
            if needle == code or needle in (name + " " + native).casefold():
                codes.append(code)
                choices.insert("end", f"{name}  ·  {native}" if native and name != native else name)
        if codes:
            select(codes.index(current) if not needle and current in codes else 0)
        apply.config(state="normal" if codes else "disabled")

    def confirm(_event=None):
        if choices.curselection():
            try:
                save(codes[choices.curselection()[0]])
            except (OSError, ValueError) as exc:
                messagebox.showerror(win.title(), str(exc), parent=win)
                return
            win.destroy()

    actions = tk.Frame(win, bg=BG_CARD)
    actions.pack(fill="x", pady=(12, 0))
    apply = tk.Button(actions, text="Save", command=confirm, bg=BG_PIN_ACTIVE, fg="white", width=10)
    apply.pack(side="right")
    tk.Button(actions, text="Cancel", command=win.destroy, bg=BG_BUTTON,
              fg=TEXT_PRIMARY, width=10).pack(side="right", padx=8)
    query.trace_add("write", refresh)
    for widget in (search, choices):
        widget.bind("<Up>", move)
        widget.bind("<Down>", move)
    win.bind("<Return>", confirm)
    win.bind("<Escape>", lambda _event: win.destroy())
    choices.bind("<Double-Button-1>", confirm)
    refresh()
    search.focus_force()
