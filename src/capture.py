"""
capture.py — System-wide text capture and safety filters (Phase 2).

Handles both manual hotkey triggers and automatic mouse-selection triggers
across all Windows applications (Brave, Chrome, PDFs, Word, VS Code, Notepad,
etc.) while skipping places where text capture is unsafe or unwanted:
- Terminals & shells (where Ctrl+C interrupts running commands)
- Password managers
- Direct3D fullscreen games / presentation mode
"""

import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field
import os
import threading
import time
from typing import Callable

from .clipboard import backup_clipboard, clipboard_owner, finish_copy, read_copied_text, sequence_number


user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
COPY_WAIT_SECONDS = 1.0
MODIFIER_WAIT_SECONDS = 1.0
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
VK_CONTROL = 0x11
VK_C = ord("C")
COPY_KEYS = (0x10, VK_CONTROL, 0x12, 0x5B, 0x5C, VK_C)  # Shift, Ctrl, Alt, Win, C
EM_GETSEL = 0x00B0
WM_GETTEXT = 0x000D
GWL_STYLE = -16
ES_PASSWORD = 0x0020
SMTO_ABORTIFHUNG = 0x0002

# Standard Windows I-beam text cursor resource ID
IDC_IBEAM = 32513
CURSOR_SHOWING = 0x00000001

# SHQueryUserNotificationState value for exclusive Direct3D fullscreen games.
# Note: QUNS_BUSY (2) is also returned on Windows 11 during Focus Assist / DND
# or maximized apps, so we must ONLY treat QUNS_RUNNING_D3D_FULL_SCREEN (3) as a game!
QUNS_RUNNING_D3D_FULL_SCREEN = 3


class CURSORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hCursor", wintypes.HANDLE),
        ("ptScreenPos", wintypes.POINT),
    ]


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hwndActive", wintypes.HWND),
        ("hwndFocus", wintypes.HWND),
        ("hwndCapture", wintypes.HWND),
        ("hwndMenuOwner", wintypes.HWND),
        ("hwndMoveSize", wintypes.HWND),
        ("hwndCaret", wintypes.HWND),
        ("rcCaret", wintypes.RECT),
    ]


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


class INPUTDATA(ctypes.Union):
    # MOUSEINPUT determines the size and alignment of the Win32 INPUT union.
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("data", INPUTDATA)]


# Configure Win32 API signatures safely for 64-bit Windows
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.GetPackageFamilyName.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.UINT), wintypes.LPWSTR]
kernel32.GetPackageFamilyName.restype = wintypes.LONG
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = wintypes.LONG
user32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GUITHREADINFO)]
user32.GetGUIThreadInfo.restype = wintypes.BOOL
user32.IsChild.argtypes = [wintypes.HWND, wintypes.HWND]
user32.IsChild.restype = wintypes.BOOL
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int
user32.IsWindowUnicode.argtypes = [wintypes.HWND]
user32.IsWindowUnicode.restype = wintypes.BOOL
user32.SendMessageTimeoutW.argtypes = [
    wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
    wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t),
]
user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = wintypes.SHORT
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
_copy_lock = threading.Lock()


class PasswordSelection(Exception):
    """The focused control reports that it contains a password."""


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


def foreground_window() -> int:
    return user32.GetForegroundWindow() or 0


def _window_pid(hwnd: int) -> int:
    pid = wintypes.DWORD()
    if hwnd:
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _process_name(pid: int) -> str | None:
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None

    try:
        buf = ctypes.create_unicode_buffer(32768)
        buf_size = wintypes.DWORD(len(buf))
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(buf_size)):
            return os.path.basename(buf.value).lower()
        return None
    finally:
        kernel32.CloseHandle(handle)


def _package_family(pid: int) -> str | None:
    """Identify helpers of a packaged app even when they own no focused window."""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        name = ctypes.create_unicode_buffer(256)
        length = wintypes.UINT(len(name))
        if kernel32.GetPackageFamilyName(handle, ctypes.byref(length), name) == 0:
            return name.value or None
        return None
    finally:
        kernel32.CloseHandle(handle)


def _classic_edit_selection(element) -> str | None:
    """Older Win32 Edit controls can expose offsets without a UIA TextPattern."""
    if element.CurrentClassName.casefold() != "edit" or element.CurrentIsPassword:
        return None
    hwnd = element.CurrentNativeWindowHandle
    if not hwnd or not user32.IsWindowUnicode(hwnd) or user32.GetWindowLongW(hwnd, GWL_STYLE) & ES_PASSWORD:
        return None
    result = ctypes.c_size_t()
    # Both queries are read-only. Bound the wait if the source thread is busy.
    if not user32.SendMessageTimeoutW(hwnd, EM_GETSEL, 0, 0, SMTO_ABORTIFHUNG, 200, ctypes.byref(result)):
        return None
    if result.value & 0xFFFFFFFF == 0xFFFFFFFF:
        return None  # The packed offsets cannot represent this selection.
    start, end = result.value & 0xFFFF, (result.value >> 16) & 0xFFFF
    if start >= end:
        return None
    buffer = ctypes.create_unicode_buffer(end + 1)
    received = user32.SendMessageTimeoutW(
        hwnd, WM_GETTEXT, len(buffer), ctypes.addressof(buffer), SMTO_ABORTIFHUNG, 200, ctypes.byref(result),
    )
    if not received or result.value < end:
        return None
    # Edit offsets are UTF-16 code units, including both halves of surrogate pairs.
    return ctypes.wstring_at(ctypes.addressof(buffer) + start * ctypes.sizeof(ctypes.c_wchar), end - start)


