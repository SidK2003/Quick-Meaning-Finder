"""Snapshot and restore the current Win32 clipboard item."""

import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field
from enum import Enum, auto
import logging
import time
from typing import Callable


user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
ole32 = ctypes.WinDLL("ole32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
logger = logging.getLogger(__name__)

CF_BITMAP = 2
CF_METAFILEPICT = 3
CF_PALETTE = 9
CF_UNICODETEXT = 13
CF_ENHMETAFILE = 14
REGISTERED_FORMAT_START = 0xC000
GMEM_MOVEABLE = 0x0002
GMEM_ZEROINIT = 0x0040

# Display formats use the same storage as their corresponding standard formats.
DISPLAY_FORMAT_TYPES = {0x81: 1, 0x82: CF_BITMAP, 0x83: CF_METAFILEPICT, 0x8E: CF_ENHMETAFILE}
GLOBAL_MEMORY_FORMATS = {1, 4, 5, 6, 7, 8, 10, 11, 12, CF_UNICODETEXT, 15, 16, 17}
# OLE uses these records to describe or connect to its original data object.
# Windows can expose the restored, materialized formats without those records.
OLE_BOOKKEEPING = {"DataObject", "Ole Private Data"}


class METAFILEPICT(ctypes.Structure):
    _fields_ = [
        ("mm", wintypes.LONG),
        ("xExt", wintypes.LONG),
        ("yExt", wintypes.LONG),
        ("hMF", wintypes.HANDLE),
    ]


user32.OpenClipboard.argtypes = [wintypes.HWND]
user32.OpenClipboard.restype = wintypes.BOOL
user32.CloseClipboard.argtypes = []
user32.CloseClipboard.restype = wintypes.BOOL
user32.EmptyClipboard.argtypes = []
user32.EmptyClipboard.restype = wintypes.BOOL
user32.GetClipboardOwner.argtypes = []
user32.GetClipboardOwner.restype = wintypes.HWND
user32.GetClipboardData.argtypes = [wintypes.UINT]
user32.GetClipboardData.restype = wintypes.HANDLE
user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
user32.SetClipboardData.restype = wintypes.HANDLE
user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
user32.RegisterClipboardFormatW.restype = wintypes.UINT
user32.EnumClipboardFormats.argtypes = [wintypes.UINT]
user32.EnumClipboardFormats.restype = wintypes.UINT
user32.GetClipboardFormatNameW.argtypes = [wintypes.UINT, wintypes.LPWSTR, ctypes.c_int]
user32.GetClipboardFormatNameW.restype = ctypes.c_int
user32.GetClipboardSequenceNumber.argtypes = []
user32.GetClipboardSequenceNumber.restype = wintypes.DWORD
kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
kernel32.GlobalSize.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalSize.restype = ctypes.c_size_t
kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalUnlock.restype = wintypes.BOOL
kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalFree.restype = wintypes.HGLOBAL
ole32.OleDuplicateData.argtypes = [wintypes.HANDLE, wintypes.WORD, wintypes.UINT]
ole32.OleDuplicateData.restype = wintypes.HANDLE
gdi32.CopyEnhMetaFileW.argtypes = [wintypes.HANDLE, wintypes.LPCWSTR]
gdi32.CopyEnhMetaFileW.restype = wintypes.HANDLE
for delete_handle in (gdi32.DeleteObject, gdi32.DeleteMetaFile, gdi32.DeleteEnhMetaFile):
    delete_handle.argtypes = [wintypes.HANDLE]
    delete_handle.restype = wintypes.BOOL


class BackupState(Enum):
    EMPTY = auto()
    COMPLETE = auto()
    FAILED = auto()


@dataclass
class ClipboardBackup:
    state: BackupState
    sequence: int
    owner: int | None
    formats: dict[int, int] = field(default_factory=dict)

    def release(self) -> None:
        for fmt, handle in self.formats.items():
            kind = DISPLAY_FORMAT_TYPES.get(fmt, fmt)
            if kind in (CF_BITMAP, CF_PALETTE):
                gdi32.DeleteObject(handle)
            elif kind == CF_ENHMETAFILE:
                gdi32.DeleteEnhMetaFile(handle)
            else:
                if kind == CF_METAFILEPICT:
                    ptr = kernel32.GlobalLock(handle)
                    if ptr:
                        try:
                            gdi32.DeleteMetaFile(METAFILEPICT.from_address(ptr).hMF)
                        finally:
                            kernel32.GlobalUnlock(handle)
                kernel32.GlobalFree(handle)
        self.formats.clear()


def sequence_number() -> int:
    return user32.GetClipboardSequenceNumber()


def clipboard_owner() -> int | None:
    return user32.GetClipboardOwner()


def _open_for_write_or_backup(hwnd: int | None) -> bool:
    deadline = time.monotonic() + 0.15
    while not user32.OpenClipboard(hwnd):
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.01)
    return True


