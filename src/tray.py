"""
tray.py — Lightweight Windows system tray icon & menu using `pystray` + `Pillow`.

Runs detached on its own daemon thread so `tkinter`'s mainloop stays safely on
the main thread. Gives one-click control over:
- Pausing/resuming the floating quick-search button
- Manually unloading the model from RTX 4070 Super VRAM anytime
- Toggling Eco-GPU vs CPU-only (0 MB VRAM) mode
- Opening `data/config.json` (user settings & app exclusions)
- Clearing the SQLite definition cache
- Exiting cleanly
"""

import threading
from typing import Callable
from PIL import Image, ImageDraw
import pystray

from scripts.download_llm import MODEL_PRESETS, SETUP_MODEL_PRESETS

from . import __version__
from .windows_theme import prefer_dark_menus


def _format_bytes(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    value = float(size)
    for unit in ("KiB", "MiB"):
        value /= 1024
        if value < 1024:
            return f"{value:.1f} {unit}"
    return f"{value / 1024:.1f} GiB"


def _create_tray_image(
    paused: bool = False, instant_explain: bool = False
) -> Image.Image:
    """
    Draw a crisp 64x64 rounded badge icon in memory using Pillow.
    Blue = active, muted slate = paused, gold badge dot = Instant Explain Mode.
    No external `.ico` file required.
    """
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    bg_color = (82, 82, 91, 255) if paused else (37, 99, 235, 255)
    draw.rounded_rectangle((4, 4, size - 4, size - 4), radius=14, fill=bg_color)

    # Simple crisp magnifying-glass / "Q" emblem in white
    ring_box = (16, 14, 44, 42)
    draw.ellipse(ring_box, outline=(255, 255, 255, 255), width=5)
    draw.line((39, 37, 50, 48), fill=(255, 255, 255, 255), width=6)

    if instant_explain and not paused:
        draw.ellipse((44, 8, 56, 20), fill=(251, 191, 36, 255))

    return img


class TrayController:
    """Manages the Windows notification-area (system tray) icon."""

    def __init__(
        self,
        is_auto_float_enabled: Callable[[], bool],
        on_select_float_button: Callable[[], None],
        on_select_instant_explain: Callable[[], None],
        on_select_paused: Callable[[], None],
        is_gpu_mode: Callable[[], bool],
        on_toggle_gpu_mode: Callable[[], None],
        get_model_name: Callable[[], str],
        is_model_loaded: Callable[[], bool],
        on_unload_vram: Callable[[], None],
        get_cache_size: Callable[[], int],
        get_cache_count: Callable[[], int],
        on_clear_cache: Callable[[], None],
        on_open_settings: Callable[[], None],
        on_exit: Callable[[], None],
        can_use_gpu: Callable[[], bool] | None = None,
        is_autostart_enabled: Callable[[], bool] | None = None,
        on_toggle_autostart: Callable[[], None] | None = None,
        is_instant_explain_enabled: Callable[[], bool] | None = None,
        on_select_model: Callable[[str], None] | None = None,
        get_model_switch_status: Callable[[], str | None] | None = None,
        on_open_saved_terms: Callable[[], None] | None = None,
    ) -> None:
        self._is_auto_float_enabled = is_auto_float_enabled
        self._on_select_float_button = on_select_float_button
        self._on_select_instant_explain = on_select_instant_explain
        self._on_select_paused = on_select_paused
        self._is_gpu_mode = is_gpu_mode
        self._on_toggle_gpu_mode = on_toggle_gpu_mode
        self._get_model_name = get_model_name
        self._is_model_loaded = is_model_loaded
        self._on_unload_vram = on_unload_vram
        self._get_cache_size = get_cache_size
        self._get_cache_count = get_cache_count
        self._on_clear_cache = on_clear_cache
        self._on_open_settings = on_open_settings
        self._on_exit = on_exit
        self._can_use_gpu = can_use_gpu or (lambda: True)
        self._is_autostart_enabled = is_autostart_enabled or (lambda: False)
        self._on_toggle_autostart = on_toggle_autostart
        self._is_instant_explain_enabled = is_instant_explain_enabled or (lambda: False)
        self._on_select_model = on_select_model
        self._get_model_switch_status = get_model_switch_status or (lambda: None)
        self._on_open_saved_terms = on_open_saved_terms

        self._icon: pystray.Icon | None = None
        self._ready_event = threading.Event()
        self._stopped_event = threading.Event()

    def start(self) -> None:
        """Create and show the tray icon using pystray's detached Win32 thread."""
        if self._icon is not None:
            return

        prefer_dark_menus()
        menu = pystray.Menu(
            pystray.MenuItem(
                self._status_header_label,
                None,
                enabled=False,
            ),
            pystray.MenuItem(self._configured_model_label, None, enabled=False),
            pystray.MenuItem(
                lambda _item: self._get_model_switch_status() or "Switch Model",
                pystray.Menu(*(self._model_choice(key) for key in SETUP_MODEL_PRESETS)),
                enabled=lambda _item: self._on_select_model is not None
                and self._get_model_switch_status() is None,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                'Show "Explain" Button on Select',
                self._handle_select_float_button,
                checked=lambda _item: self._is_auto_float_enabled()
                and not self._is_instant_explain_enabled(),
                radio=True,
            ),
            pystray.MenuItem(
                'Instant Explain Mode (Skips "Explain" Button)',
                self._handle_select_instant_explain,
                checked=lambda _item: self._is_auto_float_enabled()
                and self._is_instant_explain_enabled(),
                radio=True,
            ),
            pystray.MenuItem(
                "Only hotkey opens the explain window",
                self._handle_select_paused,
                checked=lambda _item: not self._is_auto_float_enabled(),
                radio=True,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                lambda _item: (
                    "Use Eco-GPU (NVIDIA VRAM)"
                    if self._can_use_gpu()
                    else "GPU Unavailable (CPU Mode)"
                ),
                self._handle_toggle_gpu,
                checked=lambda _item: self._can_use_gpu() and self._is_gpu_mode(),
                enabled=lambda _item: self._can_use_gpu(),
            ),
            pystray.MenuItem(
                lambda _item: (
                    "Unload Model from RAM/VRAM Now"
                    if self._is_model_loaded()
                    else "Model Unloaded (0 MB VRAM)"
                ),
                self._handle_unload_vram,
                enabled=lambda _item: self._is_model_loaded(),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Saved Terms", self._handle_open_saved_terms,
                enabled=lambda _item: self._on_open_saved_terms is not None,
            ),
            pystray.MenuItem(
                lambda _item: f"Clear Cache ({_format_bytes(self._get_cache_size())})",
                self._handle_clear_cache,
                enabled=lambda _item: self._get_cache_count() > 0,
            ),
            pystray.MenuItem(
                "Start on Windows Boot",
                self._handle_toggle_autostart,
                checked=lambda _item: self._is_autostart_enabled(),
                enabled=lambda _item: self._on_toggle_autostart is not None,
            ),
            pystray.MenuItem(
                "Open User Settings (restart after edits)",
                self._handle_open_settings,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(f"Version {__version__}", None, enabled=False),
            pystray.MenuItem("Exit", self._handle_exit),
        )

        self._ready_event.clear()
        self._stopped_event.clear()
        paused = not self._is_auto_float_enabled()
        instant = self._is_auto_float_enabled() and self._is_instant_explain_enabled()
        self._icon = pystray.Icon(
            name="QuickMeaningFinder",
            icon=_create_tray_image(paused=paused, instant_explain=instant),
            title="Quick Meaning Finder",
            menu=menu,
        )
        self._icon.run_detached(setup=self._on_icon_setup)

    def _model_choice(self, key: str) -> pystray.MenuItem:
        preset = MODEL_PRESETS[key]

        def select(_icon, _item) -> None:
            if self._on_select_model is not None:
                self._on_select_model(key)

        return pystray.MenuItem(
            preset["name"],
            select,
            checked=lambda _item: preset["filename"].casefold()
            == self._get_model_name().casefold(),
            radio=True,
        )

    def _configured_model_label(self, _item) -> str:
        name = self._get_model_name().replace("&", "&&")  # Escape Win32 menu mnemonics.
        return f"Configured model: {name}"

    def _on_icon_setup(self, icon: pystray.Icon) -> None:
        """Called by pystray once the Win32 notification icon handle is registered."""
        icon.visible = True
        self._ready_event.set()

    def notify(self, message: str, title: str = "Quick Meaning Finder") -> None:
        """Show a non-blocking Windows tray toast notification safely."""

        def _send() -> None:
            if not self._ready_event.wait(timeout=5.0):
                return
            if self._stopped_event.is_set():
                return
            icon = self._icon
            if icon is None:
                return
            try:
                icon.notify(message, title=title)
            except Exception:
                pass

        threading.Thread(target=_send, name="TrayNotify", daemon=True).start()

    def refresh(self) -> None:
        """Update tray icon badge and dynamic menu labels/checkmarks."""
        if self._icon is None:
            return
        try:
            paused = not self._is_auto_float_enabled()
            instant = (
                self._is_auto_float_enabled() and self._is_instant_explain_enabled()
            )
            self._icon.icon = _create_tray_image(paused=paused, instant_explain=instant)
            self._icon.update_menu()
        except Exception:
            pass

    def _status_header_label(self, _item) -> str:
        if not self._is_auto_float_enabled():
            return "Quick Meaning Finder : Paused (Hotkey Only)"
        if self._is_instant_explain_enabled():
            return "Quick Meaning Finder : Instant Explain ON"
        return "Quick Meaning Finder : Floating Button Active"

    def stop(self) -> None:
        """Remove the tray icon cleanly on shutdown."""
        self._stopped_event.set()
        self._ready_event.set()
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:
                pass
            self._icon = None

    def _handle_select_float_button(self, _icon, _item) -> None:
        self._on_select_float_button()
        self.refresh()

    def _handle_select_instant_explain(self, _icon, _item) -> None:
        self._on_select_instant_explain()
        self.refresh()

    def _handle_select_paused(self, _icon, _item) -> None:
        self._on_select_paused()
        self.refresh()

    def _handle_toggle_gpu(self, _icon, _item) -> None:
        self._on_toggle_gpu_mode()
        self.refresh()

    def _handle_unload_vram(self, _icon, _item) -> None:
        self._on_unload_vram()
        self.refresh()

    def _handle_clear_cache(self, _icon, _item) -> None:
        self._on_clear_cache()

    def _handle_open_saved_terms(self, _icon, _item) -> None:
        if self._on_open_saved_terms is not None:
            self._on_open_saved_terms()
        self.refresh()

    def _handle_open_settings(self, _icon, _item) -> None:
        self._on_open_settings()

    def _handle_toggle_autostart(self, _icon, _item) -> None:
        if self._on_toggle_autostart is not None:
            self._on_toggle_autostart()
        self.refresh()

    def _handle_exit(self, _icon, _item) -> None:
        self._on_exit()
