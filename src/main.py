"""
main.py — Entry point for TxtSense (Phase 3).

Run this file via:
    .\\.venv\\Scripts\\python.exe -m src.main

Phase 3 adds daily-driver polish:
- Local SQLite definition cache (`data/cache.db`) for < 5 ms repeat lookups
  (without waking llama-server or using VRAM on cache hits!)
- Windows system tray icon with Pause/Resume, Manual Unload VRAM, CPU vs GPU
  toggle, Cache Clear, Settings opener, and clean Exit
- Single-instance lock (`Local\\QuickMeaningFinder_SingleInstance`)
- Offline dictionary lookup and a Retry with AI button for a fresh explanation
"""

# ==============================================================================
# USER SETTINGS — Customize these directly here!
# (Note: If you open Settings from the system tray to create `data/config.json`,
# values in `data/config.json` take priority and persist across restarts.)
# ==============================================================================
IDLE_UNLOAD_SECONDS = 240  # Unload after 240 seconds of inactivity (0 = stay loaded)
HOTKEY = "Ctrl+Shift+Space"  # Manual shortcut to explain highlighted text anytime
AUTO_FLOAT_BUTTON = (
    True  # Show the floating "Explain" button automatically after highlighting text
)
INSTANT_EXPLAIN_MODE = (
    False  # Skip the "Explain" button and open explanations directly on selection
)
FLOAT_BUTTON_TIMEOUT_MS = (
    3500  # Auto-hide the floating button after 3.5 seconds if ignored
)
REQUIRE_IBEAM_CURSOR = (
    True  # Only trigger auto-button when cursor looks like text selection (IDC_IBEAM)
)
CACHE_ENABLED = True  # Cache valid answers in data/cache.db for < 5 ms repeat lookups
GPU_LAYERS = 99  # 99 = GPU acceleration, 0 = CPU-only (0 MB VRAM)
CONTEXT_SIZE = 4096
MODEL_PATH = "models/Qwen3.5-2B-Q4_K_M.gguf"
# ==============================================================================

import argparse
import atexit
import ctypes
from dataclasses import replace
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
from typing import Callable

from scripts.download_llm import MODEL_PRESETS

from .branding import APP_NAME, LEGACY_NAME
from .ai_setup import prepare_ai, select_engine
from .autostart import is_autostart_enabled, set_autostart
from .cache_db import DefinitionCache
from .capture import (
    SelectionRequest, capture_selected_text, get_cursor_pos, is_meaningful_selection,
    selection_request, wait_for_copy_cleanup,
)
from .config import (
    APP_ROOT,
    AppConfig,
    ai_preferences,
    DATA_DIR,
    IS_FROZEN,
    MODELS_DIR,
    REGISTERED_INSTALL_FOLDER,
    USER_CONFIG_FILE,
    load_config,
    save_user_config,
    update_user_config,
)
from .dictionary import lookup_definition
from . import diagnostics
from .gpu_check import GPU, detect_gpus, engine_backend, list_devices, match_gpu, preferred_gpu
from .languages import language_name
from .language_ui import choose_language
from .hotkey import GlobalHotkeyListener, parse_hotkey
from .llm_client import (
    prompt_key, FollowUpHistory, LlamaClient, ReplyTruncated, SelectionTooLong, app_status_reply,
)
from .llm_server import LlamaServerManager
from .mouse_hook import MouseSelectionMonitor
from .popup_ui import MeaningPopupManager
from .saved_terms import SavedTermsStore
from .single_instance import ShutdownSignal, SingleInstanceLock
from .tray import TrayController