def _focused_control(hwnd: int) -> int | None:
    thread_id = user32.GetWindowThreadProcessId(hwnd, None)
    info = GUITHREADINFO(cbSize=ctypes.sizeof(GUITHREADINFO))
    if not thread_id or not user32.GetGUIThreadInfo(thread_id, ctypes.byref(info)):
        return None
    return info.hwndFocus


def _is_native_password_field(control: int | None) -> bool:
    if not control:
        return False
    name = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(control, name, len(name))
    return (name.value.casefold() == "edit" or name.value.casefold().startswith("richedit")) and bool(
        user32.GetWindowLongW(control, GWL_STYLE) & ES_PASSWORD
    )


def try_uia_selected_text(hwnd: int, *, password_check_only: bool = False) -> str | None:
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
        target = uia.ElementFromHandle(hwnd)
        # A focused text run can expose its selection through its document.
        # Only query providers after verifying they belong to the triggering window.
        ancestors = []
        walker = uia.RawViewWalker
        while focused:
            ancestors.append(focused)
            try:
                if focused.CurrentIsPassword:
                    raise PasswordSelection
            except comtypes.COMError:
                pass
            if uia.CompareElements(focused, target):
                break
            focused = walker.GetParentElement(focused)
        else:
            return None

        if password_check_only:
            return None

        for element in ancestors:
            try:
                pattern = element.GetCurrentPattern(10014)  # UIA_TextPatternId
                if not pattern:
                    continue
                ranges = pattern.QueryInterface(uia_mod.IUIAutomationTextPattern).GetSelection()
                if ranges:
                    parts = [ranges.GetElement(i).GetText(-1) for i in range(ranges.Length)]
                    selected = " ".join(part for part in parts if part)
                    if selected.strip():
                        return selected
            except comtypes.COMError:
                continue
        return _classic_edit_selection(ancestors[0])
    except PasswordSelection:
        raise
    except Exception:
        return None
    finally:
        if com_initialized:
            try:
                comtypes.CoUninitialize()
            except Exception:
                pass


def _copy_keys_down() -> bool:
    return any(user32.GetAsyncKeyState(key) & 0x8000 for key in COPY_KEYS)


def _send_ctrl_c() -> bool:
    events = (INPUT * 4)(
        INPUT(INPUT_KEYBOARD, INPUTDATA(ki=KEYBDINPUT(wVk=VK_CONTROL))),
        INPUT(INPUT_KEYBOARD, INPUTDATA(ki=KEYBDINPUT(wVk=VK_C))),
        INPUT(INPUT_KEYBOARD, INPUTDATA(ki=KEYBDINPUT(wVk=VK_C, dwFlags=KEYEVENTF_KEYUP))),
        INPUT(INPUT_KEYBOARD, INPUTDATA(ki=KEYBDINPUT(wVk=VK_CONTROL, dwFlags=KEYEVENTF_KEYUP))),
    )
    sent = user32.SendInput(len(events), events, ctypes.sizeof(INPUT))
    if 0 < sent < len(events):
        # Release any synthetic key that a partial send left down.
        remaining = events[3:] if sent == 1 else events[sent:]
        releases = (INPUT * len(remaining))(*remaining)
        user32.SendInput(len(releases), releases, ctypes.sizeof(INPUT))
    return sent >= 2  # Copy may already have fired even if Windows stopped before key-up.


def is_meaningful_selection(text: str, max_auto_chars: int = 400) -> bool:
    """
    Filter out accidental 1-character clicks, pure punctuation, or massive drags
    when triggering Instant Explain without an explicit click.
    """
    if not text or len(text) > max_auto_chars:
        return False
    alnum_count = sum(1 for ch in text if ch.isalnum())
    return alnum_count >= 2


@dataclass(frozen=True)
class CapturedSelection:
    lookup_text: str
    original_text: str


@dataclass(eq=False)
class SelectionRequest:
    hwnd: int
    pid: int = 0
    cancelled: threading.Event = field(default_factory=threading.Event)
    started: bool = False

    def still_current(self) -> bool:
        return (
            not self.cancelled.is_set() and foreground_window() == self.hwnd
            and _window_pid(self.hwnd) == self.pid
        )


def _ineligible_reason(
    request: SelectionRequest, excluded_processes: tuple[str, ...], check_fullscreen: bool,
) -> str | None:
    if not request.hwnd or not request.still_current():
        return "window_changed"
    process = _process_name(request.pid) if request.pid else None
    if not process or request.pid == os.getpid():
        return "unknown_app"
    if process in excluded_processes:
        return f"excluded_app:{process}"
    if check_fullscreen and is_fullscreen_game_active():
        return "fullscreen_app"
    return None


