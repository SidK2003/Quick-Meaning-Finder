"""
tray.py — Lightweight Windows system tray icon & menu using `pystray` + `Pillow`.

Runs detached on its own daemon thread so `tkinter`'s mainloop stays safely on
the main thread. Gives one-click control over:
- Pausing/resuming the floating quick-search button
- Manually unloading the model from memory anytime
- Toggling GPU vs CPU-only (0 MB VRAM) mode
- Opening `data/config.json` (user settings & app exclusions)
- Clearing the SQLite definition cache
- Exiting cleanly
"""

from collections import Counter
from pathlib import Path
import threading
from typing import Callable, Iterator
from PIL import Image, ImageDraw, ImageOps
import pystray

from scripts.download_llm import MODEL_PRESETS

from . import __version__
from .app_icon import load_app_icon
from .config import MODELS_DIR, is_gguf
from .gpu_check import GPU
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
    """Show the app icon with a visual cue for the current lookup mode."""
    icon = load_app_icon().resize((64, 64), Image.Resampling.LANCZOS)
    if paused:
        muted_icon = ImageOps.grayscale(icon).convert("RGBA")
        muted_icon.putalpha(icon.getchannel("A"))
        return muted_icon
    if instant_explain:
        ImageDraw.Draw(icon).ellipse((48, 4, 61, 17), fill="#FBBF24", outline="#202326", width=2)
    return icon


class _TrayIcon(pystray.Icon):
    def _on_notify(self, wparam, lparam):
        # Win32 caches the native menu. Refresh paths when the user right-clicks
        # so moving a file or connecting a drive needs no app restart.
        if lparam == 0x0205:  # WM_RBUTTONUP
            self.update_menu()
        return super()._on_notify(wparam, lparam)