class QuickMeaningApp:
    """Connects capture hooks, SQLite cache, local LLM server, popup UI, and tray."""

    def __init__(self, enable_tray: bool = True, notify_on_start: bool = True) -> None:
        self.config = load_config(
            defaults={
                "idle_unload_seconds": IDLE_UNLOAD_SECONDS,
                "hotkey": HOTKEY,
                "auto_float_button": AUTO_FLOAT_BUTTON,
                "instant_explain_mode": INSTANT_EXPLAIN_MODE,
                "float_button_timeout_ms": FLOAT_BUTTON_TIMEOUT_MS,
                "require_ibeam_cursor": REQUIRE_IBEAM_CURSOR,
                "cache_enabled": CACHE_ENABLED,
                "gpu_layers": GPU_LAYERS,
                "context_size": CONTEXT_SIZE,
                "model_path": MODEL_PATH,
            }
        )
        self._enable_tray = enable_tray
        self._notify_on_start = notify_on_start
        self._auto_float_enabled = self.config.auto_float_button
        self._instant_explain_enabled = self.config.instant_explain_mode

        self._gpus = detect_gpus() if self.config.ai_enabled else []
        self._gpu_fallback_notice: str | None = None
        if self.config.ai_enabled:
            self._restore_processing_mode()

        self.cache = (
            DefinitionCache(self.config.cache_path)
            if self.config.cache_enabled
            else None
        )
        self.tray: TrayController | None = None
        self.server = LlamaServerManager(
            self.config,
            on_state_change=self._refresh_tray,
            on_idle_unload=self._on_idle_unload,
        )
        self.client = LlamaClient(self.config)

        self._stream_lock = threading.Lock()
        self._capture_lock = threading.Lock()
        self._capture_request: SelectionRequest | None = None
        self._request_counter = 0
        self._requests: dict[int, threading.Event] = {}
        self._generation_lock = threading.Lock()
        self._shutdown_lock = threading.Lock()
        self._model_lock = threading.Lock()
        self._is_shutting_down = False
        self._model_switch_status: str | None = None
        self._switch_cancel = threading.Event()

        self.popup = MeaningPopupManager(
            on_close_request=self._cancel_card,
            on_float_click=self._on_float_button_clicked,
            on_retry_request=self._handle_retry_request,
            on_setup_ai=self._request_ai_setup,
            ai_action=self._ai_action,
            ai_miss_message=self._ai_miss_message,
            on_follow_up=self._handle_follow_up,
            saved_terms=SavedTermsStore(DATA_DIR / "saved_terms.db"),
            float_timeout_ms=self.config.float_button_timeout_ms,
        )
        self.hotkey_listener = GlobalHotkeyListener(
            hotkey_str=self.config.hotkey,
            callback=self._on_hotkey_triggered,
            on_key_down=self.popup.post_dismiss_on_key,
            ask_hotkey=self._ask_shortcut(),
            additional_hotkey=self._selection_shortcut(),
        )
        self.mouse_monitor = MouseSelectionMonitor(
            on_selection_candidate=self._on_selection_candidate,
            on_dismiss=self._dismiss_capture,
            on_button_down=self.popup.post_dismiss_on_input,
            is_selection_enabled=lambda: self._auto_float_enabled,
            require_ibeam=self.config.require_ibeam_cursor,
        )

        if self._enable_tray:
            self.tray = TrayController(
                is_auto_float_enabled=lambda: self._auto_float_enabled,
                on_select_float_button=lambda: self._set_selection_mode("float_button"),
                on_select_instant_explain=lambda: self._set_selection_mode("instant"),
                on_select_paused=lambda: self._set_selection_mode("paused"),
                get_gpus=lambda: self._gpus,
                get_selected_gpu=self._selected_gpu,
                on_select_mode=self._switch_mode,
                get_model_path=lambda: self.config.model_path,
                get_known_models=lambda: self.config.known_models,
                get_manual_models=lambda: self.config.manual_models,
                on_add_model=lambda: self._request_ai_setup(add_model=True),
                is_model_loaded=self.server.is_running,
                on_unload_vram=lambda: self.server.unload("tray manual unload"),
                get_cache_size=lambda: self.cache.size_bytes() if self.cache else 0,
                get_cache_count=lambda: self.cache.count() if self.cache else 0,
                on_clear_cache=self._clear_cache,
                on_open_settings=self._open_user_settings,
                on_exit=self.shutdown,
                get_language=lambda: language_name(self.config.explanation_language),
                on_language=lambda: self.popup.post_callback(self._choose_language),
                on_check_updates=self._check_updates,
                ai_action=self._ai_action,
                ai_enabled=lambda: self.config.ai_enabled,
                on_setup_ai=self._request_ai_setup,
                on_disable_ai=self._disable_ai,
                is_autostart_enabled=is_autostart_enabled,
                on_toggle_autostart=self._toggle_autostart,
                is_instant_explain_enabled=lambda: self._instant_explain_enabled,
                on_select_model=self._switch_model,
                get_model_switch_status=lambda: self._model_switch_status,
                on_open_saved_terms=self.popup.post_open_saved_terms,
            )

    def start(self, test_term: str | None = None) -> None:
        """Start watchdog, hotkey/mouse hooks, tray icon, and enter UI loop."""
        self.server.start_watchdog()
        hotkey_active = True
        try:
            self.hotkey_listener.start()
        except RuntimeError as err:
            hotkey_active = False
            print(f"[warning] {err} Auto floating button will still run normally.")
        self.mouse_monitor.start()
        if self.tray is not None:
            self.tray.start()

        print("=" * 64)
        print(f"{APP_NAME} — Running")
        print(
            f"  Auto Selection    : {'ON' if self._auto_float_enabled else 'PAUSED'} "
            f"(IBEAM filter={'ON' if self.config.require_ibeam_cursor else 'OFF'})"
        )
        print(
            f"  Instant Explain    : {'ON (direct popup)' if self._instant_explain_enabled else 'OFF (manual lookup)'}"
        )
        print(
            f"  Manual Hotkey     : {self.config.hotkey if hotkey_active else 'DISABLED (conflict)'}"
        )
        print(
            f"  SQLite Cache      : {'ON' if self.cache else 'OFF'} "
            f"({self.cache.count() if self.cache else 0} saved)"
        )
        print(f"  Model             : {self.config.model_path.name}")
        if self._gpu_fallback_notice:
            print(f"  Compute Mode      : CPU-only ({self._gpu_fallback_notice})")
        elif self.config.gpu_layers > 0:
            gpu_label = self.config.gpu_name
            print(
                f"  Compute Mode      : GPU ({gpu_label}, ngl={self.config.gpu_layers})"
            )
        else:
            print("  Compute Mode      : CPU-only (0 MB VRAM)")
        print(f"  Idle VRAM Unload  : {self.config.idle_unload_seconds}s")
        print(f"  Windows Auto-Start: {'ON' if is_autostart_enabled() else 'OFF'}")
        print("  System Tray       : Right-click tray icon for controls & exit.")
        print("=" * 64)

        if (
            self.tray is not None
            and self.config.tray_notifications
            and self._notify_on_start
        ):
            self.tray.notify(self._build_startup_notification())

        if test_term:
            x, y = get_cursor_pos()
            self._start_lookup(test_term, x, y)

        try:
            self.popup.run_mainloop()
        finally:
            self.shutdown()

    def shutdown(self) -> None:
        """Cleanly stop tray, hooks, streams, SQLite cache, and llama-server."""
        with self._shutdown_lock:
            if self._is_shutting_down:
                return
            self._is_shutting_down = True
            self._switch_cancel.set()

        self._dismiss_capture()
        self._cancel_active_stream()
        self.mouse_monitor.stop()
        self.hotkey_listener.stop()
        if not wait_for_copy_cleanup():
            print("[capture] Timed out waiting for clipboard cleanup during shutdown.")
        if self.tray is not None:
            self.tray.stop()
        self.server.shutdown()
        if self.cache is not None:
            self.cache.close()
        self.popup.stop()

    # -----------------------------------------------------------------------
    # Tray actions
    # -----------------------------------------------------------------------
    def _choose_language(self) -> None:
        def save(code: str) -> None:
            with self._model_lock:
                update_user_config({"explanation_language": code})
                self.config.explanation_language = code
            self._refresh_tray()

        choose_language(self.popup.root, self.config.explanation_language, save)

    def _check_updates(self) -> None:
        from .updates import check_updates

        threading.Thread(target=check_updates, args=(self.popup,), daemon=True).start()

    def _build_startup_notification(self) -> str:
        """Build a clear first-launch / startup tray toast message."""
        toggle = self.config.selection_toggle_hotkey
        if toggle and not self.hotkey_listener.additional_registered:
            return f"{toggle} is unavailable. Switch modes in the tray or change selection_toggle_hotkey in Advanced Settings."
        if not self.config.ai_enabled:
            return f"Dictionary ready ({self.config.hotkey}). Set up AI anytime from the tray."
        if self._ai_action():
            return "Dictionary ready. Open Setup AI from the tray to restore local AI."
        if self._gpu_fallback_notice:
            return (
                f"{self._gpu_fallback_notice}. "
                f"Ready in system tray ({self.config.hotkey})."
            )
        if self.config.gpu_layers > 0:
            gpu_label = self.config.gpu_name
            if self.config.idle_unload_seconds > 0:
                return (
                    f"GPU - {gpu_label}. The model unloads after "
                    f"{self.config.idle_unload_seconds} seconds of inactivity."
                )
            return f"Ready in system tray — GPU selected ({gpu_label})."
        return f"Ready in system tray — running in CPU mode ({self.config.hotkey})."

    def _on_idle_unload(self, idle_elapsed: float) -> None:
        if self.tray is not None and self.config.tray_notifications:
            target = "GPU VRAM" if self.config.gpu_layers > 0 else "memory"
            self.tray.notify(
                f"Model unloaded after {int(idle_elapsed)}s idle to free {target}."
            )

    def _refresh_tray(self) -> None:
        if self.tray is not None:
            self.tray.refresh()

    def _set_selection_mode(self, mode: str) -> None:
        """Switch between 'float_button', 'instant', and 'paused' selection modes."""
        if mode == "float_button":
            self._auto_float_enabled = True
            self._instant_explain_enabled = False
            print("[tray] Selection mode: Show buttons on text selection.")
            if self.tray is not None and self.config.tray_notifications:
                self.tray.notify("Selection buttons on. Highlight text to see them.")
        elif mode == "instant":
            self._auto_float_enabled = True
            self._instant_explain_enabled = True
            print("[tray] Selection mode: Instant Explain ON (direct popup).")
            if self.tray is not None and self.config.tray_notifications:
                self.tray.notify(
                    "Instant Explain Mode ON — selecting text opens explanations directly."
                )
        elif mode == "paused":
            self._auto_float_enabled = False
            self._instant_explain_enabled = False
            print(
                f"[tray] Selection mode: Paused (hotkey {self.config.hotkey} still active)."
            )
            if self.tray is not None and self.config.tray_notifications:
                self.tray.notify(
                    f"Keyboard shortcuts only. Press {self.config.hotkey} to explain selected text."
                )
        else:
            return

        self._dismiss_capture()
        self.config.auto_float_button = self._auto_float_enabled
        self.config.instant_explain_mode = self._instant_explain_enabled
        if USER_CONFIG_FILE.exists():
            with self._model_lock:
                update_user_config({"auto_float_button": self._auto_float_enabled,
                                    "instant_explain_mode": self._instant_explain_enabled})

    def _selection_shortcut(self) -> tuple[str, Callable[[], None]] | None:
        key = self.config.selection_toggle_hotkey
        if not key:
            return None
        try:
            toggle = parse_hotkey(key)
        except ValueError as error:
            print(f"[warning] {error}")
            return None
        # Reserve custom lookup shortcuts even when Ask is temporarily disabled.
        for binding in (self.config.hotkey, self.config.ask_hotkey):
            try:
                if toggle == parse_hotkey(binding):
                    print(f"[warning] Selection toggle '{key}' conflicts with a lookup shortcut.")
                    return None
            except ValueError:
                continue
        return key, self._toggle_selection_buttons

    def _toggle_selection_buttons(self) -> None:
        # Either mouse mode pauses immediately. Resume with buttons, never Instant Explain.
        self._set_selection_mode("paused" if self._auto_float_enabled else "float_button")
        self._refresh_tray()

    def _ai_action(self) -> str | None:
        """Return the recovery action for the popup and tray, or None when ready."""
        if not self.config.ai_enabled:
            return "Set up AI"
        if not self.config.model_path.is_file():
            return "Locate model"
        if not self.config.server_exe.is_file():
            return "Set up AI"
        return None

    def _ai_miss_message(self, language: str = "en") -> str:
        if self.config.ai_enabled:
            if not self.config.model_path.is_file():
                return "Model missing. Locate the file or choose another model."
            return "The AI engine is missing. Open setup to restore it."
        if language != "en":
            return "Enable local AI for other explanation languages. The offline dictionary is English only."
        message = "No dictionary entry found."
        with self._model_lock:
            if not self.config.ai_hint_seen:
                self.config.ai_hint_seen = True
                message += "\n\nSet up AI to explain unfamiliar words and sentences."
                try:
                    update_user_config({"ai_hint_seen": True})
                except (OSError, ValueError) as error:
                    print(f"Could not save AI hint preference: {error}")
        return message

    def _request_ai_setup(
        self, *, enable_gpu: GPU | None = None, add_model: bool = False, locate: Path | None = None,
    ) -> None:
        with self._shutdown_lock:
            if self._is_shutting_down or self._model_switch_status is not None:
                return
            self._model_switch_status = "Setting up AI…"
        self._refresh_tray()
        self.popup.post_setup_ai(lambda: self._open_ai_setup(enable_gpu, add_model, locate))

    def _open_ai_setup(self, enable_gpu: GPU | None, add_model: bool, locate: Path | None) -> None:
        from .first_run import run_first_setup

        try:
            self._dismiss_capture()
            self.server.unload("AI setup")
            run_first_setup(
                replace(self.config), parent=self.popup.root, apply_ai=self._apply_ai,
                enable_gpu=enable_gpu, add_model=add_model, locate=locate, devices=self._gpus or None,
            )
        finally:
            self._model_switch_status = None
            self._refresh_tray()

    def _apply_ai(self, candidate: AppConfig) -> None:
        """Commit only AI preferences, preserving tray edits made during setup."""
        with self._model_lock, self._shutdown_lock:
            if self._is_shutting_down:
                return
            self._cancel_active_stream()
            self.popup.post_close_streams(self._request_counter)
            self.server.unload("AI settings changed")
            update_user_config(ai_preferences(candidate))
            self.config.ai_enabled = candidate.ai_enabled
            self.config.model_path = candidate.model_path
            self.config.known_models = candidate.known_models
            self.config.manual_models = candidate.manual_models
            self.config.server_exe = candidate.server_exe
            self.config.gpu_layers = candidate.gpu_layers
            self.config.gpu_name = candidate.gpu_name
            self.config.gpu_device = candidate.gpu_device
            self.server.gpu_verified = False
            self._gpu_fallback_notice = None
            if candidate.ai_enabled and (not self._gpus or (candidate.gpu_layers and self._selected_gpu() is None)):
                self._gpus = detect_gpus()
        self.hotkey_listener.set_ask_hotkey(self._ask_shortcut())
        self._refresh_tray()

    def _disable_ai(self) -> None:
        if self._model_switch_status is None:
            self._apply_ai(replace(self.config, ai_enabled=False, gpu_layers=0))

    def _restore_processing_mode(self) -> None:
        server = self.config.server_exe
        if not self.config.gpu_layers:
            if engine_backend(server) != "cpu":
                self._use_cpu_fallback()
            return

        gpu = preferred_gpu(self.config, self._gpus)
        if gpu and server.is_file() and engine_backend(server) == gpu.backend:
            try:
                actual = match_gpu(list_devices(server), gpu.name, gpu.device)
            except (OSError, subprocess.TimeoutExpired):
                actual = None
            if actual:
                self.config.gpu_name, self.config.gpu_device = actual.name, actual.device
                return
        diagnostics.record_failure(self.config, "device")
        self._use_cpu_fallback()

    def _selected_gpu(self) -> GPU | None:
        return preferred_gpu(self.config, self._gpus) if self.config.gpu_layers else None

    def _use_cpu_fallback(self) -> None:
        # A temporary failure must not overwrite the user's saved GPU preference.
        if self.config.gpu_layers:
            self._gpu_fallback_notice = "GPU unavailable. Using CPU for now"
        self.config.gpu_layers = 0
        try:
            cpu = select_engine(self.config, APP_ROOT, None, print)
            self.config.server_exe = cpu.server_exe
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
            print(f"Could not restore CPU engine: {error}")
            self.config.server_exe = APP_ROOT / "runtime" / "llama" / "cpu" / "llama-server.exe"
            self._gpu_fallback_notice = "Open Setup AI to restore the CPU engine"

    def _switch_mode(self, gpu: GPU | None) -> None:
        if self._ai_action() or self._model_switch_status:
            return
        if gpu == self._selected_gpu() and not self._gpu_fallback_notice:
            return
        if gpu and gpu.backend == "cuda":
            runtime = APP_ROOT / "runtime" / "llama"
            if not any((folder / "ggml-cuda.dll").is_file() for folder in (runtime / "cuda", runtime)):
                self._request_ai_setup(enable_gpu=gpu)
                return
        self._start_switch(self.config.model_path, gpu, mode_only=True)

    def _toggle_autostart(self) -> None:
        new_state = not is_autostart_enabled()
        try:
            set_autostart(new_state)
        except OSError as err:
            print(f"[tray] Could not update Windows Auto-Start: {err}")
            if self.tray is not None and self.config.tray_notifications:
                self.tray.notify(f"Could not update Windows Auto-Start: {err}")
            return
        print(f"[tray] Windows Auto-Start {'ENABLED' if new_state else 'DISABLED'}.")
        if self.tray is not None and self.config.tray_notifications:
            if new_state:
                self.tray.notify(
                    "Windows Auto-Start enabled (starts quietly in tray on boot)."
                )
            else:
                self.tray.notify("Windows Auto-Start disabled.")

    def _clear_cache(self) -> None:
        if self.cache is not None:
            removed = self.cache.clear()
            print(f"[cache] Cleared {removed} cached definitions.")

    def _open_user_settings(self) -> None:
        if not USER_CONFIG_FILE.exists():
            with self._model_lock:
                save_user_config(self.config)
        os.startfile(str(USER_CONFIG_FILE))

    def _switch_model(self, model_path: Path) -> None:
        if not model_path.is_file():
            self._request_ai_setup(locate=model_path)
            return
        self._start_switch(model_path, self._selected_gpu(), mode_only=False)

    def _start_switch(self, model_path: Path, gpu: GPU | None, *, mode_only: bool) -> None:
        with self._shutdown_lock:
            if self._is_shutting_down or self._model_switch_status is not None:
                return
            if not mode_only and model_path == self.config.model_path and not self._ai_action():
                return
            self._model_switch_status = "Changing mode…" if mode_only else f"Preparing {model_path.name}…"
        self._refresh_tray()
        threading.Thread(
            target=self._prepare_model_switch, args=(model_path, gpu, mode_only), name="ModelSwitch",
        ).start()

    def _prepare_model_switch(self, model_path: Path, gpu: GPU | None, mode_only: bool) -> None:
        def report(_message: str, *_progress: int) -> None:
            if self._switch_cancel.is_set():
                raise InterruptedError("The app is closing.")

        try:
            if mode_only:
                candidate = select_engine(self.config, APP_ROOT, gpu, report)
            else:
                self._cancel_active_stream()
                self.popup.post_close_streams(self._request_counter)
                self.server.unload("model switch")
                candidate = prepare_ai(
                    self.config, APP_ROOT, "local", model_path, gpu, report, self._switch_cancel,
                )
            self._apply_ai(candidate)
        except Exception as error:
            if not self._is_shutting_down:
                print(f"[model] Could not switch to {model_path}: {error}")
                if self.tray is not None:
                    self.tray.notify("Could not change processing mode. Check Setup AI." if mode_only
                                     else f"Could not load {model_path.name}. Check the file in Setup AI.")
        finally:
            self._model_switch_status = None
            self._refresh_tray()

    # -----------------------------------------------------------------------
    # Lookup, streaming, and cache orchestration
    # -----------------------------------------------------------------------
    def _cancel_card(self, card_id: int) -> None:
        with self._stream_lock:
            event = self._requests.pop(card_id, None)
            if event:
                event.set()

    def _cancel_active_stream(self) -> None:
        with self._stream_lock:
            for event in self._requests.values():
                event.set()
            self._requests.clear()

    def _next_request(self, previous: int | None = None) -> tuple[int, threading.Event]:
        with self._stream_lock:
            if previous is not None:
                event = self._requests.pop(previous, None)
                if event:
                    event.set()
            self._request_counter += 1
            event = threading.Event()
            self._requests[self._request_counter] = event
            return self._request_counter, event

    def _dismiss_capture(self) -> None:
        with self._capture_lock:
            if self._capture_request is not None:
                self._capture_request.cancelled.set()
            self.popup.post_hide_float_button()

    def _on_selection_candidate(self, x: int, y: int, hwnd: int) -> None:
        if self._auto_float_enabled and not self.popup.setup_open:
            self._start_capture(hwnd, x, y, automatic=True)

    def _ask_shortcut(self):
        return (self.config.ask_hotkey, self._on_ask_hotkey) if self.config.ai_enabled else None

    def _warm_model(self) -> None:
        # Independent of the card request so submitting mid-load never restarts the server.
        try:
            with self._generation_lock, self._model_lock:
                if not self._is_shutting_down and not self._ai_action():
                    with self.server.use():
                        self.server.ensure_running(cancelled=self._switch_cancel)
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
            # Submission uses the regular startup recovery and CPU fallback path.
            print(f"[ask] Warm-up failed: {error}")

    def _on_ask_hotkey(self, hwnd: int) -> None:
        if self.popup.setup_open or self._ai_action():
            return
        x, y = get_cursor_pos()
        if self.popup.ask_from_active(hwnd, self._open_ask):
            threading.Thread(target=self._warm_model, daemon=True).start()
        else:
            self._start_capture(hwnd, x, y, automatic=False, ask=True)

    def _open_ask(self, term: str, x: int, y: int, original: str) -> None:
        req_id, _ = self._next_request()
        self.popup.post_open_card(req_id, term, x, y, "", original, self.config.explanation_language, ask=True)

    def _on_float_button_clicked(self, request: SelectionRequest, x: int, y: int, ask: bool = False) -> None:
        with self._capture_lock:
            if (
                request is not self._capture_request or request.started
                or self._is_shutting_down or not self._auto_float_enabled
                or self._instant_explain_enabled or not request.still_current()
            ):
                return
            self._launch_capture(request, x, y, automatic=True, ask=ask)

    def _on_hotkey_triggered(self, hwnd: int) -> None:
        if self.popup.setup_open or self.popup.post_dismiss_on_input():
            return
        x, y = get_cursor_pos()
        self._start_capture(hwnd, x, y, automatic=False)

    def _start_capture(self, hwnd: int, x: int, y: int, *, automatic: bool, ask: bool = False) -> None:
        request = selection_request(hwnd, self.config.excluded_processes)
        if request is None:
            return
        with self._capture_lock:
            if (
                self._is_shutting_down or (automatic and not self._auto_float_enabled)
                or not request.still_current()
            ):
                return
            if self._capture_request is not None:
                self._capture_request.cancelled.set()
            self._capture_request = request
            if automatic and not self._instant_explain_enabled:
                self.popup.post_show_float_button(request, x, y)
            else:
                self.popup.post_hide_float_button()
                self._launch_capture(request, x, y, automatic, ask)

    def _launch_capture(self, request: SelectionRequest, x: int, y: int, automatic: bool, ask: bool = False) -> None:
        """Start capture while the caller holds the request lock."""
        request.started = True
        if ask:
            threading.Thread(target=self._warm_model, daemon=True).start()
        threading.Thread(
            target=self._capture_selection, args=(request, x, y, automatic, ask),
            name="SelectionCapture", daemon=True,
        ).start()

    def _capture_selection(self, request: SelectionRequest, x: int, y: int, automatic: bool, ask: bool = False) -> None:
        selection, reason = capture_selected_text(
            self.config.excluded_processes, request=request,
            clipboard_hwnd=self.popup.clipboard_hwnd,
        )
        with self._capture_lock:
            if request is not self._capture_request or not request.still_current():
                return
            if not selection:
                if reason == "no_selection" and (not automatic or not self._instant_explain_enabled):
                    req_id, _ = self._next_request()
                    self.popup.post_notice(req_id, APP_NAME, "No highlighted text detected.", x, y)
                return
            if automatic and not self._auto_float_enabled:
                return
            if automatic and self._instant_explain_enabled and not is_meaningful_selection(selection.lookup_text):
                return
            if ask:
                self._open_ask(selection.lookup_text, x, y, selection.original_text)
                return
            self._start_lookup(selection.lookup_text, x, y, selection.original_text)

    def _handle_retry_request(self, term: str, previous: int | None = None,
                              language: str = "en") -> int | None:
        if self._ai_action():
            self._request_ai_setup()
            return None
        req_id, cancel_event = self._next_request(previous)
        threading.Thread(
            target=self._run_stream_worker,
            args=(req_id, term, cancel_event),
            kwargs={"retry_with_ai": True, "language": language},
            daemon=True,
        ).start()
        return req_id

    def _handle_follow_up(
        self, req_id: int, term: str, answer: str, question: str, history: FollowUpHistory, language: str,
        initial_question: str = "",
    ) -> int | None:
        if self._ai_action():
            self._request_ai_setup()
            return None
        request_id, cancel_event = self._next_request(req_id)
        threading.Thread(
            target=self._run_stream_worker,
            args=(request_id, term, cancel_event),
            kwargs={"follow_up": (answer, question), "initial_question": initial_question,
                    "history": history, "language": language},
            daemon=True,
        ).start()
        return request_id

    def _start_lookup(self, term: str, x: int, y: int, original_text: str | None = None) -> None:
        req_id, cancel_event = self._next_request()
        language = self.config.explanation_language
        self.popup.post_open_card(req_id, term, x, y, "Looking up...", original_text, language)
        threading.Thread(
            target=self._run_stream_worker,
            args=(req_id, term, cancel_event),
            kwargs={"language": language},
            daemon=True,
        ).start()

    def _run_stream_worker(
        self,
        req_id: int,
        term: str,
        cancel_event: threading.Event,
        *,
        language: str | None = None,
        retry_with_ai: bool = False,
        follow_up: tuple[str, str] | None = None,
        history: FollowUpHistory = (),
        initial_question: str = "",
    ) -> None:
        """Check the dictionary and AI cache before starting the local model."""
        try:
            if cancel_event.is_set():
                return
            use_lookup_sources = not retry_with_ai and follow_up is None
            language = language or self.config.explanation_language
            if use_lookup_sources and language == "en":
                definition = lookup_definition(term)
                if cancel_event.is_set():
                    return
                if definition:
                    self.popup.post_lookup_result(req_id, definition, "Dictionary", source="Dictionary")
                    return

            with self._model_lock:
                model_path = self.config.model_path
            # Keep legacy keys for managed models and distinguish external files with identical names.
            model_name = model_path.name
            cache_key = model_name if model_path.parent == MODELS_DIR else os.path.normcase(str(model_path))
            cache_key += "|" + prompt_key(term, language)
            prompt = term if follow_up is None else follow_up[1]
            source = next(
                (
                    preset["name"] for preset in MODEL_PRESETS.values()
                    if MODELS_DIR / preset["filename"] == model_path
                ),
                model_path.stem,
            )
            status_reply = app_status_reply(prompt)
            if status_reply is not None:
                source = APP_NAME
            if self.cache is not None and use_lookup_sources:
                cached = self.cache.get(term, cache_key)
                if cancel_event.is_set():
                    return
                if cached:
                    # Update only our old built-in status message, never user or model text.
                    if status_reply and cached == status_reply.replace(APP_NAME, LEGACY_NAME):
                        cached = status_reply
                    self.popup.post_lookup_result(req_id, cached, "Cached AI", source=source)
                    return

            if self._ai_action():
                self.popup.post_ai_miss(req_id)
                return

            collected: list[str] = []

            def restart_reply() -> None:
                collected.clear()
                self.popup.post_begin_stream(req_id)
                self.popup.post_status(req_id, "Retrying...")

            if self._generation_lock.locked():
                self.popup.post_status(req_id, "Waiting for AI...")
            with self._generation_lock, self.server.use():
                with self._model_lock:
                    if cancel_event.is_set() or model_path != self.config.model_path:
                        return

                    def start_server() -> None:
                        self.server.ensure_running(
                            status_callback=lambda msg: self.popup.post_status(req_id, msg),
                            cancelled=cancel_event,
                        )

                    try:
                        start_server()
                    except (OSError, RuntimeError, subprocess.TimeoutExpired):
                        if cancel_event.is_set() or not self.config.gpu_layers:
                            raise
                        self.server.unload("GPU startup failed")
                        self._use_cpu_fallback()
                        self._refresh_tray()
                        if self.tray and self.config.tray_notifications:
                            self.tray.notify(self._gpu_fallback_notice)
                        start_server()
                if cancel_event.is_set():
                    return

                if use_lookup_sources:
                    self.popup.post_begin_stream(req_id)
                self.popup.post_status(req_id, "Streaming...")
                if follow_up is None:
                    tokens = self.client.stream_explanation(term, cancel_event, language=language, on_retry=restart_reply)
                else:
                    answer, question = follow_up
                    tokens = self.client.stream_follow_up(
                        term, answer, question, cancel_event, initial_question=initial_question,
                        history=history, language=language, on_retry=restart_reply,
                    )
                for token in tokens:
                    if cancel_event.is_set():
                        return
                    collected.append(token)
                    self.popup.post_token(req_id, token)

            if not cancel_event.is_set():
                full_answer = "".join(collected).strip()
                if not full_answer:
                    raise RuntimeError("The model returned an empty answer.")
                if self.cache is not None and follow_up is None:
                    self.cache.put(term, cache_key, full_answer)
                    self._refresh_tray()
                self.popup.post_done(req_id, source=source)

        except ReplyTruncated:
            if not cancel_event.is_set():
                partial = "".join(collected).strip()
                message = "Incomplete answer. The AI reached its reply limit."
                if partial:
                    message += f"\n\n{partial}"
                self.popup.post_error(req_id, message)
                self.popup.post_status(req_id, "Incomplete answer")
        except SelectionTooLong as err:
            if not cancel_event.is_set():
                self.popup.post_error(req_id, str(err))
        except Exception as err:
            if not cancel_event.is_set():
                action = "answer the question" if follow_up is not None else "generate an explanation"
                self.popup.post_error(req_id, f"Could not {action}:\n{err}")


