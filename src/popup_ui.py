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
import queue
import tkinter as tk
from typing import Callable


# ---------------------------------------------------------------------------
# Color palette & dimensions for the dark floating card
# ---------------------------------------------------------------------------
BG_CARD = "#18181B"
BG_HEADER = "#202024"
BG_BUTTON = "#27272A"
BG_BUTTON_HOVER = "#3F3F46"
BG_PIN_ACTIVE = "#2563EB"
BORDER_COLOR = "#3F3F46"
TEXT_PRIMARY = "#F4F4F5"
TEXT_MUTED = "#A1A1AA"
TEXT_ACCENT = "#93C5FD"
TEXT_WARNING = "#FBBF24"

CARD_WIDTH = 360
MIN_TEXT_LINES = 3
MAX_TEXT_LINES = 11

# Extended Win32 styles for the floating quick-search button
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
SW_SHOWNOACTIVATE = 4
GA_ROOT = 2

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
_user32.GetAncestor.restype = wintypes.HWND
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


class MeaningPopupManager:
    """Controls the hidden Tk root and the compact always-on-top explanation card."""

    def __init__(
        self,
        on_eli10_request: Callable[[int, str, str | None], None],
        on_close_request: Callable[[], None],
        on_float_click: Callable[[str, int, int], None] | None = None,
        on_retry_request: Callable[[str, bool], None] | None = None,
        float_timeout_ms: int = 3500,
    ) -> None:
        _enable_dpi_awareness()

        self._on_eli10_request = on_eli10_request
        self._on_close_request = on_close_request
        self._on_float_click = on_float_click
        self._on_retry_request = on_retry_request
        self._float_timeout_ms = float_timeout_ms

        # Hidden root keeps tkinter alive in the background without a taskbar window
        self.root = tk.Tk()
        self.root.withdraw()

        self._ui_queue: queue.Queue[tuple] = queue.Queue()
        self._popup: tk.Toplevel | None = None
        self._popup_hwnd: int | None = None
        self._drag_offset: tuple[int, int] | None = None
        self._text_box: tk.Text | None = None
        self._term_label: tk.Label | None = None
        self._status_label: tk.Label | None = None
        self._eli10_btn: tk.Button | None = None
        self._copy_btn: tk.Button | None = None
        self._retry_btn: tk.Button | None = None
        self._pin_btn: tk.Button | None = None

        # Phase 2: Floating quick-search button state
        self._float_win: tk.Toplevel | None = None
        self._float_label: tk.Label | None = None
        self._float_after_id: str | None = None
        self._float_term: str = ""
        self._float_pos: tuple[int, int] = (0, 0)

        self._current_request_id = 0
        self._current_term = ""
        self._current_answer = ""
        self._current_is_eli10 = False
        self._is_pinned = False
        self._is_streaming = False
        self._opened_at_ms = 0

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
    def post_open_card(self, request_id: int, term: str, x: int, y: int, status: str) -> None:
        self._ui_queue.put(("open_card", request_id, term, x, y, status))

    def post_switch_request(self, request_id: int, status: str, prefix_note: str = "") -> None:
        """Switch an already-open card to a new request ID (used by Explain like I'm 10)."""
        self._ui_queue.put(("switch_request", request_id, status, prefix_note))

    def post_status(self, request_id: int, status: str) -> None:
        self._ui_queue.put(("status", request_id, status))

    def post_begin_stream(self, request_id: int, prefix_note: str = "") -> None:
        self._ui_queue.put(("begin_stream", request_id, prefix_note))

    def post_token(self, request_id: int, token: str) -> None:
        self._ui_queue.put(("token", request_id, token))

    def post_done(self, request_id: int) -> None:
        self._ui_queue.put(("done", request_id))

    def post_cached_result(
        self,
        request_id: int,
        answer: str,
        status: str = "Cached",
        prefix_note: str = "",
    ) -> None:
        """Render an instant SQLite cache hit without waking llama-server."""
        self._ui_queue.put(("cached_result", request_id, answer, status, prefix_note))

    def post_error(self, request_id: int, message: str) -> None:
        self._ui_queue.put(("error", request_id, message))

    def post_notice(self, request_id: int, title: str, message: str, x: int, y: int) -> None:
        self._ui_queue.put(("notice", request_id, title, message, x, y))

    def post_show_float_button(self, term: str, x: int, y: int) -> None:
        """Show the tiny quick-search pill near `(x, y)` without stealing focus."""
        self._ui_queue.put(("show_float", term, x, y))

    def post_hide_float_button(self) -> None:
        """Hide the floating quick-search button if it is visible."""
        self._ui_queue.put(("hide_float",))

    def post_dismiss_on_input(self, clicked_window: int | None = None) -> bool:
        """Dismiss the open card on a key press or a click outside it."""
        popup = self._popup
        if popup is None:
            return False
        # Use the window hit at button-down even if the card has since moved.
        if clicked_window is None or clicked_window != self._popup_hwnd:
            self._ui_queue.put(("dismiss_on_input", popup))
        return True

    # -----------------------------------------------------------------------
    # Main-thread queue dispatcher
    # -----------------------------------------------------------------------
    def _poll_queue(self) -> None:
        try:
            while True:
                event = self._ui_queue.get_nowait()
                kind = event[0]

                if kind == "quit_app":
                    self._hide_float_button()
                    self._destroy_popup()
                    self.root.quit()
                    return

                elif kind == "show_float":
                    _, term, x, y = event
                    self._show_float_button(term, x, y)

                elif kind == "hide_float":
                    self._hide_float_button()

                elif kind == "dismiss_on_input":
                    _, popup = event
                    if popup is self._popup:
                        self.close_popup()

                elif kind == "open_card":
                    _, req_id, term, x, y, status = event
                    self._hide_float_button()
                    self._open_card(req_id, term, x, y, status)

                elif kind == "switch_request" and self._popup is not None:
                    _, req_id, status, prefix_note = event
                    self._current_request_id = req_id
                    self._current_answer = ""
                    if self._status_label:
                        self._status_label.config(text=status)
                    self._replace_body_text(
                        prefix_note,
                        color=TEXT_ACCENT if prefix_note else TEXT_PRIMARY,
                    )
                    self._set_streaming(True)

                elif kind == "notice":
                    _, req_id, title, message, x, y = event
                    self._open_card(req_id, title, x, y, "Info")
                    self._replace_body_text(message, color=TEXT_MUTED)
                    self._set_streaming(False)

                elif kind == "status":
                    _, req_id, status = event
                    if req_id == self._current_request_id and self._status_label:
                        self._status_label.config(text=status)

                elif kind == "begin_stream":
                    _, req_id, prefix_note = event
                    if req_id == self._current_request_id:
                        self._current_answer = ""
                        self._replace_body_text(prefix_note, color=TEXT_ACCENT if prefix_note else TEXT_PRIMARY)
                        self._set_streaming(True)

                elif kind == "token":
                    _, req_id, token = event
                    if req_id == self._current_request_id:
                        self._append_token(token)

                elif kind == "done":
                    _, req_id = event
                    if req_id == self._current_request_id:
                        self._finalize_answer()

                elif kind == "cached_result":
                    _, req_id, answer, status, prefix_note = event
                    if req_id == self._current_request_id:
                        self._show_cached_body(answer, status, prefix_note)

                elif kind == "error":
                    _, req_id, message = event
                    if req_id == self._current_request_id:
                        self._replace_body_text(message, color=TEXT_WARNING)
                        self._set_streaming(False)
                        if self._status_label:
                            self._status_label.config(text="Error")

        except queue.Empty:
            pass

        self.root.after(20, self._poll_queue)

    # -----------------------------------------------------------------------
    # Popup construction & layout helpers (main thread only)
    # -----------------------------------------------------------------------
    def _open_card(self, request_id: int, term: str, x: int, y: int, status: str) -> None:
        self._current_request_id = request_id
        self._current_term = term
        self._current_answer = ""
        self._current_is_eli10 = False
        self._is_pinned = False
        self._drag_offset = None

        if self._popup is None or not self._popup.winfo_exists():
            self._build_popup_window()

        display_term = term if len(term) <= 34 else (term[:31] + "...")
        if self._term_label:
            self._term_label.config(text=display_term)
        if self._status_label:
            self._status_label.config(text=status)
        if self._pin_btn:
            self._pin_btn.config(bg=BG_BUTTON, text="Pin")

        self._replace_body_text(status, color=TEXT_MUTED)
        self._set_streaming(True)
        self._position_near_cursor(x, y)

        self._opened_at_ms = int(self.root.tk.call("clock", "milliseconds"))
        self._popup.deiconify()
        hwnd = self._popup.winfo_id()
        self._popup_hwnd = _user32.GetAncestor(hwnd, GA_ROOT) or hwnd
        self._popup.lift()
        self._popup.focus_force()

    def _build_popup_window(self) -> None:
        win = tk.Toplevel(self.root)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg=BORDER_COLOR)

        # Inner container gives a crisp 1px border around the dark card
        card = tk.Frame(win, bg=BG_CARD)
        card.pack(fill="both", expand=True, padx=1, pady=1)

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
        self._term_label.pack(side="left", fill="x", expand=True, padx=(12, 6))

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

        for widget in (header, self._term_label):
            widget.bind("<ButtonPress-1>", self._start_drag)
            widget.bind("<B1-Motion>", self._drag_popup)
            widget.bind("<ButtonRelease-1>", self._end_drag)

        # --- Body (auto-sizing explanation text) ---
        body_frame = tk.Frame(card, bg=BG_CARD)
        body_frame.pack(fill="both", expand=True, padx=12, pady=(10, 8))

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
        self._text_box.tag_configure("accent", foreground=TEXT_ACCENT, font=("Segoe UI", 9, "bold"))
        self._text_box.tag_configure("muted", foreground=TEXT_MUTED)
        self._text_box.tag_configure("warn", foreground=TEXT_WARNING)
        self._text_box.config(state="disabled")
        self._text_box.pack(fill="both", expand=True)

        # --- Footer (ELI10 + Copy + Status) ---
        divider = tk.Frame(card, bg=BORDER_COLOR, height=1)
        divider.pack(fill="x", padx=10)

        footer = tk.Frame(card, bg=BG_CARD, height=38)
        footer.pack(fill="x", padx=10, pady=6)

        self._eli10_btn = tk.Button(
            footer,
            text="Explain like I'm 10",
            command=self._handle_eli10_click,
            bg=BG_BUTTON,
            fg=TEXT_PRIMARY,
            activebackground=BG_BUTTON_HOVER,
            activeforeground=TEXT_PRIMARY,
            disabledforeground=TEXT_MUTED,
            bd=0,
            font=("Segoe UI", 8, "bold"),
            padx=10,
            pady=4,
            cursor="hand2",
        )
        self._eli10_btn.pack(side="left")

        self._copy_btn = tk.Button(
            footer,
            text="Copy",
            command=self._handle_copy_click,
            bg=BG_BUTTON,
            fg=TEXT_PRIMARY,
            activebackground=BG_BUTTON_HOVER,
            activeforeground=TEXT_PRIMARY,
            bd=0,
            font=("Segoe UI", 8),
            padx=9,
            pady=4,
            cursor="hand2",
        )
        self._copy_btn.pack(side="left", padx=(6, 0))

        self._retry_btn = tk.Button(
            footer,
            text="Retry",
            command=self._handle_retry_click,
            bg=BG_BUTTON,
            fg=TEXT_PRIMARY,
            activebackground=BG_BUTTON_HOVER,
            activeforeground=TEXT_PRIMARY,
            disabledforeground=TEXT_MUTED,
            bd=0,
            font=("Segoe UI", 8),
            padx=8,
            pady=4,
            cursor="hand2",
        )
        self._retry_btn.pack(side="left", padx=(6, 0))

        self._status_label = tk.Label(
            footer,
            text="Any key closes",
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=("Segoe UI", 8),
            anchor="e",
        )
        self._status_label.pack(side="right", fill="x", expand=True)

        win.bind("<KeyPress>", self._on_popup_key)
        win.bind("<FocusOut>", self._on_focus_out)

        self._popup = win
        _apply_win11_rounded_corners(win)

    def _position_near_cursor(self, x: int, y: int) -> None:
        """Position card near `(x, y)` while keeping it completely inside the monitor."""
        if not self._popup:
            return
        self._popup.update_idletasks()

        est_height = max(160, self._popup.winfo_reqheight())
        left, top, right, bottom = _get_work_area_for_point(x, y)

        pos_x = x + 14
        pos_y = y + 18

        if pos_x + CARD_WIDTH > right - 8:
            pos_x = max(left + 8, x - CARD_WIDTH - 10)
        if pos_y + est_height > bottom - 8:
            pos_y = max(top + 8, y - est_height - 14)

        self._popup.geometry(f"{CARD_WIDTH}x{est_height}+{pos_x}+{pos_y}")

    def _resize_to_fit_text(self) -> None:
        """Grow or shrink the popup card smoothly as streamed lines appear."""
        if not self._popup or not self._text_box:
            return
        try:
            display_lines = self._text_box.count("1.0", "end-1c", "displaylines")
            line_count = int(display_lines[0]) if display_lines else MIN_TEXT_LINES
        except Exception:
            line_count = MIN_TEXT_LINES

        clamped_lines = max(MIN_TEXT_LINES, min(MAX_TEXT_LINES, line_count + 1))
        self._text_box.config(height=clamped_lines)
        self._popup.update_idletasks()

        # Re-clamp height on screen without jumping horizontally
        x = self._popup.winfo_x()
        y = self._popup.winfo_y()
        new_h = self._popup.winfo_reqheight()
        _, top, _, bottom = _get_work_area_for_point(x, y)
        if y + new_h > bottom - 8:
            y = max(top + 8, bottom - new_h - 8)
        self._popup.geometry(f"{CARD_WIDTH}x{new_h}+{x}+{y}")

    def _replace_body_text(self, text: str, color: str = TEXT_PRIMARY) -> None:
        if not self._text_box:
            return
        self._text_box.config(state="normal")
        self._text_box.delete("1.0", "end")
        if text:
            tag = "accent" if color == TEXT_ACCENT else ("muted" if color == TEXT_MUTED else ("warn" if color == TEXT_WARNING else None))
            if tag:
                self._text_box.insert("end", text, tag)
            else:
                self._text_box.insert("end", text)
        self._text_box.config(state="disabled")
        self._resize_to_fit_text()

    def _append_token(self, token: str) -> None:
        if not self._text_box:
            return
        self._current_answer += token
        self._text_box.config(state="normal")
        self._text_box.insert("end", token)
        self._text_box.see("end")
        self._text_box.config(state="disabled")
        self._resize_to_fit_text()

    def _finalize_answer(self) -> None:
        cleaned = self._current_answer.strip()
        if cleaned.lower().startswith("unknown term"):
            self._replace_body_text(
                "Unknown term — the local AI is not sure about this one.\n"
                "(Optional Wikipedia fallback will be added in Phase 4.)",
                color=TEXT_WARNING,
            )
            if self._status_label:
                self._status_label.config(text="Unknown term")
        else:
            if self._status_label:
                self._status_label.config(text="Any key closes")
        self._set_streaming(False)

    def _show_cached_body(self, answer: str, status: str, prefix_note: str) -> None:
        self._current_answer = answer
        if self._text_box:
            self._text_box.config(state="normal")
            self._text_box.delete("1.0", "end")
            if prefix_note:
                self._text_box.insert("end", prefix_note, "accent")
            self._text_box.insert("end", answer)
            self._text_box.config(state="disabled")
            self._resize_to_fit_text()
        if self._status_label:
            self._status_label.config(text=status)
        self._set_streaming(False)

    def _set_streaming(self, streaming: bool) -> None:
        self._is_streaming = streaming
        has_term = bool(self._current_term)
        state = "disabled" if (streaming or not has_term) else "normal"
        if self._eli10_btn:
            self._eli10_btn.config(state=state)
        if self._retry_btn:
            self._retry_btn.config(state=state)

    def _toggle_pin(self) -> None:
        self._is_pinned = not self._is_pinned
        if self._pin_btn:
            self._pin_btn.config(
                bg=BG_PIN_ACTIVE if self._is_pinned else BG_BUTTON,
                text="Pinned" if self._is_pinned else "Pin",
            )

    def _handle_eli10_click(self) -> None:
        if self._is_streaming or not self._current_term:
            return
        self._current_is_eli10 = True
        self._on_eli10_request(self._current_request_id, self._current_term, self._current_answer)

    def _handle_retry_click(self) -> None:
        if self._is_streaming or not self._current_term or not self._on_retry_request:
            return
        self._on_retry_request(self._current_term, self._current_is_eli10)

    def _handle_copy_click(self) -> None:
        text_to_copy = self._current_answer.strip()
        if not text_to_copy and self._text_box:
            text_to_copy = self._text_box.get("1.0", "end-1c").strip()
        if not text_to_copy:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text_to_copy)
        button = self._copy_btn
        if button is not None:
            button.config(text="Copied!")
            self.root.after(1400, lambda: button.config(text="Copy") if button.winfo_exists() else None)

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

    def _on_popup_key(self, _event: tk.Event) -> str:
        self.close_popup()
        return "break"

    def _on_focus_out(self, _event: tk.Event) -> None:
        if self._is_pinned or not self._popup:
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
            self._on_close_request()
            self._destroy_popup()

    def _destroy_popup(self) -> None:
        popup = self._popup
        if popup is not None:
            self._popup = None
            self._popup_hwnd = None
            self._drag_offset = None
            self._current_request_id = 0
            try:
                popup.destroy()
            except tk.TclError:
                pass

    # -----------------------------------------------------------------------
    # Phase 2: Floating Quick-Search Pill (main thread only)
    # -----------------------------------------------------------------------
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

        lbl = tk.Label(
            inner,
            text="Explain",
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            font=("Segoe UI", 9, "bold"),
            padx=11,
            pady=5,
            cursor="hand2",
        )
        lbl.pack()

        def _on_enter(_e: tk.Event) -> None:
            lbl.config(bg=BG_PIN_ACTIVE, fg="#FFFFFF")

        def _on_leave(_e: tk.Event) -> None:
            lbl.config(bg=BG_CARD, fg=TEXT_PRIMARY)

        def _on_click(_e: tk.Event) -> None:
            term = self._float_term
            x, y = self._float_pos
            self._hide_float_button()
            if self._on_float_click and term:
                self._on_float_click(term, x, y)

        lbl.bind("<Enter>", _on_enter)
        lbl.bind("<Leave>", _on_leave)
        lbl.bind("<Button-1>", _on_click)

        self._float_win = win
        self._float_label = lbl
        _make_non_activating_toolwindow(win)
        _apply_win11_rounded_corners(win)

    def _show_float_button(self, term: str, x: int, y: int) -> None:
        self._ensure_float_window()
        if not self._float_win or not self._float_label:
            return

        if self._float_after_id is not None:
            try:
                self.root.after_cancel(self._float_after_id)
            except Exception:
                pass
            self._float_after_id = None

        self._float_term = term
        self._float_pos = (x, y)
        self._float_label.config(bg=BG_CARD, fg=TEXT_PRIMARY)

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
        if self._float_after_id is not None:
            try:
                self.root.after_cancel(self._float_after_id)
            except Exception:
                pass
            self._float_after_id = None

        if self._float_win is not None and self._float_win.winfo_exists():
            self._float_win.withdraw()
