"""
single_instance.py — Prevents launching duplicate background tray instances.

Uses a Windows named Mutex + writes `data/app.pid` so future tools (like an
`end.bat` script) can also inspect/stop the active process cleanly.
"""

import ctypes
from ctypes import wintypes
import hashlib
import os
from pathlib import Path
import threading
import time

from .config import APP_ROOT


kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
ERROR_ALREADY_EXISTS = 183
EVENT_MODIFY_STATE = 0x0002
WAIT_OBJECT_0 = 0x00000000

kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateEventW.restype = wintypes.HANDLE
kernel32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.OpenEventW.restype = wintypes.HANDLE
kernel32.SetEvent.argtypes = [wintypes.HANDLE]
kernel32.SetEvent.restype = wintypes.BOOL
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.WaitForSingleObject.restype = wintypes.DWORD


class SingleInstanceLock:
    """Acquires a Windows Mutex so only one Quick Meaning Finder runs at a time."""

    def __init__(self, pid_path: Path | None, mutex_name: str = "Local\\QuickMeaningFinder_SingleInstance") -> None:
        self.pid_path = pid_path
        self.mutex_name = mutex_name
        self._handle: wintypes.HANDLE | None = None

    def acquire(self) -> bool:
        """
        Try acquiring the mutex.
        Returns True if this is the sole running instance, False if another copy is active.
        """
        handle = kernel32.CreateMutexW(None, False, self.mutex_name)
        err = ctypes.get_last_error()
        if not handle:
            raise ctypes.WinError(err)

        if err == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            return False

        self._handle = handle
        if self.pid_path is not None:
            try:
                self.pid_path.parent.mkdir(parents=True, exist_ok=True)
                self.pid_path.write_text(str(os.getpid()), encoding="utf-8")
            except OSError:
                kernel32.CloseHandle(handle)
                self._handle = None
                raise
        return True

    def release(self) -> None:
        """Remove `data/app.pid` and release the Windows Mutex cleanly."""
        if self._handle is None:
            return
        try:
            if self.pid_path is not None:
                self.pid_path.unlink(missing_ok=True)
        except OSError:
            pass

        if self._handle is not None:
            try:
                kernel32.CloseHandle(self._handle)
            except Exception:
                pass
            self._handle = None

    def acquire_after_shutdown(self, timeout: float = 12.0) -> bool:
        """Request a graceful exit while waiting to take the app's lock."""
        deadline = time.monotonic() + timeout
        while not self.acquire():
            ShutdownSignal.trigger()
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.15)
        return True


class ShutdownSignal:
    """Named Win32 event allowing `end.bat` to request a graceful app exit."""

    _project = os.path.normcase(str(APP_ROOT.resolve()))
    _project_id = hashlib.sha256(os.fsencode(_project)).hexdigest()[:20]
    DEFAULT_NAME = f"Local\\QuickMeaningFinder_ShutdownEvent_{_project_id}"

    def __init__(self, event_name: str = DEFAULT_NAME) -> None:
        self.event_name = event_name
        self._handle: wintypes.HANDLE | None = None
        self._closed = threading.Event()

    def create(self) -> bool:
        """Create (or open) the manual-reset event in non-signaled state."""
        handle = kernel32.CreateEventW(None, True, False, self.event_name)
        if not handle:
            return False
        self._handle = handle
        return True

    def wait_for_signal(self) -> bool:
        """Block cleanly until `trigger()` is called or `close()` exits."""
        if not self._handle:
            return False
        while not self._closed.is_set():
            res = kernel32.WaitForSingleObject(self._handle, 250)
            if res == WAIT_OBJECT_0:
                return not self._closed.is_set()
        return False

    def close(self) -> None:
        """Stop waiting and release the Win32 event handle."""
        self._closed.set()
        if self._handle is not None:
            try:
                kernel32.SetEvent(self._handle)
                kernel32.CloseHandle(self._handle)
            except Exception:
                pass
            self._handle = None

    @classmethod
    def trigger(cls, event_name: str = DEFAULT_NAME) -> bool:
        """Signal the running app instance to shut down cleanly."""
        handle = kernel32.OpenEventW(EVENT_MODIFY_STATE, False, event_name)
        if not handle:
            return False
        try:
            return bool(kernel32.SetEvent(handle))
        finally:
            kernel32.CloseHandle(handle)
