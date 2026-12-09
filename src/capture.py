"""
capture.py — System-wide text capture and safety filters (Phase 2).

Handles both manual hotkey triggers and automatic mouse-selection triggers
across all Windows applications (Brave, Chrome, PDFs, Word, VS Code, Notepad,
etc.) while skipping places where text capture is unsafe or unwanted:
- Terminals & shells (where simulated Ctrl+C interrupts running commands)
- Password managers
- Direct3D fullscreen games / presentation mode
"""

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import os
import time


user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)

# Win32 constants for process inspection, cursor checks, keyboard input, and clipboard
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12  # Alt key
VK_LSHIFT = 0xA0
VK_RSHIFT = 0xA1
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_LMENU = 0xA4
VK_RMENU = 0xA5
VK_C = 0x43

# Standard Windows I-beam text cursor resource ID
IDC_IBEAM = 32513
CURSOR_SHOWING = 0x00000001

# SHQueryUserNotificationState value for exclusive Direct3D fullscreen games.
# Note: QUNS_BUSY (2) is also returned on Windows 11 during Focus Assist / DND
# or maximized apps, so we must ONLY treat QUNS_RUNNING_D3D_FULL_SCREEN (3) as a game!
QUNS_RUNNING_D3D_FULL_SCREEN = 3


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("union", _INPUT_UNION),
    ]


class CURSORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hCursor", wintypes.HANDLE),
        ("ptScreenPos", wintypes.POINT),
    ]


# Configure Win32 API signatures safely for 64-bit Windows
kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalUnlock.restype = wintypes.BOOL
kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalFree.restype = wintypes.HGLOBAL

user32.OpenClipboard.argtypes = [wintypes.HWND]
user32.OpenClipboard.restype = wintypes.BOOL
user32.CloseClipboard.argtypes = []
user32.CloseClipboard.restype = wintypes.BOOL
user32.EmptyClipboard.argtypes = []
user32.EmptyClipboard.restype = wintypes.BOOL
user32.GetClipboardData.argtypes = [wintypes.UINT]
user32.GetClipboardData.restype = wintypes.HANDLE
user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
user32.SetClipboardData.restype = wintypes.HANDLE
user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
user32.IsClipboardFormatAvailable.restype = wintypes.BOOL
user32.GetClipboardSequenceNumber.argtypes = []
user32.GetClipboardSequenceNumber.restype = wintypes.DWORD
user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT
user32.LoadCursorW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
user32.LoadCursorW.restype = wintypes.HANDLE
user32.GetCursorInfo.argtypes = [ctypes.POINTER(CURSORINFO)]
user32.GetCursorInfo.restype = wintypes.BOOL
shell32.SHQueryUserNotificationState.argtypes = [ctypes.POINTER(ctypes.c_int)]
shell32.SHQueryUserNotificationState.restype = ctypes.c_long

# Shared handle for the standard Windows text-selection I-beam cursor
_SYSTEM_IBEAM_HANDLE = user32.LoadCursorW(None, ctypes.c_void_p(IDC_IBEAM))


def get_cursor_pos() -> tuple[int, int]:
    """Return the current mouse cursor `(x, y)` coordinates in screen pixels."""
    pt = wintypes.POINT()
    if user32.GetCursorPos(ctypes.byref(pt)):
        return pt.x, pt.y
    return 400, 300


def is_cursor_ibeam() -> bool:
    """
    Return True if the global Windows cursor is currently the text-selection I-beam.

    This helps distinguish highlighting text (in Brave, PDFs, Word, Notepad, etc.)
    from dragging window borders, sliders, icons, or scrollbars.
    """
    if not _SYSTEM_IBEAM_HANDLE:
        return True

    ci = CURSORINFO()
    ci.cbSize = ctypes.sizeof(CURSORINFO)
    if not user32.GetCursorInfo(ctypes.byref(ci)):
        return False
    return bool(ci.flags & CURSOR_SHOWING) and (ci.hCursor == _SYSTEM_IBEAM_HANDLE)


