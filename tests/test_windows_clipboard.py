"""Exercise real Windows clipboard APIs in a private window station."""

import ctypes
from ctypes import wintypes
import os
import struct
import sys
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch


def require(value):
    if not value:
        raise ctypes.WinError(ctypes.get_last_error())
    return value


def bind(dll, name, result_type, *arg_types):
    function = getattr(dll, name)
    function.argtypes = arg_types
    function.restype = result_type
    return function


def isolate():
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    get_station = bind(user32, "GetProcessWindowStation", wintypes.HANDLE)
    original = require(get_station())
    create_station = bind(user32, "CreateWindowStationW", wintypes.HANDLE,
                          wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p)
    set_station = bind(user32, "SetProcessWindowStation", wintypes.BOOL, wintypes.HANDLE)
    create_desktop = bind(user32, "CreateDesktopW", wintypes.HANDLE, wintypes.LPCWSTR,
                          wintypes.LPCWSTR, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
                          ctypes.c_void_p)
    set_desktop = bind(user32, "SetThreadDesktop", wintypes.BOOL, wintypes.HANDLE)
    # Let Windows name the station for this logon session. CWF_CREATE_ONLY
    # prevents the harness from joining an already-existing station.
    station = create_station(None, 1, 0x02000000, None)
    if not station:
        print("Cannot create a private window station", ctypes.get_last_error())
        sys.exit(77)
    require(set_station(station))
    if require(get_station()) == original:
        raise RuntimeError("Still attached to the original clipboard")
    desktop = require(create_desktop("QMFClipboardTest", None, None, 0, 0x02000000, None))
    require(set_desktop(desktop))
    print("Attached to a private Windows clipboard.")


