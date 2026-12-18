"""
popup_ui.py — Compact, DPI-aware frameless popup card built with `tkinter`.

Why `tkinter`?
It ships inside Python itself (0 MB extra download, instant startup, tiny RAM).
By pairing it with Windows DPI awareness + Windows 11 DWM rounded corners,
we get a clean floating card that hovers near your cursor above any window.

Thread safety note for beginners:
`tkinter` widgets can ONLY be modified from the main thread. Background worker
threads put messages into `self._ui_queue`, and `_poll_queue()` reads them
safely on the main thread every 20 ms via `root.after()`.
"""

import ctypes
from ctypes import wintypes
from os.path import commonprefix
import queue
import sqlite3
import tkinter as tk
from tkinter import font, messagebox
from typing import Callable

from .markdown import plain_text, spans
from .capture import SelectionRequest
from .llm_client import FollowUpHistory
from .saved_terms import SavedTermsStore
from .saved_terms_ui import SavedTermsWindow
from .ui_style import (
    BG_BUTTON, BG_BUTTON_HOVER, BG_CARD, BG_HEADER, BG_PIN_ACTIVE, BORDER_COLOR,
    TEXT_MUTED, TEXT_PRIMARY, TEXT_WARNING, add_vertical_scrollbar,
)

# ---------------------------------------------------------------------------
# Dimensions for the dark floating card
# ---------------------------------------------------------------------------
CARD_WIDTH = 360
RESIZE_BORDER = 5
MIN_TEXT_LINES = 3
MAX_TEXT_LINES = 11
MAX_QUESTION_CHARS = 400
MAX_FOLLOW_UPS = 4
MAX_PINS = 3

# Extended Win32 styles for the floating quick-search button
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
SW_SHOWNOACTIVATE = 4
GA_ROOT = 2

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
_user32.GetAncestor.restype = wintypes.HWND
_user32.GetForegroundWindow.argtypes = []
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
_user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
_user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
_user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.ShowWindow.restype = wintypes.BOOL


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", wintypes.DWORD),
    ]


def _enable_dpi_awareness() -> None:
    """Make text crisp on high-DPI displays (must run before creating tk.Tk)."""
    try:
        # 2 = PROCESS_PER_MONITOR_DPI_AWARE
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _apply_win11_rounded_corners(window: tk.Toplevel) -> None:
    """Ask Windows 11 Desktop Window Manager for native rounded card corners."""
    try:
        window.update_idletasks()
        # GA_ROOT = 2 reliably retrieves the top-level HWND even for overrideredirect windows
        hwnd = ctypes.windll.user32.GetAncestor(window.winfo_id(), 2)
        if not hwnd:
            hwnd = window.winfo_id()
        # DWMWA_WINDOW_CORNER_PREFERENCE = 33, DWMWCP_ROUND = 2
        preference = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd,
            33,
            ctypes.byref(preference),
            ctypes.sizeof(preference),
        )
    except Exception:
        # Fails silently on Windows 10 or older builds — card still looks clean
        pass


def _make_non_activating_toolwindow(window: tk.Toplevel) -> None:
    """
    Mark a Toplevel window as WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW so it never
    steals focus from the user's browser/PDF/editor or shows up in Alt+Tab.
    """
    try:
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetAncestor(window.winfo_id(), 2)
        if not hwnd:
            hwnd = window.winfo_id()
        ex_style = _user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        _user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, ex_style | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
    except Exception:
        pass


def _get_work_area_for_point(x: int, y: int) -> tuple[int, int, int, int]:
    """Return `(left, top, right, bottom)` work area of the monitor under `(x, y)`."""
    try:
        user32 = ctypes.windll.user32
        pt = wintypes.POINT(x, y)
        # MONITOR_DEFAULTTONEAREST = 2
        hmon = user32.MonitorFromPoint(pt, 2)
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            r = info.rcWork
            return r.left, r.top, r.right, r.bottom
    except Exception:
        pass
    return 0, 0, 1920, 1080


def _action_button(parent: tk.Misc, label: str, command: Callable[[], None]) -> tk.Button:
    return tk.Button(
        parent, text=label, command=command, bg=BG_BUTTON, fg=TEXT_PRIMARY,
        activebackground=BG_BUTTON_HOVER, activeforeground=TEXT_PRIMARY,
        disabledforeground=TEXT_MUTED, bd=0, font=("Segoe UI", 8), padx=7, pady=4,
        cursor="hand2",
    )


