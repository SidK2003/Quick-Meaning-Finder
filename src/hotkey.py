"""
hotkey.py — Global hotkey listener and popup keyboard dismissal on Windows.

Uses Python's built-in `ctypes` and a message-loop thread to receive the
registered shortcut and detect key presses while the explainer is open.
"""

import ctypes
from ctypes import wintypes
import threading
from typing import Callable

from .capture import foreground_window


user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WM_REFRESH_ASK = 0x8001
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105

# Win32 RegisterHotKey modifier bitflags
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

MODIFIER_KEYS = {
    MOD_SHIFT: (0xA0, 0xA1),  # Left and right Shift
    MOD_CONTROL: (0xA2, 0xA3),  # Left and right Ctrl
    MOD_ALT: (0xA4, 0xA5),  # Left and right Alt
    MOD_WIN: (0x5B, 0x5C),  # Left and right Windows key
}

LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = wintypes.HHOOK
user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
user32.UnhookWindowsHookEx.restype = wintypes.BOOL
user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = wintypes.SHORT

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
    """Listens for global Windows hotkeys on a background thread."""

    ASK_ID = 3
    HOTKEY_ID = 1
    ADDITIONAL_HOTKEY_ID = 2

    def __init__(
        self,
        hotkey_str: str,
        callback: Callable[[int], None],
        on_key_down: Callable[[], bool],
        additional_hotkey: tuple[str, Callable[[], None]] | None = None,
        ask_hotkey: tuple[str, Callable[[int], None]] | None = None,
    ) -> None:
        self._ask_hotkey = ask_hotkey
        self._ask_registered = False
        self.hotkey_str = hotkey_str
        self.modifiers, self.vk = parse_hotkey(hotkey_str)
        self.callback = callback
        self._additional_hotkey = additional_hotkey
        self.additional_registered = False
        self._on_key_down = on_key_down
        self._key_proc = HOOKPROC(self._keyboard_proc)
        self._registered = False
        self._dismissed_modifiers: set[int] = set()
        self._hotkey_modifier_keys = {
            key
            for modifier, keys in MODIFIER_KEYS.items()
            if self.modifiers & modifier
            for key in keys
        }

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

    def set_ask_hotkey(self, shortcut: tuple[str, Callable[[int], None]] | None) -> None:
        self._ask_hotkey = shortcut
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_REFRESH_ASK, 0, 0)

    def _register_ask(self) -> None:
        if self._ask_registered:
            user32.UnregisterHotKey(None, self.ASK_ID)
            self._ask_registered = False
        if self._ask_hotkey:
            key, _ = self._ask_hotkey
            try:
                self._ask_keys = parse_hotkey(key)
            except ValueError as error:
                print(f"[warning] {error}")
                return
            self._ask_registered = bool(user32.RegisterHotKey(None, self.ASK_ID, *self._ask_keys))
            if not self._ask_registered:
                print(f"[warning] Could not register Quick Ask shortcut '{key}'.")

    def stop(self) -> None:
        """Tell the hotkey message loop to exit and unregister the shortcut."""
        if self._thread_id is not None:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def _keyboard_proc(self, n_code: int, w_param: int, l_param: int) -> int:
        if n_code >= 0:
            # vkCode is the first DWORD in the Win32 KBDLLHOOKSTRUCT.
            vk = ctypes.cast(l_param, ctypes.POINTER(wintypes.DWORD)).contents.value
            if w_param in (WM_KEYUP, WM_SYSKEYUP):
                self._dismissed_modifiers.discard(vk)
            elif w_param in (WM_KEYDOWN, WM_SYSKEYDOWN):
                # Keep the current selection alive until an Ask chord is complete.
                if self._ask_registered:
                    mods, key = self._ask_keys
                    if any(vk in keys and mods & mod for mod, keys in MODIFIER_KEYS.items()):
                        return user32.CallNextHookEx(None, n_code, w_param, l_param)
                    if vk == key:
                        held = sum(mod for mod, keys in MODIFIER_KEYS.items()
                                   if any(user32.GetAsyncKeyState(k) & 0x8000 for k in keys))
                        if held == mods & ~MOD_NOREPEAT:
                            return user32.CallNextHookEx(None, n_code, w_param, l_param)
                dismissed = self._on_key_down()
                if dismissed and vk in self._hotkey_modifier_keys:
                    self._dismissed_modifiers.add(vk)
                if self._registered and vk == self.vk and (dismissed or self._dismissed_modifiers):
                    held = 0
                    for modifier, keys in MODIFIER_KEYS.items():
                        if any(user32.GetAsyncKeyState(key) & 0x8000 for key in keys):
                            held |= modifier
                    if held == (self.modifiers & ~MOD_NOREPEAT):
                        # The registered shortcut has already dismissed the open card.
                        return 1
        return user32.CallNextHookEx(None, n_code, w_param, l_param)

    def _run_loop(self) -> None:
        """Register the hotkey on this thread and process WM_HOTKEY messages."""
        self._thread_id = kernel32.GetCurrentThreadId()

        self._registered = bool(user32.RegisterHotKey(None, self.HOTKEY_ID, self.modifiers, self.vk))
        if not self._registered:
            err = ctypes.get_last_error()
            self._register_error = (
                f"Could not register hotkey '{self.hotkey_str}' (Win32 error {err}). "
                "Another app may already be using this shortcut."
            )
        additional_callback = None
        if self._additional_hotkey is not None:
            hotkey, callback = self._additional_hotkey
            modifiers, vk = parse_hotkey(hotkey)
            if user32.RegisterHotKey(None, self.ADDITIONAL_HOTKEY_ID, modifiers, vk):
                additional_callback = callback
                self.additional_registered = True
            else:
                print(f"[warning] Could not register '{hotkey}' (Win32 error {ctypes.get_last_error()}).")
        self._dismissed_modifiers.clear()
        self._register_ask()
        keyboard_hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._key_proc, None, 0)
        if not keyboard_hook:
            print(f"[warning] Could not install the keyboard dismissal hook (Win32 error {ctypes.get_last_error()}).")
        self._ready.set()
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_REFRESH_ASK:
                    self._register_ask()
                if msg.message != WM_HOTKEY:
                    continue
                if msg.wParam == self.HOTKEY_ID and self._registered:
                    threading.Thread(target=self.callback, args=(foreground_window(),), daemon=True).start()
                elif msg.wParam == self.ASK_ID and self._ask_registered and self._ask_hotkey:
                    threading.Thread(target=self._ask_hotkey[1], args=(foreground_window(),), daemon=True).start()
                elif msg.wParam == self.ADDITIONAL_HOTKEY_ID and additional_callback:
                    threading.Thread(target=additional_callback, daemon=True).start()
        finally:
            if self._ask_registered:
                user32.UnregisterHotKey(None, self.ASK_ID)
                self._ask_registered = False
            if keyboard_hook:
                user32.UnhookWindowsHookEx(keyboard_hook)
            if self._registered:
                user32.UnregisterHotKey(None, self.HOTKEY_ID)
                self._registered = False
            if additional_callback is not None:
                user32.UnregisterHotKey(None, self.ADDITIONAL_HOTKEY_ID)
                self.additional_registered = False
            self._thread_id = None