class TrayController:
    """Manages the Windows notification-area (system tray) icon."""

    def __init__(
        self,
        is_auto_float_enabled: Callable[[], bool],
        on_select_float_button: Callable[[], None],
        on_select_instant_explain: Callable[[], None],
        on_select_paused: Callable[[], None],
        get_gpus: Callable[[], list[GPU]],
        get_selected_gpu: Callable[[], GPU | None],
        on_select_mode: Callable[[GPU | None], None],
        get_model_path: Callable[[], Path],
        is_model_loaded: Callable[[], bool],
        on_unload_vram: Callable[[], None],
        get_cache_size: Callable[[], int],
        get_cache_count: Callable[[], int],
        on_clear_cache: Callable[[], None],
        on_copy_diagnostics: Callable[[], None],
        on_open_settings: Callable[[], None],
        on_exit: Callable[[], None],
        is_autostart_enabled: Callable[[], bool] | None = None,
        on_toggle_autostart: Callable[[], None] | None = None,
        is_instant_explain_enabled: Callable[[], bool] | None = None,
        on_select_model: Callable[[Path], None] | None = None,
        get_model_switch_status: Callable[[], str | None] | None = None,
        on_open_saved_terms: Callable[[], None] | None = None,
        get_known_models: Callable[[], tuple[Path, ...]] = tuple,
        get_manual_models: Callable[[], tuple[Path, ...]] = tuple,
        on_add_model: Callable[[], None] | None = None,
        ai_action: Callable[[], str | None] = lambda: None,
        ai_enabled: Callable[[], bool] = lambda: True,
        on_setup_ai: Callable[[], None] | None = None,
        on_disable_ai: Callable[[], None] | None = None,
        get_language: Callable[[], str] = lambda: "English",
        on_language: Callable[[], None] | None = None,
        on_check_updates: Callable[[], None] | None = None,
    ) -> None:
        self._is_auto_float_enabled = is_auto_float_enabled
        self._on_select_float_button = on_select_float_button
        self._on_select_instant_explain = on_select_instant_explain
        self._on_select_paused = on_select_paused
        self._get_language = get_language
        self._on_language = on_language
        self._on_check_updates = on_check_updates
        self._get_gpus = get_gpus
        self._get_selected_gpu = get_selected_gpu
        self._on_select_mode = on_select_mode
        self._get_model_path = get_model_path
        self._is_model_loaded = is_model_loaded
        self._on_unload_vram = on_unload_vram
        self._get_cache_size = get_cache_size
        self._get_cache_count = get_cache_count
        self._on_clear_cache = on_clear_cache
        self._on_copy_diagnostics = on_copy_diagnostics
        self._on_open_settings = on_open_settings
        self._on_exit = on_exit
        self._get_known_models = get_known_models
        self._get_manual_models = get_manual_models
        self._on_add_model = on_add_model
        self._ai_action = ai_action
        self._ai_enabled = ai_enabled
        self._on_setup_ai = on_setup_ai
        self._on_disable_ai = on_disable_ai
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
            pystray.MenuItem(
                self._configured_model_label, None, enabled=False, visible=lambda _item: self._ai_enabled(),
            ),
            pystray.MenuItem(
                lambda _item: "Locate model" if self._ai_action() == "Locate model" else "Setup AI",
                lambda: self._on_setup_ai(),
                enabled=lambda _item: self._get_model_switch_status() is None,
                visible=lambda _item: self._on_setup_ai is not None,
            ),
            pystray.MenuItem(
                lambda _item: f"Explanation Language ({self._get_language()})...",
                self._on_language,
            ),
            pystray.MenuItem(
                lambda _item: self._get_model_switch_status() or "Change AI Model",
                pystray.Menu(self._model_items),
                enabled=lambda _item: self._on_select_model is not None
                and self._get_model_switch_status() is None,
            ),
            pystray.MenuItem(
                "Disable AI", lambda: self._on_disable_ai(),
                visible=lambda _item: self._on_disable_ai is not None and self._ai_enabled(),
                enabled=lambda _item: self._get_model_switch_status() is None,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                'Show Explain Button on Text Selection',
                self._handle_select_float_button,
                checked=lambda _item: self._is_auto_float_enabled()
                and not self._is_instant_explain_enabled(),
                radio=True,
            ),
            pystray.MenuItem(
                'Explain Automatically on Text Selection',
                self._handle_select_instant_explain,
                checked=lambda _item: self._is_auto_float_enabled()
                and self._is_instant_explain_enabled(),
                radio=True,
            ),
            pystray.MenuItem(
                "Explain Using Keyboard Shortcut Only",
                self._handle_select_paused,
                checked=lambda _item: not self._is_auto_float_enabled(),
                radio=True,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "AI Processing Mode (CPU/GPU)", pystray.Menu(self._mode_items),
                visible=lambda _item: self._ai_action() is None,
                enabled=lambda _item: self._get_model_switch_status() is None,
            ),
            pystray.MenuItem(
                lambda _item: (
                    "Unload Model Now"
                    if self._is_model_loaded()
                    else "Model Unloaded"
                ),
                self._handle_unload_vram,
                visible=lambda _item: self._ai_action() is None,
                enabled=lambda _item: self._is_model_loaded(),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Saved Words && Explanations", self._handle_open_saved_terms,
                enabled=lambda _item: self._on_open_saved_terms is not None,
            ),
            pystray.MenuItem(
                lambda _item: f"Clear Cache ({_format_bytes(self._get_cache_size())})",
                self._handle_clear_cache,
                enabled=lambda _item: self._get_cache_count() > 0,
            ),
            pystray.MenuItem(
                "Start with Windows",
                self._handle_toggle_autostart,
                checked=lambda _item: self._is_autostart_enabled(),
                enabled=lambda _item: self._on_toggle_autostart is not None,
            ),
            pystray.MenuItem(
                "Advanced Settings (Restart Required)",
                self._handle_open_settings,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Check for Updates...", self._on_check_updates),
            pystray.MenuItem("Copy Diagnostics", self._on_copy_diagnostics),
            pystray.MenuItem(f"Version {__version__}", None, enabled=False),
            pystray.MenuItem("Exit", self._handle_exit),
        )

        self._ready_event.clear()
        self._stopped_event.clear()
        paused = not self._is_auto_float_enabled()
        instant = self._is_auto_float_enabled() and self._is_instant_explain_enabled()
        self._icon = _TrayIcon(
            name="QuickMeaningFinder",
            icon=_create_tray_image(paused=paused, instant_explain=instant),
            title="Quick Meaning Finder",
            menu=menu,
        )
        self._icon.run_detached(setup=self._on_icon_setup)

    def _model_items(self) -> Iterator[pystray.MenuItem]:
        paths = set(self._get_known_models())
        if self._ai_enabled() and self._get_model_path().is_file():
            paths.add(self._get_model_path())
        paths.update(path for path in MODELS_DIR.glob("*.gguf") if is_gguf(path))
        names = Counter(path.name.casefold() for path in paths)
        presets = {MODELS_DIR / item["filename"]: item["name"] for item in MODEL_PRESETS.values()}
        for path in sorted(paths, key=lambda item: (item.name.casefold(), str(item))):
            label = presets.get(path, path.name)
            if path in self._get_manual_models():
                label += " (manually added)"
            if names[path.name.casefold()] > 1:
                label += f" · {path.parent}"
            if not path.is_file():
                label = f"Locate {label}…"
            yield self._model_choice(path, label.replace("&", "&&"))
        if self._on_add_model:
            yield pystray.Menu.SEPARATOR
            yield pystray.MenuItem("Add Model…", self._on_add_model)

    def _model_choice(self, path: Path, label: str) -> pystray.MenuItem:
        def select(_icon, _item) -> None:
            if self._on_select_model is not None:
                self._on_select_model(path)

        return pystray.MenuItem(
            label, select,
            checked=lambda _item: self._ai_enabled() and path == self._get_model_path() and path.is_file(),
            radio=True,
        )

    def _configured_model_label(self, _item) -> str:
        name = self._get_model_path().name.replace("&", "&&")  # Escape Win32 menu mnemonics.
        return f"AI Model: {name}"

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

    def _mode_items(self) -> Iterator[pystray.MenuItem]:
        devices = self._get_gpus()
        names = Counter(gpu.name for gpu in devices)
        for gpu in devices:
            label = "GPU - " + gpu.name.replace("&", "&&")
            if names[gpu.name] > 1:
                label += f" ({gpu.device})"
            yield self._mode_choice(gpu, label)
        yield self._mode_choice(None, "CPU")
        if not devices:
            yield pystray.MenuItem("GPU unavailable", None, enabled=False)

    def _mode_choice(self, gpu: GPU | None, label: str) -> pystray.MenuItem:
        return pystray.MenuItem(
            label, lambda: self._on_select_mode(gpu),
            checked=lambda _item: self._get_selected_gpu() == gpu, radio=True,
        )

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
