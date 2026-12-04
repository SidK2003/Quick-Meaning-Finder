"""
capture_basic.py — Phase 1 text capture and safety filters.

Before sending a simulated Ctrl+C, we:
1. Check which app is currently focused and skip excluded apps (terminals,
   password managers, etc.) so Ctrl+C never kills a running terminal command.
2. Try Windows UI Automation (`TextPattern`) first — this reads highlighted text
   directly without touching your clipboard.
3. Fall back to a safe Ctrl+C copy (used for apps like Brave's PDF viewer)
   while restoring your previous clipboard text afterward.
"""

import ctypes
from ctypes import wintypes
import os
import time


user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

# Win32 constants for process inspection, keyboard input, and clipboard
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


# ---------------------------------------------------------------------------
# ctypes Structures required by Win32 SendInput
# ---------------------------------------------------------------------------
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


# Configure Win32 function signatures cleanly so 64-bit pointers never truncate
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


def get_cursor_pos() -> tuple[int, int]:
    """Return the current mouse cursor `(x, y)` coordinates in screen pixels."""
    pt = wintypes.POINT()
    if user32.GetCursorPos(ctypes.byref(pt)):
        return pt.x, pt.y
    return 400, 300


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

    Works cleanly in many native Windows apps, browsers, and editors, while
    returning None in apps whose renderer doesn't expose TextPattern (such as
    some PDF viewers).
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
            chunk = text_range.GetText(500)
            if chunk:
                parts.append(chunk)

        combined = " ".join(parts).strip()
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
    """
    Read current Unicode text from the Windows clipboard.

    Returns:
        (had_text_format, text_or_None)
    """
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
    """Restore text (or clear clipboard if `text` is None)."""
    if not _open_clipboard_with_retry():
        return
    try:
        user32.EmptyClipboard()
        if text is None:
            return

        # Windows CF_UNICODETEXT requires UTF-16LE with a null terminator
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
    Release any held hotkey modifiers (such as Shift/Alt) first, then send Ctrl+C.

    Releasing Shift is critical: if the user pressed Ctrl+Shift+Space and still
    holds Shift slightly, sending 'C' without releasing Shift would trigger
    Ctrl+Shift+C (Browser DevTools) instead of Copy!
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

    # Wait up to ~250ms for the target app to update the Windows clipboard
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

    # Restore previous clipboard text if there was any (or clear if it was empty)
    if had_prev_text:
        _write_clipboard_text(prev_text)
    else:
        _write_clipboard_text(None)

    return new_text.strip() if new_text else None


def capture_selected_text(excluded_processes: tuple[str, ...]) -> tuple[str | None, str | None]:
    """
    Capture currently highlighted text from the active window.

    Returns:
        (selected_text, status_reason)
        - status_reason is None on success, or "excluded_app" / "no_selection".
    """
    proc_name = get_foreground_process_name()
    if proc_name and proc_name in excluded_processes:
        return None, f"excluded_app:{proc_name}"

    # 1. Try zero-side-effect UI Automation first
    text = try_uia_selected_text()

    # 2. Fall back to safe Ctrl+C (needed for Brave's PDF viewer & canvas apps)
    if not text:
        text = copy_selection_via_clipboard()

    if not text:
        return None, "no_selection"

    # Collapse weird PDF linebreaks/multiple spaces cleanly and cap length
    cleaned = " ".join(text.split())
    if len(cleaned) > 400:
        cleaned = cleaned[:400].rsplit(" ", 1)[0]

    return cleaned, None
