"""Windows theme settings for the app's native window frame and menus."""

import ctypes
from ctypes import wintypes
import sys


def client_animations_enabled() -> bool:
    """Follow Windows' Animation effects setting. Stay still if unavailable."""
    enabled = wintypes.BOOL()
    # SPI_GETCLIENTAREAANIMATION
    return bool(ctypes.windll.user32.SystemParametersInfoW(
        0x1042, 0, ctypes.byref(enabled), 0
    ) and enabled.value)


class _HighContrast(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("dwFlags", wintypes.DWORD),
        ("lpszDefaultScheme", wintypes.LPWSTR),
    ]


def high_contrast_enabled() -> bool:
    setting = _HighContrast(cbSize=ctypes.sizeof(_HighContrast))
    # SPI_GETHIGHCONTRAST and HCF_HIGHCONTRASTON.
    queried = ctypes.windll.user32.SystemParametersInfoW(0x0042, setting.cbSize, ctypes.byref(setting), 0)
    return bool(queried and setting.dwFlags & 1)


def prefer_dark_menus() -> None:
    """Keep the native menu and let Windows draw its dark palette."""
    # Ordinal 135 had a different signature before Windows 10 1903.
    if sys.getwindowsversion().build < 18362 or high_contrast_enabled():
        return
    try:
        theme = ctypes.WinDLL("uxtheme")
        set_preferred_app_mode = theme[135]
        flush_menu_themes = theme[136]
        set_preferred_app_mode.argtypes = [ctypes.c_int]
        set_preferred_app_mode.restype = ctypes.c_int
        flush_menu_themes.argtypes = []
        flush_menu_themes.restype = None
        set_preferred_app_mode(2)  # PreferredAppMode::ForceDark, scoped to this process.
        flush_menu_themes()
    except (OSError, AttributeError):
        return


def darken_window_frame(hwnd: int) -> None:
    """Use the dark title bar where the Desktop Window Manager supports it."""
    set_attribute = ctypes.windll.dwmapi.DwmSetWindowAttribute
    set_attribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    set_attribute.restype = ctypes.c_long
    enabled = wintypes.BOOL(True)
    # DWMWA_USE_IMMERSIVE_DARK_MODE moved from 19 to 20 in Windows 10.
    if set_attribute(hwnd, 20, ctypes.byref(enabled), ctypes.sizeof(enabled)) != 0:
        set_attribute(hwnd, 19, ctypes.byref(enabled), ctypes.sizeof(enabled))