class MeaningPopupManager:
    """Manage one transient card and up to three pinned conversations on a single Tk root."""

    def __init__(
        self,
        on_close_request: Callable[[int], None],
        on_float_click: Callable[[SelectionRequest, int, int, bool], None] | None = None,
        on_retry_request: Callable[[str, int, str], int | None] | None = None,
        float_timeout_ms: int = 3500,
        on_follow_up: Callable[[int, str, str, str, FollowUpHistory, str, str], int | None] | None = None,
        saved_terms: SavedTermsStore | None = None,
        ai_action: Callable[[], str | None] = lambda: None,
        on_setup_ai: Callable[[], None] | None = None,
        ai_miss_message: Callable[[str], str] = lambda _lang: "No dictionary entry found.",
    ) -> None:
        _enable_dpi_awareness()

        self._on_close_request = on_close_request
        self._on_float_click = on_float_click
        self._on_retry_request = on_retry_request
        self._on_follow_up = on_follow_up
        self._ai_action = ai_action
        self._on_setup_ai = on_setup_ai
        self._ai_miss_message = ai_miss_message
        self.setup_open = False
        self._saved_terms = saved_terms
        self._saved_terms_window: SavedTermsWindow | None = None
        self._float_timeout_ms = float_timeout_ms

        # Hidden root keeps tkinter alive in the background without a taskbar window
        self.root = tk.Tk()
        self.root.withdraw()
        root_hwnd = self.root.winfo_id()
        self.clipboard_hwnd = _user32.GetAncestor(root_hwnd, GA_ROOT) or root_hwnd

        self._ui_queue: queue.Queue[tuple] = queue.Queue()
        self._active: ExplanationCard | None = None
        self._pins: list[ExplanationCard] = []
        # Phase 2: Floating quick-search button state
        self._float_win: tk.Toplevel | None = None
        self._float_label: tk.Label | None = None
        self._float_after_id: str | None = None
        self._float_request: SelectionRequest | None = None
        self._float_pos: tuple[int, int] = (0, 0)

    def run_mainloop(self) -> None:
        """Start processing queued UI events and enter tkinter's main loop."""
        self.root.after(20, self._poll_queue)
        self.root.mainloop()

    def stop(self) -> None:
        """Close any popup and exit tkinter cleanly from any thread."""
        self._ui_queue.put(("quit_app",))

    # -----------------------------------------------------------------------
    # Thread-safe methods called by background workers
    # -----------------------------------------------------------------------
    def post_open_card(
        self, request_id: int, term: str, x: int, y: int, status: str, original_text: str | None = None, language: str = "en",
        *, ask: bool = False,
    ) -> None:
        self._ui_queue.put(("open_card", request_id, term, x, y, status, original_text, language, ask))

    def ask_from_active(self, hwnd: int, open_ask: Callable[[str, int, int, str], None]) -> bool:
        card = self._active
        if not card or hwnd != card._popup_hwnd or not card._current_term:
            return False

        def replace() -> None:
            if card is self._active and not card._editing_follow_up:
                open_ask(card._current_term, card._popup.winfo_x() - 14, card._popup.winfo_y() - 18,
                         card._original_text)

        self.post_callback(replace)
        return True

    def post_status(self, request_id: int, status: str) -> None:
        self._ui_queue.put(("status", request_id, status))

    def post_begin_stream(self, request_id: int) -> None:
        self._ui_queue.put(("begin_stream", request_id))

    def post_token(self, request_id: int, token: str) -> None:
        self._ui_queue.put(("token", request_id, token))

    def post_done(self, request_id: int, *, source: str | None = None) -> None:
        self._ui_queue.put(("done", request_id, source))

    def post_lookup_result(
        self,
        request_id: int,
        answer: str,
        status: str,
        *,
        source: str | None = None,
    ) -> None:
        """Show a complete dictionary or cached AI answer."""
        self._ui_queue.put(("lookup_result", request_id, answer, status, source))

    def post_error(self, request_id: int, message: str) -> None:
        self._ui_queue.put(("error", request_id, message))

    def post_notice(self, request_id: int, title: str, message: str, x: int, y: int) -> None:
        self._ui_queue.put(("notice", request_id, title, message, x, y))

    def post_ai_miss(self, request_id: int) -> None:
        self._ui_queue.put(("ai_miss", request_id))

    def post_setup_ai(self, open_setup: Callable[[], None]) -> None:
        self._ui_queue.put(("setup_ai", open_setup))

    def post_callback(self, callback: Callable[[], None]) -> None:
        self._ui_queue.put(("callback", callback))

    def _cards(self) -> list["ExplanationCard"]:
        return self._pins + ([self._active] if self._active else [])

    def _open_ai_setup(self, open_setup: Callable[[], None]) -> None:
        self.setup_open = True
        for card in self._cards():
            if card._is_streaming:
                card.close_popup()
            else:
                card._popup.withdraw()
        try:
            open_setup()
        finally:
            self.setup_open = False
            for card in self._cards():
                card._popup.deiconify()
                card._set_streaming(False)

    def post_show_float_button(self, request: SelectionRequest, x: int, y: int) -> None:
        """Show the tiny quick-search pill near `(x, y)` without stealing focus."""
        self._ui_queue.put(("show_float", request, x, y))

    def post_open_saved_terms(self) -> None:
        self._ui_queue.put(("open_saved_terms",))

    def post_hide_float_button(self) -> None:
        """Hide the floating quick-search button if it is visible."""
        self._ui_queue.put(("hide_float",))

    def post_close_streams(self, through_request: int) -> None:
        self._ui_queue.put(("close_streams", through_request))

    def post_dismiss_on_input(self, clicked_window: int | None = None) -> bool:
        # Hooks run off the Tk thread. Pinned windows must never block external selection.
        card = self._active
        if self.setup_open or card is None:
            return False
        if clicked_window is None or clicked_window != card._popup_hwnd:
            self._ui_queue.put(("dismiss_on_input", card))
        return True

    def post_dismiss_on_key(self) -> bool:
        card = self._active
        if card and card._editing_follow_up and _user32.GetForegroundWindow() == card._popup_hwnd:
            return False
        return self.post_dismiss_on_input()

    def _new_card(self, language: str) -> "ExplanationCard":
        if self._active:
            self._active.close_popup()
        self._hide_float_button()
        self._active = ExplanationCard(self, language)
        return self._active

    def _poll_queue(self) -> None:
        try:
            while True:
                event = self._ui_queue.get_nowait()
                kind = event[0]

                if kind == "quit_app":
                    self._hide_float_button()
                    for card in self._cards():
                        card.close_popup()
                    if self._saved_terms_window is not None:
                        self._saved_terms_window.close()
                    if self.setup_open:
                        for child in self.root.winfo_children():
                            if isinstance(child, tk.Toplevel):
                                child.destroy()
                    self.root.quit()
                    return

                elif kind == "setup_ai":
                    # Continue servicing shutdown and tray events during wait_window.
                    self.root.after_idle(self._open_ai_setup, event[1])

                elif kind == "callback":
                    self.root.after_idle(event[1])

                elif kind == "show_float":
                    _, request, x, y = event
                    if request.still_current():
                        self._show_float_button(request, x, y)

                elif kind == "open_saved_terms":
                    self._open_saved_terms()

                elif kind == "hide_float":
                    self._hide_float_button()

                elif kind == "dismiss_on_input":
                    if event[1] is self._active:
                        self._active.close_popup()

                elif kind == "close_streams":
                    for card in self._cards():
                        if card._current_request_id <= event[1]:
                            if card._is_streaming:
                                card.close_popup()
                            else:
                                card._set_streaming(False)

                elif kind == "open_card":
                    _, req_id, term, x, y, status, original_text, language, ask = event
                    self._new_card(language)._open_card(req_id, term, x, y, status, original_text, ask=ask)

                elif kind == "notice":
                    _, req_id, title, message, x, y = event
                    card = self._new_card("en")
                    card._open_card(req_id, title, x, y, "Info")
                    card._current_term = card._original_text = ""
                    card._replace_body_text(message, tag="muted")
                    card._set_streaming(False)

                else:
                    for card in self._cards():
                        if card._current_request_id == event[1]:
                            card.handle_event(event)
                            break

        except queue.Empty:
            pass

        self.root.after(20, self._poll_queue)

    def _open_saved_terms(self) -> None:
        if self._saved_terms is None:
            return
        self._hide_float_button()
        if self._active:
            self._active.close_popup()
        try:
            if self._saved_terms_window is None:
                self._saved_terms_window = SavedTermsWindow(self.root, self._saved_terms)
            self._saved_terms_window.show()
        except (OSError, sqlite3.Error) as error:
            print(f"[saved terms] Could not open the library: {error}")
            messagebox.showerror("Saved Terms", "The saved terms database could not be opened.", parent=self.root)

    def _ensure_float_window(self) -> None:
        if self._float_win is not None and self._float_win.winfo_exists():
            return

        win = tk.Toplevel(self.root)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg=BORDER_COLOR)

        inner = tk.Frame(win, bg=BG_CARD)
        inner.pack(fill="both", expand=True, padx=1, pady=1)

        def button(text: str, ask: bool) -> tk.Label:
            label = tk.Label(inner, text=text, bg=BG_CARD, fg=TEXT_PRIMARY,
                             font=("Segoe UI", 9, "bold"), padx=11, pady=5, cursor="hand2")

            def click(_event: tk.Event) -> None:
                request = self._float_request
                x, y = self._float_pos
                self._hide_float_button()
                if request and self._on_float_click:
                    self._on_float_click(request, x, y, ask)

            label.bind("<Enter>", lambda _: label.config(bg=BG_PIN_ACTIVE, fg="#FFFFFF"))
            label.bind("<Leave>", lambda _: label.config(bg=BG_CARD, fg=TEXT_PRIMARY))
            label.bind("<Button-1>", click)
            return label

        self._float_win = win
        self._float_label = button("Explain", False)
        self._float_label.pack(side="left")
        self._float_divider = tk.Frame(inner, width=1, bg=BORDER_COLOR)
        self._float_ask = button("Ask", True)
        _make_non_activating_toolwindow(win)
        _apply_win11_rounded_corners(win)

    def _show_float_button(self, request: SelectionRequest, x: int, y: int) -> None:
        self._ensure_float_window()
        if not self._float_win or not self._float_label:
            return

        if self._float_after_id is not None:
            try:
                self.root.after_cancel(self._float_after_id)
            except Exception:
                pass
            self._float_after_id = None

        self._float_request = request
        self._float_pos = (x, y)
        self._float_label.config(bg=BG_CARD, fg=TEXT_PRIMARY)

        if self._ai_action():
            self._float_ask.pack_forget()
            self._float_divider.pack_forget()
        else:
            self._float_divider.pack(side="left", fill="y", pady=5)
            self._float_ask.config(bg=BG_CARD, fg=TEXT_PRIMARY)
            self._float_ask.pack(side="left")
        self._float_win.update_idletasks()
        w = max(72, self._float_win.winfo_reqwidth())
        h = max(28, self._float_win.winfo_reqheight())
        left, top, right, bottom = _get_work_area_for_point(x, y)

        # Place slightly above-right of the cursor (or flip below if near top edge)
        pos_x = x + 10
        pos_y = y - h - 10
        if pos_x + w > right - 8:
            pos_x = max(left + 8, x - w - 10)
        if pos_y < top + 8:
            pos_y = min(bottom - h - 8, y + 18)

        self._float_win.geometry(f"{w}x{h}+{pos_x}+{pos_y}")

        # Ensure WS_EX_NOACTIVATE is set before showing so browser/PDF keeps focus
        _make_non_activating_toolwindow(self._float_win)
        hwnd = _user32.GetAncestor(self._float_win.winfo_id(), 2) or self._float_win.winfo_id()
        self._float_win.deiconify()
        _user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
        self._float_win.lift()

        self._float_after_id = self.root.after(self._float_timeout_ms, self._hide_float_button)

    def _hide_float_button(self) -> None:
        self._float_request = None
        if self._float_after_id is not None:
            try:
                self.root.after_cancel(self._float_after_id)
            except Exception:
                pass
            self._float_after_id = None

        if self._float_win is not None and self._float_win.winfo_exists():
            self._float_win.withdraw()