def _duplicate_format(fmt: int) -> int | None:
    kind = DISPLAY_FORMAT_TYPES.get(fmt, fmt)
    gdi_format = kind in (CF_BITMAP, CF_METAFILEPICT, CF_PALETTE, CF_ENHMETAFILE)
    if not (gdi_format or kind in GLOBAL_MEMORY_FORMATS or kind >= REGISTERED_FORMAT_START):
        return None
    source = user32.GetClipboardData(fmt)
    if not source:
        return None
    if kind == CF_ENHMETAFILE:
        return gdi32.CopyEnhMetaFileW(source, None)
    if not gdi_format and not kernel32.GlobalSize(source):
        return None
    return ole32.OleDuplicateData(source, kind, GMEM_MOVEABLE)


def backup_clipboard() -> ClipboardBackup:
    if not _open_for_write_or_backup(None):
        return ClipboardBackup(BackupState.FAILED, sequence_number(), clipboard_owner())

    backup = ClipboardBackup(BackupState.FAILED, 0, None)
    try:
        fmt = 0
        saw_format = False
        while True:
            ctypes.set_last_error(0)
            fmt = user32.EnumClipboardFormats(fmt)
            if not fmt:
                if ctypes.get_last_error() == 0:
                    if backup.formats:
                        backup.state = BackupState.COMPLETE
                    elif not saw_format:
                        backup.state = BackupState.EMPTY
                break
            saw_format = True
            if fmt >= REGISTERED_FORMAT_START:
                name = ctypes.create_unicode_buffer(256)
                user32.GetClipboardFormatNameW(fmt, name, len(name))
                if name.value in OLE_BOOKKEEPING:
                    continue
            handle = _duplicate_format(fmt)
            if not handle:
                break
            backup.formats[fmt] = handle
    finally:
        # Reading delayed formats can change the sequence even while open.
        backup.sequence = sequence_number()
        backup.owner = clipboard_owner()
        user32.CloseClipboard()
        if backup.state == BackupState.FAILED:
            backup.release()
    return backup


def read_copied_text(
    backup: ClipboardBackup,
    owner_matches: Callable[[int | None], bool],
) -> tuple[str, int] | None:
    """Read and identify a fresh text item under the same clipboard lock."""
    # Avoid competing with the source for OpenClipboard while it handles Ctrl+C.
    # A new owner may still need GetClipboardData to render delayed text.
    if sequence_number() == backup.sequence and clipboard_owner() == backup.owner:
        return None
    if not user32.OpenClipboard(None):
        return None
    try:
        owner = clipboard_owner()
        # A previous owner disappearing does not make the old data fresh.
        if (not owner or owner == backup.owner) and sequence_number() == backup.sequence:
            return None
        if not owner_matches(owner):
            return None
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return None
        size = kernel32.GlobalSize(handle) // ctypes.sizeof(ctypes.c_wchar)
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return None
        try:
            text = ctypes.wstring_at(ptr, size).partition("\0")[0]
            copy_sequence = sequence_number()
            if copy_sequence == backup.sequence or clipboard_owner() != owner:
                return None
            return text, copy_sequence
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def _exclude_restore_from_history(formats: dict[int, int]) -> None:
    """A zero DWORD tells Windows to leave this restore out of Win+V."""
    fmt = user32.RegisterClipboardFormatW("CanIncludeInClipboardHistory")
    if not fmt:
        logger.warning("Could not register the clipboard history format (Win32 error %d)", ctypes.get_last_error())
        return
    flag = kernel32.GlobalAlloc(GMEM_MOVEABLE | GMEM_ZEROINIT, ctypes.sizeof(wintypes.DWORD))
    if not flag:
        logger.warning("Could not allocate the clipboard history flag (Win32 error %d)", ctypes.get_last_error())
        return
    # The original copy may explicitly request history. Replace its duplicated
    # flag and transfer the new handle with the other formats in the same write.
    if fmt in formats:
        kernel32.GlobalFree(formats[fmt])
    formats[fmt] = flag


def finish_copy(backup: ClipboardBackup, copy_sequence: int, owner_hwnd: int | None) -> None:
    """Restore the snapshot or clear the temporary copy if it is still current."""
    if not _open_for_write_or_backup(owner_hwnd):
        logger.warning("Could not open the clipboard for cleanup (Win32 error %d)", ctypes.get_last_error())
        return
    try:
        if sequence_number() != copy_sequence:
            return
        if backup.state == BackupState.COMPLETE:
            _exclude_restore_from_history(backup.formats)
        if not user32.EmptyClipboard():
            logger.warning("Could not clear the temporary copy (Win32 error %d)", ctypes.get_last_error())
            return
        if backup.state == BackupState.COMPLETE:
            for fmt, handle in list(backup.formats.items()):
                if user32.SetClipboardData(fmt, handle):
                    del backup.formats[fmt]  # Windows now owns the handle.
                else:
                    logger.warning("Could not restore clipboard format %d (Win32 error %d)", fmt, ctypes.get_last_error())
    finally:
        user32.CloseClipboard()
