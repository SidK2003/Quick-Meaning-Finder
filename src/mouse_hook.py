"""
mouse_hook.py — System-wide mouse text-selection detector using WH_MOUSE_LL.

How it works safely on Windows:
1. Installs a lightweight low-level mouse hook (`WH_MOUSE_LL`) on its own
   background thread with a Win32 message loop.
2. The hook callback (`_mouse_proc`) does ZERO slow work (never calls UIA,
   never copies clipboard, never sleeps) so your cursor never stutters.
3. It watches for three natural selection gestures:
   - Dragging the mouse >= 12 pixels while holding Left Button
   - Double-clicking a word (using Windows' own GetDoubleClickTime & distance)
   - Shift+Clicking to extend a selection
4. It notes whether the cursor was an I-beam (`IDC_IBEAM`) on mouse-down or
   mouse-up, ignores clicks inside our own popup/button window, and pushes
   lightweight events onto a worker queue for capture & display.
"""

import ctypes
from ctypes import wintypes
import math
import os
import queue
import threading
import time
from typing import Callable

from .capture import is_cursor_ibeam


user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WH_MOUSE_LL = 14
WM_QUIT = 0x0012
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_RBUTTONDOWN = 0x0204
WM_MBUTTONDOWN = 0x0207
WM_MOUSEWHEEL = 0x020A
WM_XBUTTONDOWN = 0x020B
MOUSE_BUTTON_DOWN = (WM_LBUTTONDOWN, WM_RBUTTONDOWN, WM_MBUTTONDOWN, WM_XBUTTONDOWN)
TRACKED_MOUSE_MESSAGES = (*MOUSE_BUTTON_DOWN, WM_LBUTTONUP, WM_MOUSEWHEEL)

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
GA_ROOT = 2

# Minimum drag distance in pixels to count as a text-selection drag
MIN_DRAG_DISTANCE_PX = 12


# 64-bit safe return type for Win32 HookProc / CallNextHookEx
LRESULT = ctypes.c_ssize_t


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", wintypes.POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = wintypes.HHOOK
user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
user32.UnhookWindowsHookEx.restype = wintypes.BOOL
user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = wintypes.SHORT
user32.GetDoubleClickTime.argtypes = []
user32.GetDoubleClickTime.restype = wintypes.UINT


def _is_key_down(vk: int) -> bool:
    """Return True if a modifier key is currently held down."""
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


def _own_window_at_point(pt: wintypes.POINT, own_pid: int) -> int | None:
    """Return the top-level window under the point if it belongs to this app."""
    hwnd = user32.WindowFromPoint(pt)
    if not hwnd:
        return None
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value != own_pid:
        return None
    return user32.GetAncestor(hwnd, GA_ROOT) or hwnd