def run():
    isolate()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from src import capture, clipboard
    user32, kernel32 = clipboard.user32, clipboard.kernel32
    create_window = bind(user32, "CreateWindowExW", wintypes.HWND, wintypes.DWORD,
                         wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                         ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                         wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p)
    destroy = bind(user32, "DestroyWindow", wintypes.BOOL, wintypes.HWND)
    register = bind(user32, "RegisterClipboardFormatW", wintypes.UINT, wintypes.LPCWSTR)
    allocate = bind(kernel32, "GlobalAlloc", wintypes.HGLOBAL, wintypes.UINT, ctypes.c_size_t)
    window_pid = bind(user32, "GetWindowThreadProcessId", wintypes.DWORD, wintypes.HWND,
                      ctypes.POINTER(wintypes.DWORD))

    def pid_of(hwnd):
        pid = wintypes.DWORD()
        window_pid(hwnd, ctypes.byref(pid))
        return pid.value

    def window(name):
        return require(create_window(0, "STATIC", name, 0, 0, 0, 0, 0, None, None, None, None))

    original = window("original")
    source = window("selected text")
    replacement = window("newer copy")
    owner = window("Quick Meaning Finder")
    html_fmt = require(register("HTML Format"))
    effect_fmt = require(register("Preferred DropEffect"))
    rtf_fmt = require(register("Rich Text Format"))
    history_fmt = require(register("CanIncludeInClipboardHistory"))
    file_fmt = 15
    dib_fmt = 8
    text_fmt = clipboard.CF_UNICODETEXT

    def text(value):
        return (value + "\0").encode("utf-16-le")

    def publish(hwnd, formats):
        require(user32.OpenClipboard(hwnd))
        try:
            require(user32.EmptyClipboard())
            for fmt, data in formats.items():
                handle = require(allocate(clipboard.GMEM_MOVEABLE, len(data)))
                try:
                    ptr = require(kernel32.GlobalLock(handle))
                    try:
                        ctypes.memmove(ptr, data, len(data))
                    finally:
                        kernel32.GlobalUnlock(handle)
                    require(user32.SetClipboardData(fmt, handle))
                except BaseException:
                    kernel32.GlobalFree(handle)
                    raise
        finally:
            require(user32.CloseClipboard())

    def payload(fmt, size):
        require(user32.OpenClipboard(None))
        try:
            handle = require(user32.GetClipboardData(fmt))
            ptr = require(kernel32.GlobalLock(handle))
            try:
                return ctypes.string_at(ptr, size)
            finally:
                kernel32.GlobalUnlock(handle)
        finally:
            require(user32.CloseClipboard())

    def temporary_copy(backup):
        publish(source, {text_fmt: text("highlighted term")})
        result = clipboard.read_copied_text(backup, lambda hwnd: pid_of(hwnd) == os.getpid())
        assert result and result[0] == "highlighted term", result
        return result[1]

    plain = text("Original text")
    html = b"Version:0.9\r\n<b>Original text</b>\0"
    pixel_rows = bytes.fromhex("0000ff00")
    dib = struct.pack("<IiiHHIIiiII", 40, 1, 1, 1, 24, 0, len(pixel_rows), 0, 0, 0, 0) + pixel_rows
    file_list = struct.pack("<IiiII", 20, 0, 0, 0, 1) + text("C:\\test\\image.png\0")
    copy_effect = struct.pack("<I", 1)
    cases = [
        ("plain text", {text_fmt: plain}),
        ("formatted text", {text_fmt: plain, html_fmt: html, rtf_fmt: b"{\\rtf1\\b Original text}\0"}),
        ("bitmap image", {dib_fmt: dib}),
        ("file drop and copy effect", {file_fmt: file_list, effect_fmt: copy_effect}),
    ]
    try:
        for name, formats in cases:
            publish(original, formats)
            backup = clipboard.backup_clipboard()
            try:
                assert backup.state == clipboard.BackupState.COMPLETE, (name, backup.state)
                seq = temporary_copy(backup)
                clipboard.finish_copy(backup, seq, owner)
                assert not backup.formats, name
                for fmt, data in formats.items():
                    assert payload(fmt, len(data)) == data, (name, fmt)
                print(f"PASS  {name} survives automatic-copy cleanup")
            finally:
                backup.release()

        for state in (clipboard.BackupState.FAILED, clipboard.BackupState.EMPTY):
            publish(original, {})
            backup = clipboard.backup_clipboard()
            assert backup.state == clipboard.BackupState.EMPTY
            backup.state = state
            clipboard.finish_copy(backup, temporary_copy(backup), owner)
            require(user32.OpenClipboard(None))
            try:
                assert user32.EnumClipboardFormats(0) == 0
            finally:
                require(user32.CloseClipboard())
            print(f"PASS  {state.name.lower()} backup leaves Ctrl+V with an empty clipboard")

        publish(original, {text_fmt: plain})
        backup = clipboard.backup_clipboard()
        try:
            seq = temporary_copy(backup)
            newer = text("newer copy")
            publish(replacement, {text_fmt: newer})
            clipboard.finish_copy(backup, seq, owner)
            assert payload(text_fmt, len(newer)) == newer
            print("PASS  newer copy survives cleanup")
        finally:
            backup.release()

        publish(original, {text_fmt: plain})
        backup = clipboard.backup_clipboard()
        try:
            publish(replacement, {text_fmt: newer})
            result = clipboard.read_copied_text(backup, lambda hwnd: pid_of(hwnd) == os.getpid() + 1)
            assert result is None and payload(text_fmt, len(newer)) == newer
            print("PASS  unrelated clipboard update before reading stays untouched")
        finally:
            backup.release()

        # Exercise the full fallback against a real Windows clipboard. Readers
        # can open it with NULL, in which case there is no PID to compare.
        def check_reader_lookup(selection):
            def reader_copy():
                publish(None, {text_fmt: text(selection)})
                assert clipboard.clipboard_owner() is None
                return True

            request = capture.SelectionRequest(source, os.getpid())
            with (
                patch.object(capture, "foreground_window", return_value=source),
                patch.object(capture, "_copy_keys_down", return_value=False),
                patch.object(capture, "try_uia_selected_text", return_value=None),
                patch.object(capture, "_send_ctrl_c", side_effect=reader_copy) as send,
            ):
                assert capture._copy_selection(request, owner, False) == selection
                send.assert_called_once()

        # A single screenshot followed by three reader lookups must remain
        # pasteable. Each restore must opt out of Windows clipboard history,
        # even when the initial copy explicitly opted in.
        for initial_history in (None, 1):
            screenshot = {dib_fmt: dib}
            if initial_history is not None:
                screenshot[history_fmt] = struct.pack("<I", initial_history)
            publish(original, screenshot)
            for selection in ("finance", "model", "the way money moves"):
                check_reader_lookup(selection)
                assert payload(dib_fmt, len(dib)) == dib
                assert payload(history_fmt, 4) == struct.pack("<I", 0)
        print("PASS  three reader lookups preserve screenshot bytes and exclude every restore from history")

        for state in clipboard.BackupState:
            formats = {} if state == clipboard.BackupState.EMPTY else {text_fmt: plain, html_fmt: html}
            publish(original, formats)
            def snapshot():
                backup = clipboard.backup_clipboard()
                if state == clipboard.BackupState.FAILED:
                    backup.release()
                    backup.state = state
                assert backup.state == state
                return backup

            with patch.object(capture, "backup_clipboard", side_effect=snapshot):
                check_reader_lookup("models")
            if state == clipboard.BackupState.COMPLETE:
                for fmt, data in formats.items():
                    assert payload(fmt, len(data)) == data
            else:
                require(user32.OpenClipboard(None))
                try:
                    assert user32.EnumClipboardFormats(0) == 0
                finally:
                    require(user32.CloseClipboard())
            print(f"PASS  ownerless reader copy with {state.name.lower()} backup")
    finally:
        for hwnd in (original, source, replacement, owner):
            require(destroy(hwnd))


@unittest.skipUnless(sys.platform == "win32", "Windows clipboard integration")
class PrivateClipboardTests(unittest.TestCase):
    def test_windows_clipboard_round_trip(self):
        # A process must switch stations before creating windows or importing GUI code.
        result = subprocess.run(
            [sys.executable, "-B", __file__], capture_output=True, text=True, timeout=30,
        )
        if result.returncode == 77:
            self.skipTest(result.stdout.strip())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    run()