def selection_request(hwnd: int, excluded_processes: tuple[str, ...]) -> SelectionRequest | None:
    """Check mouse selection eligibility without reading text or the clipboard."""
    request = SelectionRequest(hwnd, _window_pid(hwnd))
    if _ineligible_reason(request, excluded_processes, check_fullscreen=True) is None:
        return request
    return None


def wait_for_copy_cleanup() -> bool:
    """After cancelling capture, keep the clipboard owner alive for a pending restore."""
    if not _copy_lock.acquire(timeout=COPY_WAIT_SECONDS + 0.5):
        return False
    _copy_lock.release()
    return True


def _copy_owner_check(request: SelectionRequest, control: int | None) -> Callable[[int | None], bool]:
    """Bind clipboard ownership checks to one specific automatic Copy."""
    pids = {request.pid}
    if control and user32.IsChild(request.hwnd, control):
        child_pid = _window_pid(control)
        if child_pid:
            pids.add(child_pid)
    family = _package_family(request.pid)
    rejected = set()

    def matches(owner: int | None) -> bool:
        if not owner:
            # Some readers (including SumatraPDF) use OpenClipboard(NULL).
            # Only accept a fresh update during this Copy while the source is
            # still active. Never reclassify a foreign writer when it exits.
            return not rejected and request.still_current()
        pid = _window_pid(owner)
        if pid in pids:
            return True
        if pid not in rejected:
            # Packaged apps such as WhatsApp copy via a separate WebView host.
            if pid and family and _package_family(pid) == family:
                pids.add(pid)
                return True
            rejected.add(pid)
        return False

    return matches


def _copy_selection(request: SelectionRequest, owner_hwnd: int | None, check_fullscreen: bool) -> str | None:
    with _copy_lock:
        deadline = time.monotonic() + MODIFIER_WAIT_SECONDS
        while _copy_keys_down():
            if not request.still_current() or time.monotonic() >= deadline:
                return None
            request.cancelled.wait(0.01)
        if not request.still_current():
            return None

        backup = backup_clipboard()
        try:
            deadline = time.monotonic() + COPY_WAIT_SECONDS
            while True:
                if not request.still_current():
                    return None
                # Focus can move within the same window during a slow backup.
                # Check UIA again without reading another selection.
                try_uia_selected_text(request.hwnd, password_check_only=True)
                control = _focused_control(request.hwnd)
                if _is_native_password_field(control):
                    raise PasswordSelection
                owner_matches = _copy_owner_check(request, control)
                if (
                    (check_fullscreen and is_fullscreen_game_active())
                    or _copy_keys_down() or not request.still_current()
                ):
                    return None
                if backup.sequence == sequence_number() and backup.owner == clipboard_owner():
                    break
                if time.monotonic() >= deadline:
                    return None
                backup.release()
                backup = backup_clipboard()
            if not _send_ctrl_c():
                return None

            deadline = time.monotonic() + COPY_WAIT_SECONDS
            # Once sent, look for our copy even if the lookup was cancelled.
            # The request check at the caller prevents showing a stale result.
            while time.monotonic() < deadline:
                copied = read_copied_text(backup, owner_matches)
                if copied is not None:
                    text, copy_sequence = copied
                    finish_copy(backup, copy_sequence, owner_hwnd)
                    return text
                time.sleep(0.01)
            return None
        finally:
            backup.release()


def capture_selected_text(
    excluded_processes: tuple[str, ...],
    max_chars: int = 400,
    check_fullscreen: bool = True,
    *,
    request: SelectionRequest | None = None,
    clipboard_hwnd: int | None = None,
) -> tuple[CapturedSelection | None, str | None]:
    """Read the triggered window's selection, using automatic Copy if needed."""
    if request is None:
        hwnd = foreground_window()
        request = SelectionRequest(hwnd, _window_pid(hwnd))
    reason = _ineligible_reason(request, excluded_processes, check_fullscreen)
    if reason is not None:
        return None, reason
    try:
        if _is_native_password_field(_focused_control(request.hwnd)):
            raise PasswordSelection
        text = try_uia_selected_text(request.hwnd)
        if not request.still_current():
            return None, "window_changed"
        if not text or not text.strip():
            text = _copy_selection(request, clipboard_hwnd, check_fullscreen)
    except PasswordSelection:
        return None, "password_field"
    if not request.still_current() or (check_fullscreen and is_fullscreen_game_active()):
        return None, "window_changed"
    if not text or not text.strip():
        return None, "no_selection"

    # Collapse weird PDF linebreaks/multiple spaces cleanly and cap length
    cleaned = " ".join(text.split())
    if len(cleaned) > max_chars:
        prefix = cleaned[:max_chars]
        cleaned = prefix.rsplit(" ", 1)[0] if " " in prefix and cleaned[max_chars] != " " else prefix

    return CapturedSelection(cleaned, text), None
