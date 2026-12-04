"""
hotkey.py — Lightweight global hotkey listener using Win32 `RegisterHotKey`.

Uses Python's built-in `ctypes` + a small message-loop thread so Windows itself
notifies us whenever the user presses the hotkey (zero polling, zero extra libs).
"""

import ctypes
from ctypes import wintypes
import threading
from typing import Callable


user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

# Win32 RegisterHotKey modifier bitflags
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

SPECIAL_KEYS = {
    "SPACE": 0x20,
    "TAB": 0x09,
    "ENTER": 0x0D,
    "RETURN": 0x0D,
    "ESC": 0x1B,
    "ESCAPE": 0x1B,
    "INSERT": 0x2D,
    "DELETE": 0x2E,
    **{f"F{n}": 0x6F + n for n in range(1, 13)},
}


def parse_hotkey(hotkey_str: str) -> tuple[int, int]:
    """
    Convert a readable shortcut like `'Ctrl+Shift+Space'` or `'Alt+Q'`
    into `(win32_modifiers, virtual_key_code)`.
    """
    parts = [p.strip().upper() for p in hotkey_str.split("+") if p.strip()]
    if not parts:
        raise ValueError(f"Invalid hotkey string: {hotkey_str!r}")

    modifiers = MOD_NOREPEAT
    vk: int | None = None

    for part in parts:
        if part in ("CTRL", "CONTROL"):
            modifiers |= MOD_CONTROL
        elif part == "SHIFT":
            modifiers |= MOD_SHIFT
        elif part == "ALT":
            modifiers |= MOD_ALT
        elif part in ("WIN", "SUPER"):
            modifiers |= MOD_WIN
        elif part in SPECIAL_KEYS:
            vk = SPECIAL_KEYS[part]
        elif len(part) == 1 and ("A" <= part <= "Z" or "0" <= part <= "9"):
            vk = ord(part)
        else:
            raise ValueError(f"Unsupported key token {part!r} in hotkey {hotkey_str!r}")

    if vk is None:
        raise ValueError(f"Hotkey {hotkey_str!r} is missing a main key (e.g. Space, Q).")

    return modifiers, vk


class GlobalHotkeyListener:
    """Listens for one global Windows hotkey on a background thread."""

    HOTKEY_ID = 1

    def __init__(self, hotkey_str: str, callback: Callable[[], None]) -> None:
        self.hotkey_str = hotkey_str
        self.modifiers, self.vk = parse_hotkey(hotkey_str)
        self.callback = callback

        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._ready = threading.Event()
        self._register_error: str | None = None

    def start(self) -> None:
        """Start the Win32 message-loop thread and register the hotkey."""
        if self._thread and self._thread.is_alive():
            return
        self._ready.clear()
        self._register_error = None
        self._thread = threading.Thread(
            target=self._run_loop,
            name="GlobalHotkeyThread",
            daemon=True,
        )
        self._thread.start()
        self._ready.wait(timeout=3.0)
        if self._register_error:
            raise RuntimeError(self._register_error)

    def stop(self) -> None:
        """Tell the hotkey message loop to exit and unregister the shortcut."""
        if self._thread_id is not None:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def _run_loop(self) -> None:
        """Register the hotkey on this thread and process WM_HOTKEY messages."""
        self._thread_id = kernel32.GetCurrentThreadId()

        if not user32.RegisterHotKey(None, self.HOTKEY_ID, self.modifiers, self.vk):
            err = ctypes.get_last_error()
            self._register_error = (
                f"Could not register hotkey '{self.hotkey_str}' (Win32 error {err}). "
                "Another app may already be using this shortcut."
            )
            self._ready.set()
            return

        self._ready.set()
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.wParam == self.HOTKEY_ID:
                    # Run callback on its own tiny thread so the Win32 message loop stays instant
                    threading.Thread(target=self.callback, daemon=True).start()
        finally:
            user32.UnregisterHotKey(None, self.HOTKEY_ID)
            self._thread_id = None