def is_fullscreen_game_active() -> bool:
    """
    Ask Windows whether an exclusive Direct3D fullscreen game currently owns
    the screen.
    """
    state = ctypes.c_int(0)
    hr = shell32.SHQueryUserNotificationState(ctypes.byref(state))
    if hr != 0:
        return False
    return state.value == QUNS_RUNNING_D3D_FULL_SCREEN


def get_foreground_process_name() -> str | None:
    """Return the executable filename (e.g., `brave.exe`) of the active window."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None

    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return None

    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not handle:
        return None

    try:
        buf_size = wintypes.DWORD(512)
        buf = ctypes.create_unicode_buffer(512)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(buf_size)):
            return os.path.basename(buf.value).lower()
        return None
    finally:
        kernel32.CloseHandle(handle)


def try_uia_selected_text() -> str | None:
    """
    Attempt to read highlighted text using Windows UI Automation (no clipboard).

    Works cleanly in many native Windows apps and editors, while returning None
    in apps whose renderer doesn't expose TextPattern (such as some PDF viewers).
    """
    try:
        import comtypes
        import comtypes.client
    except ImportError:
        return None

    com_initialized = False
    try:
        comtypes.CoInitialize()
        com_initialized = True

        # Generates/loads UIAutomationClient wrapper inside `.venv/Lib/site-packages/comtypes/gen`
        uia_mod = comtypes.client.GetModule("UIAutomationCore.dll")
        uia = comtypes.client.CreateObject(
            "{ff48dba4-60ef-4201-aa87-54103eef594e}",  # CLSID_CUIAutomation
            interface=uia_mod.IUIAutomation,
        )

        focused = uia.GetFocusedElement()
        if not focused:
            return None

        # UIA_TextPatternId = 10014
        pattern_unknown = focused.GetCurrentPattern(10014)
        if not pattern_unknown:
            return None

        text_pattern = pattern_unknown.QueryInterface(uia_mod.IUIAutomationTextPattern)
        selection = text_pattern.GetSelection()
        if not selection or selection.Length == 0:
            return None

        parts: list[str] = []
        for idx in range(selection.Length):
            text_range = selection.GetElement(idx)
            chunk = text_range.GetText(-1)
            if chunk:
                parts.append(chunk)

        combined = " ".join(parts)
        return combined or None
    except Exception:
        return None
    finally:
        if com_initialized:
            try:
                comtypes.CoUninitialize()
            except Exception:
                pass


def _open_clipboard_with_retry(retries: int = 8) -> bool:
    """Try opening the Windows clipboard, retrying briefly if another app holds it."""
    for _ in range(retries):
        if user32.OpenClipboard(None):
            return True
        time.sleep(0.01)
    return False


def _read_clipboard_text() -> tuple[bool, str | None]:
    """Return `(had_text_format, text_or_None)` from the Windows clipboard."""
    if not _open_clipboard_with_retry():
        return False, None
    try:
        if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
            return False, None
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return True, None
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return True, None
        try:
            return True, ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def _write_clipboard_text(text: str | None) -> None:
    """Restore clipboard Unicode text (or empty it if `text` is None)."""
    if not _open_clipboard_with_retry():
        return
    try:
        user32.EmptyClipboard()
        if text is None:
            return

        raw_bytes = (text + "\0").encode("utf-16-le")
        hmem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(raw_bytes))
        if not hmem:
            return

        ptr = kernel32.GlobalLock(hmem)
        if not ptr:
            kernel32.GlobalFree(hmem)
            return

        try:
            ctypes.memmove(ptr, raw_bytes, len(raw_bytes))
        finally:
            kernel32.GlobalUnlock(hmem)

        if not user32.SetClipboardData(CF_UNICODETEXT, hmem):
            kernel32.GlobalFree(hmem)
    finally:
        user32.CloseClipboard()


def _key_event(vk: int, key_up: bool = False) -> INPUT:
    """Create a Win32 INPUT keyboard event structure."""
    flags = KEYEVENTF_KEYUP if key_up else 0
    return INPUT(
        type=INPUT_KEYBOARD,
        union=_INPUT_UNION(ki=KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0)),
    )


def _send_ctrl_c() -> None:
    """
    Release any held modifier keys (such as Shift/Alt) first, then send Ctrl+C.

    Releasing Shift prevents triggering Ctrl+Shift+C (Browser DevTools) when
    capturing right after Shift+Click or Ctrl+Shift+Space.
    """
    release_events = [
        _key_event(vk, key_up=True)
        for vk in (
            VK_SHIFT, VK_LSHIFT, VK_RSHIFT,
            VK_MENU, VK_LMENU, VK_RMENU,
            VK_CONTROL, VK_LCONTROL, VK_RCONTROL,
        )
    ]
    arr_rel = (INPUT * len(release_events))(*release_events)
    user32.SendInput(len(release_events), arr_rel, ctypes.sizeof(INPUT))
    time.sleep(0.02)

    copy_events = [
        _key_event(VK_CONTROL, key_up=False),
        _key_event(VK_C, key_up=False),
        _key_event(VK_C, key_up=True),
        _key_event(VK_CONTROL, key_up=True),
    ]
    arr_copy = (INPUT * len(copy_events))(*copy_events)
    user32.SendInput(len(copy_events), arr_copy, ctypes.sizeof(INPUT))


def copy_selection_via_clipboard() -> str | None:
    """
    Simulate Ctrl+C safely, read the copied selection, and restore the user's
    previous clipboard text.
    """
    had_prev_text, prev_text = _read_clipboard_text()
    seq_before = user32.GetClipboardSequenceNumber()

    _send_ctrl_c()

    copied = False
    deadline = time.monotonic() + 0.25
    while time.monotonic() < deadline:
        if user32.GetClipboardSequenceNumber() != seq_before:
            copied = True
            break
        time.sleep(0.01)

    if not copied:
        return None

    _, new_text = _read_clipboard_text()

    if had_prev_text:
        _write_clipboard_text(prev_text)
    else:
        _write_clipboard_text(None)

    return new_text if new_text else None


def is_meaningful_selection(text: str, max_auto_chars: int = 400) -> bool:
    """
    Filter out accidental 1-character clicks, pure punctuation, or massive drags
    when showing the automatic floating button.
    """
    if not text or len(text) > max_auto_chars:
        return False
    alnum_count = sum(1 for ch in text if ch.isalnum())
    return alnum_count >= 2


@dataclass(frozen=True)
class CapturedSelection:
    lookup_text: str
    original_text: str


def capture_selected_text(
    excluded_processes: tuple[str, ...],
    max_chars: int = 400,
    check_fullscreen: bool = True,
) -> tuple[CapturedSelection | None, str | None]:
    """
    Capture currently highlighted text from the active window.

    Returns:
        (selection, status_reason), with the original text available for copying.
        - status_reason is None on success, or one of:
          "fullscreen_app", "excluded_app:<exe>", "no_selection".
    """
    if check_fullscreen and is_fullscreen_game_active():
        return None, "fullscreen_app"

    proc_name = get_foreground_process_name()
    if proc_name and proc_name in excluded_processes:
        return None, f"excluded_app:{proc_name}"

    # 1. Try zero-side-effect UI Automation first
    text = try_uia_selected_text()

    # 2. Fall back to safe Ctrl+C (needed for Brave's PDF viewer & canvas apps)
    if not text or not text.strip():
        text = copy_selection_via_clipboard()

    if not text or not text.strip():
        return None, "no_selection"

    # Collapse weird PDF linebreaks/multiple spaces cleanly and cap length
    cleaned = " ".join(text.split())
    if len(cleaned) > max_chars:
        prefix = cleaned[:max_chars]
        cleaned = prefix.rsplit(" ", 1)[0] if " " in prefix and cleaned[max_chars] != " " else prefix

    return CapturedSelection(cleaned, text), None