class ExplanationCard:
    """Own one window and its conversation. The manager routes events by request ID."""

    def __init__(self, manager: MeaningPopupManager, language: str) -> None:
        self.manager = manager
        self.root = manager.root
        self.language = language
        self._render_job: str | None = None
        self._dictionary = False
        self._popup: tk.Toplevel | None = None
        self._popup_hwnd: int | None = None
        self._drag_offset: tuple[int, int] | None = None
        self._resize_origin: tuple[int, int, int, int, int, int] | None = None
        self._manually_resized = False
        self._text_box: tk.Text | None = None
        self._term_label: tk.Label | None = None
        self._status_label: tk.Label | None = None
        self._copy_btn: tk.Button | None = None
        self._copy_selection_btn: tk.Button | None = None
        self._save_btn: tk.Button | None = None
        self._retry_btn: tk.Button | None = None
        self._follow_up_btn: tk.Button | None = None
        self._pin_btn: tk.Button | None = None
        self._follow_up_frame: tk.Frame | None = None
        self._follow_up_entry: tk.Entry | None = None
        self._ask_btn: tk.Button | None = None
        self._actions_frame: tk.Frame | None = None

        self._current_request_id = 0
        self._current_term = ""
        self._original_text = ""
        self._current_answer = ""
        self._answer_source: str | None = None
        self._follow_ups: list[tuple[str, str]] = []
        self._follow_up_sources: list[str] = []
        self._pending_question = ""
        self._pending_answer = ""
        self._composing_ask = False
        self._initial_question = ""
        self._editing_follow_up = False
        self._is_pinned = False
        self._is_streaming = False
        self._opened_at_ms = 0

    def handle_event(self, event: tuple) -> None:
        kind = event[0]
        if kind == "ai_miss":
            self._replace_body_text(self.manager._ai_miss_message(self.language), tag="muted")
            self._set_status("Dictionary" if self.language == "en" else "AI required")
            self._set_streaming(False)
            return
        if kind == "status":
            _, req_id, status = event
            if req_id == self._current_request_id and self._status_label:
                self._status_label.config(text=status)

        elif kind == "begin_stream":
            self._cancel_render()
            _, req_id = event
            if req_id == self._current_request_id:
                if self._pending_question:
                    self._begin_follow_up_reply()
                else:
                    self._current_answer = ""
                    self._answer_source = None
                    self._begin_answer()
                self._set_streaming(True)

        elif kind == "token":
            _, req_id, token = event
            if req_id == self._current_request_id:
                self._append_token(token)

        elif kind == "done":
            _, req_id, source = event
            if req_id == self._current_request_id:
                self._finalize_answer(source)

        elif kind == "lookup_result":
            _, req_id, answer, status, source = event
            if req_id == self._current_request_id:
                self._show_lookup_result(answer, status, source)

        elif kind == "error":
            _, req_id, message = event
            if req_id == self._current_request_id:
                self._show_error(message)

    def _open_card(
        self, request_id: int, term: str, x: int, y: int, status: str, original_text: str | None = None,
        *, ask: bool = False,
    ) -> None:
        self._composing_ask = ask
        self._current_request_id = request_id
        self._current_term = term
        self._original_text = term if original_text is None else original_text
        self._current_answer = ""
        self._answer_source = None
        self._is_pinned = False
        self._drag_offset = None
        self._resize_origin = None
        self._manually_resized = False

        if self._popup is None or not self._popup.winfo_exists():
            self._build_popup_window()
        self._reset_follow_up()

        display_term = term if len(term) <= 34 else (term[:31] + "...")
        if self._term_label:
            self._term_label.config(text=display_term)
        if self._status_label:
            self._status_label.config(text=status)
        if self._pin_btn:
            self._pin_btn.config(bg=BG_BUTTON, text="Pin")

        if ask:
            self._term_label.config(text="Ask")
            self._editing_follow_up = True
            self._actions_frame.pack_forget()
            self._follow_up_frame.pack(side="bottom", fill="x", padx=10, pady=(0, 8), before=self._text_box.master)
            self._text_box.config(height=2)
            self._replace_body_text(term[:256], tag="muted")
            self._set_streaming(False)
        else:
            self._replace_body_text(status, tag="muted")
            self._set_streaming(True)
        self._position_near_cursor(x, y)

        self._opened_at_ms = int(self.root.tk.call("clock", "milliseconds"))
        self._popup.deiconify()
        hwnd = self._popup.winfo_id()
        self._popup_hwnd = _user32.GetAncestor(hwnd, GA_ROOT) or hwnd
        self._popup.lift()
        if ask:
            self._popup.update_idletasks()
            box = self._text_box
            # Truncate by displayed lines, including wide and non-Latin scripts.
            if box.compare("1.0 + 2 display lines", "<", "end"):
                cut = box.index("1.0 + 2 display lines - 4 chars")
                self._replace_body_text(box.get("1.0", cut).rstrip() + "…", "muted")
            self._follow_up_entry.focus_force()
        else:
            self._popup.focus_force()

    def _build_popup_window(self) -> None:
        win = tk.Toplevel(self.root)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(
            bg=BG_CARD, highlightthickness=1,
            highlightbackground=BORDER_COLOR, highlightcolor=BORDER_COLOR,
        )
        win.rowconfigure(1, weight=1)
        win.columnconfigure(1, weight=1)
        card = tk.Frame(win, bg=BG_CARD)
        card.grid(row=1, column=1, sticky="nsew")

        # A thin gutter around the card keeps resize gestures off the controls.
        for horizontal, vertical, cursor in (
            (-1, 0, "size_we"), (1, 0, "size_we"),
            (0, -1, "size_ns"), (0, 1, "size_ns"),
            (-1, -1, "size_nw_se"), (1, 1, "size_nw_se"),
            (1, -1, "size_ne_sw"), (-1, 1, "size_ne_sw"),
        ):
            grip = tk.Frame(win, bg=BG_CARD, width=RESIZE_BORDER, height=RESIZE_BORDER, cursor=cursor)
            grip.grid(row=vertical + 1, column=horizontal + 1, sticky="nsew")
            grip.bind("<ButtonPress-1>", self._start_resize)
            grip.bind("<B1-Motion>", lambda event, x=horizontal, y=vertical: self._resize_popup(event, x, y))
            grip.bind("<ButtonRelease-1>", self._end_resize)

        # --- Header (draggable) ---
        header = tk.Frame(card, bg=BG_HEADER, height=34)
        header.pack(fill="x")
        header.pack_propagate(False)

        self._term_label = tk.Label(
            header,
            text="",
            bg=BG_HEADER,
            fg=TEXT_PRIMARY,
            font=("Segoe UI", 10, "bold"),
            anchor="w",
        )

        close_btn = tk.Button(
            header,
            text="×",
            command=self.close_popup,
            bg=BG_HEADER,
            fg=TEXT_MUTED,
            activebackground="#DC2626",
            activeforeground="#FFFFFF",
            bd=0,
            font=("Segoe UI", 12),
            width=3,
            cursor="hand2",
        )
        close_btn.pack(side="right", fill="y")

        self._pin_btn = tk.Button(
            header,
            text="Pin",
            command=self._toggle_pin,
            bg=BG_BUTTON,
            fg=TEXT_PRIMARY,
            activebackground=BG_BUTTON_HOVER,
            activeforeground=TEXT_PRIMARY,
            bd=0,
            font=("Segoe UI", 8),
            padx=8,
            pady=2,
            cursor="hand2",
        )
        self._pin_btn.pack(side="right", padx=4, pady=5)
        self._term_label.pack(side="left", fill="x", expand=True, padx=(12, 6))

        for widget in (header, self._term_label):
            widget.bind("<ButtonPress-1>", self._start_drag)
            widget.bind("<B1-Motion>", self._drag_popup)
            widget.bind("<ButtonRelease-1>", self._end_drag)

        # --- Body (auto-sizing explanation text) ---
        body_frame = tk.Frame(card, bg=BG_CARD)

        self._text_box = tk.Text(
            body_frame,
            wrap="word",
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            font=("Segoe UI", 10),
            bd=0,
            highlightthickness=0,
            height=MIN_TEXT_LINES,
            width=40,
            cursor="arrow",
            padx=2,
            pady=2,
        )
        body_font = font.Font(root=win, font=self._text_box.cget("font"))
        self._text_line_height = body_font.metrics("linespace")
        self._text_box.bind("<Map>", lambda _event: self._resize_to_fit_text())
        for name, size, weight in (("bold", 10, "bold"), ("italic", 10, "italic"),
                                   ("h1", 13, "bold"), ("h2", 12, "bold"), ("h3", 11, "bold")):
            self._text_box.tag_configure(name, font=("Segoe UI", size, weight))
        self._text_box.tag_configure("muted", foreground=TEXT_MUTED)
        self._text_box.tag_configure("warn", foreground=TEXT_WARNING)
        self._text_box.tag_configure("question", foreground=TEXT_PRIMARY, font=("Segoe UI", 10, "bold"))
        self._text_box.config(state="disabled")
        add_vertical_scrollbar(body_frame, self._text_box)
        self._text_box.pack(side="left", fill="both", expand=True)

        self._follow_up_frame = tk.Frame(card, bg=BG_CARD)
        self._follow_up_frame.columnconfigure(0, weight=1)
        self._request_text = tk.StringVar(win)
        self._follow_up_entry = tk.Entry(
            self._follow_up_frame, textvariable=self._request_text,
            bg=BG_BUTTON, fg=TEXT_PRIMARY, insertbackground=TEXT_PRIMARY,
            readonlybackground=BG_BUTTON, relief="flat", highlightthickness=1, highlightbackground=BORDER_COLOR,
            highlightcolor=TEXT_MUTED, font=("Segoe UI", 10),
        )
        self._follow_up_entry.grid(row=0, column=0, sticky="ew", ipady=4)
        # An overlay keeps the hint out of the entry value, including on paste and submit.
        hint = tk.Label(self._follow_up_entry, text="Ask anything…",
                        anchor="w", bg=BG_BUTTON, fg=TEXT_MUTED, font=("Segoe UI", 9), cursor="xterm")
        hint.bind("<Button-1>", lambda _event: self._follow_up_entry.focus_set())

        def show_hint(*_args) -> None:
            if self._request_text.get():
                hint.place_forget()
            else:
                hint.place(x=5, rely=0.5, anchor="w", relwidth=1, width=-8)

        self._request_text.trace_add("write", show_hint)
        show_hint()
        self._follow_up_entry.bind("<Return>", self._submit_follow_up)
        self._follow_up_entry.bind("<Control-BackSpace>", self._delete_previous_follow_up_word)
        self._ask_btn = _action_button(self._follow_up_frame, "Send", self._submit_follow_up)
        self._ask_btn.grid(row=0, column=1, padx=(6, 0), sticky="ns")

        self._actions_frame = tk.Frame(card, bg=BG_CARD)
        self._actions_frame.pack(side="bottom", fill="x", padx=10, pady=(0, 6))
        footer = self._actions_frame
        divider = tk.Frame(footer, bg=BORDER_COLOR, height=1)
        divider.pack(fill="x", pady=(0, 6))

        copy_row = tk.Frame(footer, bg=BG_CARD)
        copy_row.pack(fill="x", pady=(0, 5))
        self._copy_btn = _action_button(copy_row, "Copy Answer", self._handle_copy_click)
        self._copy_btn.pack(side="left")
        self._copy_selection_btn = _action_button(copy_row, "Copy Selected Text", self._copy_selection)
        self._copy_selection_btn.pack(side="left", padx=5)
        self._save_btn = _action_button(copy_row, "Save", self._save_current_answer)
        self._save_btn.pack(side="left")

        ai_row = tk.Frame(footer, bg=BG_CARD)
        ai_row.pack(fill="x")
        self._retry_btn = _action_button(ai_row, "Retry with AI", self._handle_retry_click)
        self._retry_btn.pack(side="left")
        self._follow_up_btn = _action_button(ai_row, "Follow Up", self._toggle_follow_up)
        self._follow_up_btn.pack(side="left", padx=5)

        self._status_label = tk.Label(
            ai_row,
            text="",
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=("Segoe UI", 8),
            anchor="e",
            width=20,
        )
        self._status_label.pack(side="right", fill="x", expand=True)

        self._setup_row = tk.Frame(footer, bg=BG_CARD)
        self._setup_btn = _action_button(self._setup_row, "Set up AI", self.manager._on_setup_ai)
        self._setup_btn.pack(side="left")
        self._setup_hint = tk.Label(
            self._setup_row, text="", bg=BG_CARD, fg=TEXT_PRIMARY, font=("Segoe UI", 8),
            justify="left", anchor="w", wraplength=240,
        )
        self._setup_hint.pack(side="left", fill="x", expand=True, padx=(7, 0))
        body_frame.pack(fill="both", expand=True, padx=12, pady=(10, 8))

        win.bind("<KeyPress>", self._on_popup_key)
        win.bind("<FocusOut>", self._on_focus_out)

        self._popup = win
        _apply_win11_rounded_corners(win)

    def _position_near_cursor(self, x: int, y: int) -> None:
        """Position card near `(x, y)` while keeping it completely inside the monitor."""
        if not self._popup:
            return
        self._popup.update_idletasks()

        width = max(CARD_WIDTH, self._popup.winfo_reqwidth())
        height = self._popup.winfo_reqheight()
        left, top, right, bottom = _get_work_area_for_point(x, y)

        pos_x = x + 14
        pos_y = y + 18

        if pos_x + width > right - 8:
            pos_x = max(left + 8, x - width - 10)
        if pos_y + height > bottom - 8:
            pos_y = max(top + 8, y - height - 14)

        for pin in self.manager._pins:
            win = pin._popup
            px, py = win.winfo_x(), win.winfo_y()
            if (pos_x < px + win.winfo_width() and pos_x + width > px
                    and pos_y < py + win.winfo_height() and pos_y + height > py):
                if px + win.winfo_width() + width + 16 <= right:
                    pos_x = px + win.winfo_width() + 8
                elif px - width - 8 >= left:
                    pos_x = px - width - 8
                else:
                    pos_y = min(bottom - height, py + 36)
        self._popup.geometry(f"{width}x{height}+{pos_x}+{pos_y}")

    def _resize_to_fit_text(self, *, layout_changed: bool = False) -> None:
        """Grow or shrink the popup card smoothly as streamed lines appear."""
        win = self._popup
        if not win or not self._text_box or not self._text_box.winfo_ismapped() or self._resize_origin is not None:
            return
        if self._composing_ask:
            return
        if self._manually_resized and not layout_changed:
            return

        if layout_changed:
            win.update_idletasks()
        new_h = win.winfo_reqheight()
        if self._manually_resized:
            if new_h <= win.winfo_height():
                return
        else:
            display_lines = self._text_box.count("1.0", "end-1c", "displaylines")
            line_count = int(display_lines[0]) + 1 if display_lines else MIN_TEXT_LINES
            clamped_lines = max(MIN_TEXT_LINES, min(MAX_TEXT_LINES, line_count))
            new_h += (clamped_lines - MIN_TEXT_LINES) * self._text_line_height

        # Re-clamp height on screen without jumping horizontally
        x, y = win.winfo_x(), win.winfo_y()
        _, top, _, bottom = _get_work_area_for_point(x, y)
        if y + new_h > bottom - 8:
            y = max(top + 8, bottom - new_h - 8)
        if new_h != win.winfo_height() or y != win.winfo_y():
            win.geometry(f"{win.winfo_width()}x{new_h}+{x}+{y}")
            # Settle the new height before see("end") can scroll a line that fits.
            win.update_idletasks()

    def _replace_body_text(self, text: str, tag: str = "") -> None:
        if not self._text_box:
            return
        self._text_box.config(state="normal")
        self._text_box.delete("1.0", "end")
        if text:
            self._text_box.insert("end", text, tag)
        self._text_box.config(state="disabled")
        self._resize_to_fit_text()

    def _begin_answer(self) -> None:
        if not self._initial_question:
            self._replace_body_text("")
            return
        self._replace_body_text(self._initial_question + "\n", "question")
        self._text_box.mark_set("reply_start", "end-1c")
        self._text_box.mark_gravity("reply_start", "left")

    def _cancel_render(self) -> None:
        if self._render_job is not None:
            self.root.after_cancel(self._render_job)
            self._render_job = None

    def _append_token(self, token: str) -> None:
        if self._pending_question:
            self._pending_answer += token
        else:
            self._current_answer += token
        if self._render_job is None:
            self._render_job = self.root.after(50, self._render_reply)

    def _render_reply(self) -> None:
        """Reparse just this reply so markers can arrive in separate stream chunks."""
        self._cancel_render()
        box = self._text_box
        start = "reply_start" if self._pending_question or self._initial_question else "1.0"
        raw = self._pending_answer if self._pending_question else self._current_answer
        # Keep unchanged text in Tk. Deleting the whole reply resets the viewport
        # to the first line, which can be painted before we scroll back down.
        runs = list(spans(raw))
        previous = box.get(start, "end-1c")
        current = "".join(value for value, _ in runs)
        # A cached answer replaces the muted loading message, including its style.
        keep = 0 if box.tag_ranges("muted") else len(commonprefix((previous, current)))
        if keep == len(previous) == len(current):
            return
        selected = box.tag_ranges("sel")
        follow = box.yview()[1] >= 1 and not selected
        box.config(state="normal")
        if keep < len(previous):
            # A closing Markdown marker can change already displayed text.
            box.delete(f"{start}+{keep}c", "end-1c")
        for value, tag in runs:
            if keep < len(value):
                box.insert("end", value[keep:], tag)
            keep = max(0, keep - len(value))
        if selected and box.tag_ranges("sel") != selected:
            box.tag_add("sel", *selected)
        box.config(state="disabled")
        self._resize_to_fit_text()
        if follow:
            box.see("end")

    def _finalize_answer(self, source: str | None = None) -> None:
        self._render_reply()
        if self._pending_question:
            self._follow_ups.append((self._pending_question, self._pending_answer.strip()))
            if source is not None and source not in self._follow_up_sources:
                self._follow_up_sources.append(source)
            self._pending_question = self._pending_answer = ""
            self._text_box.mark_unset("follow_up_start")
            self._set_streaming(False)
            self._follow_up_entry.delete(0, "end")
            if len(self._follow_ups) == MAX_FOLLOW_UPS:
                self._hide_follow_up()
                self._set_status(f"{MAX_FOLLOW_UPS} follow-ups used")
            else:
                self._set_status("AI follow-up")
            return
        cleaned = self._current_answer.strip()
        if not self._initial_question and cleaned.lower().startswith("unknown term"):
            self._replace_body_text(
                "Unknown term. The local AI is unsure about this selection.",
                tag="warn",
            )
            self._current_answer = ""
            self._set_status("Unknown term")
        else:
            self._answer_source = source
            self._set_status("Local AI")
        self._set_streaming(False)

    def _show_lookup_result(self, answer: str, status: str, source: str | None = None) -> None:
        self._current_answer = answer
        self._answer_source = source
        self._dictionary = status == "Dictionary"
        if self._dictionary:
            self._replace_body_text(answer)
        else:
            self._render_reply()
        self._set_status(status)
        self._set_streaming(False)

    def _show_error(self, message: str) -> None:
        self._cancel_render()
        if self._pending_question:
            self._pending_question = self._pending_answer = ""
            self._text_box.config(state="normal")
            self._text_box.delete("follow_up_start", "end-1c")
            self._text_box.insert("end", f"\n\n{message}", "warn")
            self._text_box.config(state="disabled")
            self._resize_to_fit_text()
            self._text_box.see("end")
            self._set_status("Try again")
        else:
            self._current_answer = ""
            self._answer_source = None
            self._replace_body_text(message, tag="warn")
            self._set_status("Error")
        self._set_streaming(False)

    def _set_status(self, status: str) -> None:
        if self._status_label:
            self._status_label.config(text=status)

    def _set_streaming(self, streaming: bool) -> None:
        self._is_streaming = streaming
        has_term = bool(self._current_term)
        ready = has_term and not streaming
        answered = ready and bool(self._current_answer.strip())
        action = self.manager._ai_action() if ready else None
        setup_was_visible = bool(self._setup_row.winfo_manager())
        self._setup_hint.config(text="")
        if action:
            self._setup_btn.config(text=action)
            self._setup_row.pack(fill="x", pady=(5, 0))
        else:
            self._setup_row.pack_forget()
        can_ask = not action and answered and self.manager._on_follow_up is not None and len(self._follow_ups) < MAX_FOLLOW_UPS
        if self._follow_up_entry is not None:
            # Allow drafting during the first Ask reply. Send still waits for completion.
            drafting = self._initial_question and not self._pending_question
            self._follow_up_entry.config(state="readonly" if streaming and not drafting else "normal")
        for button, enabled in (
            (self._retry_btn, ready and self.manager._on_retry_request),
            (self._copy_btn, answered),
            (self._copy_selection_btn, bool(self._original_text)),
            (self._save_btn, answered and self.manager._saved_terms is not None),
            (self._follow_up_btn, can_ask or bool(action)),
            (self._ask_btn, can_ask or (self._composing_ask and ready)),
        ):
            if button is not None:
                button.config(state="normal" if enabled else "disabled")

        if setup_was_visible or action:
            self._resize_to_fit_text(layout_changed=True)

    def _prompt_ai_setup(self, feature: str) -> bool:
        action = self.manager._ai_action()
        if not action:
            return False
        self._setup_btn.config(text=action)
        self._setup_hint.config(text=f"{action} to {feature}.")
        self._setup_row.pack(fill="x", pady=(5, 0))
        self._resize_to_fit_text(layout_changed=True)
        return True

    def _toggle_pin(self) -> None:
        if not self._current_term:
            return
        if self._is_pinned:
            if self.manager._active:
                self.manager._active.close_popup()
            self.manager._pins.remove(self)
            self.manager._active = self
        else:
            if len(self.manager._pins) >= MAX_PINS:
                self._set_status("Unpin one first")
                return
            self.manager._active = None
            self.manager._pins.append(self)
        self._is_pinned = not self._is_pinned
        if self._pin_btn:
            self._pin_btn.config(
                bg=BG_PIN_ACTIVE if self._is_pinned else BG_BUTTON,
                text="Pinned" if self._is_pinned else "Pin",
            )

    def _handle_retry_click(self) -> None:
        if self._is_streaming or not self._current_term or not self.manager._on_retry_request:
            return
        if not self._prompt_ai_setup("use this feature"):
            if self._initial_question:
                self._start_ask(self._initial_question)
                return
            req = self.manager._on_retry_request(self._current_term, self._current_request_id, self.language)
            if req is not None:
                self._current_request_id = req
                self._current_answer = ""
                self._dictionary = False
                self._answer_source = None
                self._reset_follow_up()
                self._set_status("Retrying with AI...")
                self._replace_body_text("")
                self._set_streaming(True)

    def _answer_on_card(self) -> str:
        answer = self._current_answer.strip()
        sections = [answer if self._dictionary else plain_text(answer)]
        sections.extend(f"Follow-up: {question}\n{plain_text(answer)}" for question, answer in self._follow_ups)
        return "\n\n".join(sections)

    def _handle_copy_click(self) -> None:
        if not self._is_streaming:
            self._copy(self._answer_on_card(), "Answer copied")

    def _copy_selection(self) -> None:
        self._copy(self._original_text, "Text copied")

    def _copy(self, text: str, copied_status: str) -> None:
        if not text:
            return
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
        except tk.TclError:
            self._set_status("Copy failed")
        else:
            self._set_status(copied_status)

    def _save_current_answer(self) -> None:
        if self._is_streaming or self.manager._saved_terms is None:
            return
        answer = self._answer_on_card()
        if not self._original_text or not answer:
            return
        source = self._answer_source
        if self._initial_question:
            answer = f"Question: {self._initial_question}\n\n{answer}"
        other_sources = [name for name in self._follow_up_sources if name != source]
        if other_sources:
            follow_ups_by = "Follow-ups by " + ", ".join(other_sources)
            source = f"{source} · {follow_ups_by}" if source else follow_ups_by
        try:
            added = self.manager._saved_terms.save(self._original_text, answer, source=source)
        except (OSError, sqlite3.Error) as error:
            print(f"[saved terms] Could not save the explanation: {error}")
            self._set_status("Save failed")
        else:
            self._set_status("Saved" if added else "Already saved")
            window = self.manager._saved_terms_window
            if window is not None and window.window.state() != "withdrawn":
                window.refresh()

    def _toggle_follow_up(self) -> None:
        if self._editing_follow_up:
            self._hide_follow_up()
            return
        if self._is_streaming or self._prompt_ai_setup("send follow-up requests"):
            return
        if not self._current_answer or len(self._follow_ups) >= MAX_FOLLOW_UPS:
            return
        self._editing_follow_up = True
        self._follow_up_btn.config(text="Close")
        self._follow_up_frame.pack(side="bottom", fill="x", padx=10, pady=(0, 8), after=self._actions_frame)
        self._follow_up_entry.focus_set()
        self._resize_to_fit_text(layout_changed=True)

    def _hide_follow_up(self) -> None:
        self._editing_follow_up = False
        if self._follow_up_frame is not None:
            self._follow_up_frame.pack_forget()
        if self._follow_up_btn is not None:
            self._follow_up_btn.config(text="Follow Up")
        if self._popup is not None:
            self._popup.focus_set()
            self._resize_to_fit_text(layout_changed=True)

    def _reset_follow_up(self) -> None:
        self._follow_ups.clear()
        self._follow_up_sources.clear()
        self._pending_question = self._pending_answer = ""
        if self._editing_follow_up:
            self._hide_follow_up()
        if self._follow_up_entry is not None:
            self._follow_up_entry.config(state="normal")
            self._follow_up_entry.delete(0, "end")
        if self._text_box is not None:
            self._text_box.mark_unset("follow_up_start")

    def _delete_previous_follow_up_word(self, event: tk.Event) -> str:
        entry = event.widget
        if entry.cget("state") == "normal":
            if entry.selection_present():
                entry.delete("sel.first", "sel.last")
            else:
                cursor = entry.index("insert")
                # Match the word boundaries Tk uses for keyboard navigation.
                start = entry.tk.call("tk::EntryPreviousWord", entry, cursor)
                entry.delete(start, cursor)
        return "break"

    def _start_ask(self, question: str) -> None:
        request_id = self.manager._on_follow_up(
            self._current_request_id, self._original_text, "", question, (), self.language, question,
        )
        if request_id is None:
            return
        self._current_request_id = request_id
        self._initial_question = question
        self._current_answer = ""
        self._answer_source = None
        if self._composing_ask:
            self._composing_ask = False
            term = self._current_term
            self._term_label.config(text=term if len(term) <= 34 else term[:31] + "...")
            self._text_box.config(height=MIN_TEXT_LINES)
            self._actions_frame.pack(side="bottom", fill="x", padx=10, pady=(0, 6), before=self._follow_up_frame)
            self._follow_up_btn.config(text="Close")
            self._follow_up_entry.delete(0, "end")
            self._follow_up_entry.focus_set()
            self._resize_to_fit_text(layout_changed=True)
        else:
            self._reset_follow_up()
        self._set_streaming(True)
        self._set_status("Working...")
        self._begin_answer()

    def _submit_follow_up(self, _event: tk.Event | None = None) -> str:
        if (
            not self._editing_follow_up or self._is_streaming or self._ask_btn.cget("state") == "disabled"
            or len(self._follow_ups) >= MAX_FOLLOW_UPS or self.manager._on_follow_up is None
        ):
            return "break"
        question = self._follow_up_entry.get().strip()
        if not question or len(question) > MAX_QUESTION_CHARS:
            if self._composing_ask:
                self._term_label.config(text="Ask · 400 characters max" if question else "Ask")
            self._set_status("Enter a request" if not question else "400 characters max")
            return "break"
        if self._composing_ask:
            self._start_ask(question)
            return "break"
        request_id = self.manager._on_follow_up(
            self._current_request_id, self._original_text if self._initial_question else self._current_term,
            self._current_answer, question, tuple(self._follow_ups), self.language, self._initial_question,
        )
        if request_id is None:
            return "break"

        self._current_request_id = request_id
        self._pending_question = question
        self._set_streaming(True)
        self._set_status("Working...")
        self._begin_follow_up_reply()
        self._follow_up_entry.focus_set()
        return "break"

    def _begin_follow_up_reply(self) -> None:
        """Replace only the pending turn when retrying a cut-off follow-up."""
        self._pending_answer = ""
        self._text_box.config(state="normal")
        if "follow_up_start" in self._text_box.mark_names():
            self._text_box.delete("follow_up_start", "end-1c")
        self._text_box.mark_set("follow_up_start", "end-1c")
        self._text_box.mark_gravity("follow_up_start", "left")
        self._text_box.insert("end", f"\n\nFollow-up: {self._pending_question}\n", "question")
        self._text_box.mark_set("reply_start", "end-1c")
        self._text_box.mark_gravity("reply_start", "left")
        self._text_box.config(state="disabled")
        self._resize_to_fit_text()
        self._text_box.see("end")

    def _start_drag(self, event: tk.Event) -> None:
        if self._popup is not None:
            self._drag_offset = (
                event.x_root - self._popup.winfo_x(),
                event.y_root - self._popup.winfo_y(),
            )

    def _drag_popup(self, event: tk.Event) -> None:
        if self._popup is not None and self._drag_offset is not None:
            dx, dy = self._drag_offset
            self._popup.geometry(f"+{event.x_root - dx}+{event.y_root - dy}")

    def _end_drag(self, _event: tk.Event) -> None:
        self._drag_offset = None

    def _start_resize(self, event: tk.Event) -> None:
        win = self._popup
        if win is not None:
            self._resize_origin = (
                event.x_root, event.y_root, win.winfo_x(), win.winfo_y(), win.winfo_width(), win.winfo_height(),
            )

    def _resize_popup(self, event: tk.Event, horizontal: int, vertical: int) -> None:
        win = self._popup
        if win is None or self._resize_origin is None:
            return
        mouse_x, mouse_y, x, y, width, height = self._resize_origin
        new_w, new_h = width, height
        if horizontal:
            new_w = max(CARD_WIDTH, win.winfo_reqwidth(), width + horizontal * (event.x_root - mouse_x))
        if vertical:
            new_h = max(win.winfo_reqheight(), height + vertical * (event.y_root - mouse_y))
        if not self._manually_resized and (new_w, new_h) == (width, height):
            return

        self._manually_resized = True
        if horizontal < 0:
            x += width - new_w
        if vertical < 0:
            y += height - new_h
        win.geometry(f"{new_w}x{new_h}+{x}+{y}")

    def _end_resize(self, _event: tk.Event) -> None:
        self._resize_origin = None
        self._resize_to_fit_text()

    def _on_popup_key(self, event: tk.Event) -> str | None:
        if event.keysym.startswith(("Control_", "Alt_", "Shift_")):
            return None
        if self._editing_follow_up:
            if self._composing_ask and event.keysym == "Escape":
                self.close_popup()
                return "break"
            if event.keysym == "Escape":
                self._hide_follow_up()
                return "break"
            return None
        if self._is_pinned and event.keysym != "Escape":
            return None
        self.close_popup()
        return "break"

    def _on_focus_out(self, _event: tk.Event) -> None:
        if self.manager.setup_open or self._is_pinned or not self._popup:
            return
        # Ignore brief focus jitter right after the card opens
        now_ms = int(self.root.tk.call("clock", "milliseconds"))
        if now_ms - self._opened_at_ms < 250:
            return
        # Check if focus moved outside our popup widget tree
        if self._popup.focus_get() is None:
            self.close_popup()

    def close_popup(self) -> None:
        if self._popup is not None:
            if self._is_pinned:
                self.manager._pins.remove(self)
            elif self.manager._active is self:
                self.manager._active = None
            self.manager._on_close_request(self._current_request_id)
            self._cancel_render()
            self._destroy_popup()

    def _destroy_popup(self) -> None:
        popup = self._popup
        if popup is not None:
            self._popup = None
            self._popup_hwnd = None
            self._drag_offset = None
            self._resize_origin = None
            self._current_request_id = 0
            self._current_term = self._original_text = self._current_answer = ""
            self._answer_source = None
            self._follow_ups.clear()
            self._follow_up_sources.clear()
            self._pending_question = self._pending_answer = ""
            self._editing_follow_up = False
            self._is_pinned = False
            try:
                popup.destroy()
            except tk.TclError:
                pass