def _ensure_stdio_for_background(log_path: Path) -> None:
    """Redirect None stdout/stderr (when launched via pythonw.exe) to data/app.log."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_file = open(log_path, "w", encoding="utf-8", errors="replace", buffering=1)
        if sys.stdout is None:
            sys.stdout = log_file
        if sys.stderr is None:
            sys.stderr = log_file
    except OSError:
        pass


def _launch_process(command: list[str], folder: Path) -> None:
    subprocess.Popen(
        command,
        cwd=folder,
        creationflags=subprocess.CREATE_NO_WINDOW,
        env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"} if IS_FROZEN else None,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument(
        "--test-term",
        type=str,
        default=None,
        help="Optional word/phrase to open and explain immediately on startup",
    )
    parser.add_argument(
        "--no-tray",
        action="store_true",
        help="Run without the Windows system tray icon",
    )
    parser.add_argument(
        "--autostart",
        action="store_true",
        help="Launched automatically on Windows boot (starts silently in tray; model unloaded)",
    )
    parser.add_argument(
        "--no-notify",
        action="store_true",
        help="Suppress the startup tray notification",
    )
    args = parser.parse_args()

    if IS_FROZEN and REGISTERED_INSTALL_FOLDER and USER_CONFIG_FILE.is_file():
        from .install_location import installed_executable
        from .updates import offer_upgrade

        running = Path(sys.executable).resolve()
        try:
            target = installed_executable(REGISTERED_INSTALL_FOLDER).resolve()
        except OSError as error:
            if not args.autostart:
                ctypes.windll.user32.MessageBoxW(None, str(error), APP_NAME, 0x10)
            return 1
        if running != target:
            if args.autostart:
                return 0
            app_file = offer_upgrade(running, REGISTERED_INSTALL_FOLDER, SingleInstanceLock(None))
            if app_file:
                _launch_process([str(app_file)], app_file.parent)
            return 0

    cfg_preview = load_config(prepare_environment=not IS_FROZEN)
    has_saved_settings = USER_CONFIG_FILE.is_file()
    # A missing external drive or engine should still allow dictionary lookups.
    needs_setup = IS_FROZEN and not has_saved_settings
    if needs_setup and args.autostart:
        return 0

    instance_lock = SingleInstanceLock(None if needs_setup else cfg_preview.pid_path)
    if not instance_lock.acquire():
        msg = f"{APP_NAME} is already running in your system tray."
        print(msg)
        if not args.autostart and not args.no_notify and sys.platform == "win32":
            ctypes.windll.user32.MessageBoxW(
                None,
                msg,
                APP_NAME,
                0x00000040,  # MB_ICONINFORMATION | MB_OK
            )
        return 0

    atexit.register(instance_lock.release)
    if not needs_setup:
        _ensure_stdio_for_background(cfg_preview.app_log_path)

    if REGISTERED_INSTALL_FOLDER is not None and has_saved_settings:
        from .install_location import UNINSTALLER_NAME, install_executable

        uninstaller = REGISTERED_INSTALL_FOLDER / UNINSTALLER_NAME
        if not uninstaller.exists():
            try:
                install_executable(Path(sys.executable), uninstaller)
            except OSError as error:
                print(f"Could not restore {UNINSTALLER_NAME}: {error}")

    if needs_setup:
        from .first_run import run_first_setup
        from .install_location import installed_executable

        folder = run_first_setup(cfg_preview, choose_folder=True)
        instance_lock.release()
        if folder is not None:
            _launch_process([str(installed_executable(folder)), *sys.argv[1:]], folder)
        return 0

    shutdown_signal = ShutdownSignal()
    shutdown_signal.create()

    app = QuickMeaningApp(
        enable_tray=not args.no_tray,
        notify_on_start=not args.no_notify and not args.autostart,
    )

    def _watch_shutdown_event() -> None:
        if shutdown_signal.wait_for_signal():
            print("[app] Clean shutdown requested via stop signal.")
            app.shutdown()

    threading.Thread(
        target=_watch_shutdown_event,
        name="ShutdownSignalWatcher",
        daemon=True,
    ).start()

    def _cleanup() -> None:
        shutdown_signal.close()
        app.shutdown()

    atexit.register(_cleanup)

    def _sigint_handler(_sig, _frame):
        print("\n[app] Shutting down cleanly...")
        _cleanup()

    signal.signal(signal.SIGINT, _sigint_handler)
    app.start(test_term=args.test_term)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
