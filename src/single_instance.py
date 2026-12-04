"""
single_instance.py — Prevents launching duplicate background tray instances.

Uses a Windows named Mutex + writes `data/app.pid` so future tools (like an
`end.bat` script) can also inspect/stop the active process cleanly.
"""

import ctypes
from ctypes import wintypes
import os
from pathlib import Path


kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
ERROR_ALREADY_EXISTS = 183

kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL


class SingleInstanceLock:
    """Acquires a Windows Mutex so only one Quick Meaning Finder runs at a time."""

    def __init__(self, pid_path: Path, mutex_name: str = "Local\\QuickMeaningFinder_SingleInstance") -> None:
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
            return True  # Fail open if OS denies mutex creation (e.g. restricted sandbox)

        if err == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            return False

        self._handle = handle
        self.pid_path.parent.mkdir(parents=True, exist_ok=True)
        self.pid_path.write_text(str(os.getpid()), encoding="utf-8")
        return True

    def release(self) -> None:
        """Remove `data/app.pid` and release the Windows Mutex cleanly."""
        try:
            if self.pid_path.exists():
                self.pid_path.unlink(missing_ok=True)
        except OSError:
            pass

        if self._handle is not None:
            try:
                kernel32.CloseHandle(self._handle)
            except Exception:
                pass
            self._handle = None