class MouseSelectionMonitor:
    """Watches global mouse gestures and emits selection candidates safely off-hook."""

    def __init__(
        self,
        on_selection_candidate: Callable[[int, int, bool, bool], None],
        on_dismiss: Callable[[], None],
        on_button_down: Callable[[int | None], bool],
        is_selection_enabled: Callable[[], bool],
        require_ibeam: bool = True,
    ) -> None:
        """
        Args:
            on_selection_candidate: Callback `(x, y, ibeam_seen, is_double_click)`.
            on_dismiss: Callback invoked when user clicks outside or scrolls.
            on_button_down: Dispatch a popup click with the handle of an app window, if hit.
                Returns whether a card was open. Called directly on the hook thread.
            is_selection_enabled: Whether mouse gestures should trigger text capture.
            require_ibeam: Only emit candidates when cursor was `IDC_IBEAM`.
        """
        self._on_selection_candidate = on_selection_candidate
        self._on_dismiss = on_dismiss
        self._on_button_down = on_button_down
        self._is_selection_enabled = is_selection_enabled
        self.require_ibeam = require_ibeam
        self._own_pid = os.getpid()

        self._event_queue: queue.Queue[tuple] = queue.Queue()
        self._stop_event = threading.Event()
        self._hook_thread: threading.Thread | None = None
        self._worker_thread: threading.Thread | None = None
        self._hook_thread_id: int | None = None
        self._hook_handle: wintypes.HHOOK | None = None

        # Keep a strong reference to the ctypes callback so Python never GC's it!
        self._proc_ref = HOOKPROC(self._mouse_proc)
        self._hook_ready = threading.Event()
        self._hook_error: str | None = None

        # Mouse gesture tracking state (accessed only on the hook thread)
        self._down_pos: tuple[int, int] | None = None
        self._down_ibeam = False
        self._last_click_time = 0.0
        self._last_click_pos: tuple[int, int] | None = None

    def start(self) -> None:
        """Start both the worker thread and the Win32 mouse hook thread."""
        if self._hook_thread and self._hook_thread.is_alive():
            return

        self._stop_event.clear()
        self._hook_ready.clear()
        self._hook_error = None

        self._worker_thread = threading.Thread(
            target=self._worker_loop,
            name="MouseEventWorker",
            daemon=True,
        )
        self._worker_thread.start()

        self._hook_thread = threading.Thread(
            target=self._hook_loop,
            name="MouseHookThread",
            daemon=True,
        )
        self._hook_thread.start()
        self._hook_ready.wait(timeout=3.0)
        if self._hook_error:
            raise RuntimeError(self._hook_error)

    def stop(self) -> None:
        """Unhook the mouse listener and shut down helper threads cleanly."""
        self._stop_event.set()
        if self._hook_thread_id is not None:
            user32.PostThreadMessageW(self._hook_thread_id, WM_QUIT, 0, 0)
        if self._hook_thread is not None:
            self._hook_thread.join(timeout=2.0)
            self._hook_thread = None
        self._event_queue.put(("stop",))
        if self._worker_thread is not None:
            self._worker_thread.join(timeout=2.0)
            self._worker_thread = None

    def _hook_loop(self) -> None:
        """Install WH_MOUSE_LL on this thread and pump Win32 messages."""
        self._hook_thread_id = kernel32.GetCurrentThreadId()
        self._hook_handle = user32.SetWindowsHookExW(WH_MOUSE_LL, self._proc_ref, None, 0)

        if not self._hook_handle:
            err = ctypes.get_last_error()
            self._hook_error = f"Failed to install WH_MOUSE_LL mouse hook (Win32 error {err})."
            self._hook_ready.set()
            return

        self._hook_ready.set()
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            if self._hook_handle:
                user32.UnhookWindowsHookEx(self._hook_handle)
                self._hook_handle = None
            self._hook_thread_id = None

    def _mouse_proc(self, n_code: int, w_param: int, l_param: int) -> int:
        """
        Low-level mouse hook callback.
        IMPORTANT: Must return immediately (< 1 ms) to avoid cursor lag!
        """
        if n_code >= 0 and w_param in TRACKED_MOUSE_MESSAGES:
            info = ctypes.cast(l_param, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
            x, y = info.pt.x, info.pt.y

            if w_param in MOUSE_BUTTON_DOWN:
                own_window = _own_window_at_point(info.pt, self._own_pid)
                card_open = self._on_button_down(own_window)
                if own_window is None:
                    self._event_queue.put(("dismiss",))
                if w_param == WM_LBUTTONDOWN:
                    self._down_pos = None
                    self._down_ibeam = False
                    if card_open or own_window is not None:
                        # Closing or using a card should not start another selection.
                        self._last_click_pos = None
                    elif self._is_selection_enabled():
                        self._down_pos = (x, y)
                        self._down_ibeam = is_cursor_ibeam()

            elif w_param == WM_LBUTTONUP:
                if self._down_pos is not None and self._is_selection_enabled():
                    dx = x - self._down_pos[0]
                    dy = y - self._down_pos[1]
                    drag_dist = math.hypot(dx, dy)

                    up_ibeam = is_cursor_ibeam()
                    ibeam_seen = self._down_ibeam or up_ibeam

                    now = time.monotonic()
                    dbl_window_s = max(0.3, user32.GetDoubleClickTime() / 1000.0)
                    is_double_click = False
                    if self._last_click_pos is not None and drag_dist < MIN_DRAG_DISTANCE_PX:
                        click_dist = math.hypot(
                            x - self._last_click_pos[0],
                            y - self._last_click_pos[1],
                        )
                        if (now - self._last_click_time) <= dbl_window_s and click_dist <= 8:
                            is_double_click = True

                    # Ctrl+Click opens links and Alt+Click triggers special app actions
                    ctrl_or_alt_held = _is_key_down(VK_CONTROL) or _is_key_down(VK_MENU)
                    shift_click = _is_key_down(VK_SHIFT) and not ctrl_or_alt_held

                    is_drag_select = drag_dist >= MIN_DRAG_DISTANCE_PX and not ctrl_or_alt_held
                    is_dbl_select = is_double_click and not ctrl_or_alt_held

                    if is_drag_select or is_dbl_select or shift_click:
                        if (not self.require_ibeam) or ibeam_seen:
                            self._event_queue.put(
                                ("candidate", x, y, ibeam_seen, is_dbl_select)
                            )

                    if drag_dist < MIN_DRAG_DISTANCE_PX:
                        self._last_click_time = now
                        self._last_click_pos = (x, y)
                    else:
                        self._last_click_pos = None

                self._down_pos = None

            elif w_param == WM_MOUSEWHEEL:
                if _own_window_at_point(info.pt, self._own_pid) is None:
                    self._event_queue.put(("dismiss",))

        return user32.CallNextHookEx(self._hook_handle, n_code, w_param, l_param)

    def _worker_loop(self) -> None:
        """Process selection events off the hook thread so Win32 hooks stay instant."""
        while not self._stop_event.is_set():
            try:
                event = self._event_queue.get(timeout=0.5)
            except queue.Empty:
                continue

            kind = event[0]
            if kind == "stop":
                return
            elif kind == "dismiss":
                try:
                    self._on_dismiss()
                except Exception:
                    pass
            elif kind == "candidate":
                _, x, y, ibeam_seen, is_double_click = event
                # Coalesce rapid follow-up clicks (e.g., triple-click) briefly
                time.sleep(0.055 if is_double_click else 0.035)
                with self._event_queue.mutex:
                    has_newer = bool(self._event_queue.queue) and (
                        self._event_queue.queue[0][0] in ("candidate", "dismiss")
                    )
                if has_newer:
                    continue
                try:
                    self._on_selection_candidate(x, y, ibeam_seen, is_double_click)
                except Exception:
                    pass
