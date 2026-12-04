"""
main.py — Entry point for Quick Meaning Finder (Phase 1).

Run this file via:
    .\\.venv\\Scripts\\python.exe -m src.main

Phase 1 lets you highlight any text anywhere on Windows (Brave PDFs, web pages,
Word, VS Code, Notepad, etc.) and press the global hotkey (`Ctrl+Shift+Space`)
to stream a concise explanation in a small floating card.
"""

# ==============================================================================
# USER SETTINGS — Customize these directly here!
# ==============================================================================
IDLE_UNLOAD_SECONDS = 180   # Unload model from GPU VRAM after 3 minutes of idle time (0 = stay loaded)
HOTKEY = "Ctrl+Shift+Space" # Global shortcut to explain currently highlighted text
GPU_LAYERS = 99             # 99 = Eco-GPU on your RTX 4070 Super, 0 = CPU-only (0 MB VRAM)
CONTEXT_SIZE = 2048         # Small context keeps active VRAM lean (~1.8-2.2 GB)
MODEL_PATH = "models/Qwen3.5-2B-Q4_K_M.gguf"
# ==============================================================================

import argparse
import atexit
import signal
import sys
import threading

from .capture_basic import capture_selected_text, get_cursor_pos
from .config import load_config
from .hotkey import GlobalHotkeyListener
from .llm_client import LlamaClient
from .llm_server import LlamaServerManager
from .popup_ui import MeaningPopupManager


class QuickMeaningApp:
    """Connects hotkey capture, the managed local LLM server, and the popup UI."""

    def __init__(self) -> None:
        # Merge top-level USER SETTINGS above with optional data/config.json
        self.config = load_config(
            overrides={
                "idle_unload_seconds": IDLE_UNLOAD_SECONDS,
                "hotkey": HOTKEY,
                "gpu_layers": GPU_LAYERS,
                "context_size": CONTEXT_SIZE,
                "model_path": MODEL_PATH,
            }
        )
        self.server = LlamaServerManager(self.config)
        self.client = LlamaClient(self.config)

        # Tracks the active streaming request so closing/re-triggering cancels cleanly
        self._stream_lock = threading.Lock()
        self._request_counter = 0
        self._cancel_event: threading.Event | None = None
        self._shutdown_lock = threading.Lock()
        self._is_shutting_down = False

        self.popup = MeaningPopupManager(
            on_eli10_request=self._handle_eli10_request,
            on_close_request=self._cancel_active_stream,
        )
        self.hotkey_listener = GlobalHotkeyListener(
            hotkey_str=self.config.hotkey,
            callback=self._on_hotkey_triggered,
        )

    def start(self, test_term: str | None = None) -> None:
        """Start the idle watchdog, register the global hotkey, and enter UI loop."""
        self.server.start_watchdog()
        self.hotkey_listener.start()

        print("=" * 60)
        print("Quick Meaning Finder — Phase 1 Running")
        print(f"  Hotkey            : {self.config.hotkey}")
        print(f"  Model             : {self.config.model_path.name}")
        print(f"  GPU Layers        : {self.config.gpu_layers} (Eco-GPU)")
        print(f"  Idle VRAM Unload  : {self.config.idle_unload_seconds}s")
        print("  Tip               : Highlight text anywhere, then press the hotkey.")
        print("  Exit              : Press Ctrl+C in this terminal.")
        print("=" * 60)

        if test_term:
            # Optional CLI test mode: immediately open card for a sample word
            x, y = get_cursor_pos()
            self._start_lookup(test_term, x, y, eli10=False)

        try:
            self.popup.run_mainloop()
        finally:
            self.shutdown()

    def shutdown(self) -> None:
        """Cleanly stop streams, hotkey listener, and llama-server (freeing VRAM)."""
        with self._shutdown_lock:
            if self._is_shutting_down:
                return
            self._is_shutting_down = True

        self._cancel_active_stream()
        self.hotkey_listener.stop()
        self.server.shutdown()
        self.popup.stop()

    def _cancel_active_stream(self) -> None:
        with self._stream_lock:
            if self._cancel_event is not None:
                self._cancel_event.set()

    def _next_request(self) -> tuple[int, threading.Event]:
        with self._stream_lock:
            if self._cancel_event is not None:
                self._cancel_event.set()
            self._request_counter += 1
            self._cancel_event = threading.Event()
            return self._request_counter, self._cancel_event

    def _on_hotkey_triggered(self) -> None:
        """Runs on a background thread when the user presses the global hotkey."""
        x, y = get_cursor_pos()
        selected_text, skip_reason = capture_selected_text(self.config.excluded_processes)

        if skip_reason and skip_reason.startswith("excluded_app:"):
            proc = skip_reason.split(":", 1)[1]
            print(f"[capture] Skipped excluded app: {proc}")
            return

        if not selected_text:
            req_id, _ = self._next_request()
            self.popup.post_notice(
                req_id,
                "Quick Meaning Finder",
                f"No highlighted text detected.\nHighlight any word or phrase first, then press {self.config.hotkey}.",
                x,
                y,
            )
            return

        self._start_lookup(selected_text, x, y, eli10=False)

    def _handle_eli10_request(self, _old_req_id: int, term: str, _prev_answer: str | None) -> None:
        """Triggered when the user clicks 'Explain like I'm 10' inside the popup."""
        req_id, cancel_event = self._next_request()
        self.popup.post_switch_request(
            req_id,
            status="Simplifying...",
            prefix_note="Simple explanation:\n",
        )

        threading.Thread(
            target=self._run_stream_worker,
            args=(req_id, term, cancel_event, True),
            daemon=True,
        ).start()

    def _start_lookup(self, term: str, x: int, y: int, eli10: bool) -> None:
        req_id, cancel_event = self._next_request()
        initial_status = "Starting local AI..." if not self.server.is_healthy(0.2) else "Thinking..."
        self.popup.post_open_card(req_id, term, x, y, initial_status)

        threading.Thread(
            target=self._run_stream_worker,
            args=(req_id, term, cancel_event, eli10),
            daemon=True,
        ).start()

    def _run_stream_worker(
        self,
        req_id: int,
        term: str,
        cancel_event: threading.Event,
        eli10: bool,
    ) -> None:
        """Ensure llama-server is running, then stream tokens into the popup queue."""
        try:
            self.server.ensure_running(
                status_callback=lambda msg: self.popup.post_status(req_id, msg)
            )
            if cancel_event.is_set():
                return

            if not eli10:
                self.popup.post_begin_stream(req_id)
            self.popup.post_status(req_id, "Streaming...")

            with self.server.use():
                for token in self.client.stream_explanation(
                    term,
                    cancel_event=cancel_event,
                    eli10=eli10,
                ):
                    if cancel_event.is_set():
                        return
                    self.popup.post_token(req_id, token)

            if not cancel_event.is_set():
                self.popup.post_done(req_id)

        except Exception as err:
            if not cancel_event.is_set():
                self.popup.post_error(req_id, f"Could not generate explanation:\n{err}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Quick Meaning Finder (Phase 1)")
    parser.add_argument(
        "--test-term",
        type=str,
        default=None,
        help="Optional word/phrase to open and explain immediately on startup",
    )
    args = parser.parse_args()

    app = QuickMeaningApp()
    atexit.register(app.shutdown)

    # Allow clean Ctrl+C exit even while tkinter mainloop is running
    def _sigint_handler(_sig, _frame):
        print("\n[app] Shutting down cleanly...")
        app.shutdown()

    signal.signal(signal.SIGINT, _sigint_handler)
    app.start(test_term=args.test_term)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
