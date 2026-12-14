"""
llm_server.py — Manages the local `llama-server.exe` background process.

Key responsibilities:
1. Launch `llama-server.exe` invisibly (no console popup) in the selected processing mode.
2. Wait until `/health` responds OK before streaming requests.
3. Automatically shut down `llama-server.exe` after `idle_unload_seconds` of
   inactivity so memory is freed when you aren't looking up words.
4. Transparently restart `llama-server.exe` on your next lookup.
"""

from contextlib import contextmanager
import http.client
import os
import re
import subprocess
import sys
import threading
import time
from typing import Callable, Iterator

from .config import AppConfig
from .diagnostics import record_failure


def gpu_offload_verified(log: str, device: str) -> bool:
    return bool(
        re.search(r"offloaded [1-9]\d*/\d+ layers to GPU", log)
        and re.search(rf"\b{re.escape(device)}\s+model buffer size\s*=\s*[1-9]", log)
    )


class LlamaServerManager:
    """Thread-safe lifecycle and VRAM idle-unload manager for llama-server.exe."""

    def __init__(
        self,
        config: AppConfig,
        on_state_change: Callable[[], None] | None = None,
        on_idle_unload: Callable[[float], None] | None = None,
    ) -> None:
        self.config = config
        self._on_state_change = on_state_change
        self._on_idle_unload = on_idle_unload
        self._lock = threading.Lock()
        self._process: subprocess.Popen | None = None
        self._log_file = None
        self.gpu_verified = False
        self._load_mode_supported = False
        self._checked_server = None

        # Tracks activity so the idle watchdog never unloads mid-response
        self._active_requests = 0
        self._last_used_at = time.monotonic()

        # Background thread that checks whether the server has been idle too long
        self._stop_watchdog = threading.Event()
        self._watchdog_thread: threading.Thread | None = None

    def start_watchdog(self) -> None:
        """Start the daemon thread that monitors idle time and frees VRAM."""
        if self._watchdog_thread and self._watchdog_thread.is_alive():
            return
        self._stop_watchdog.clear()
        self._watchdog_thread = threading.Thread(
            target=self._watchdog_loop,
            name="LlamaIdleWatchdog",
            daemon=True,
        )
        self._watchdog_thread.start()

    def is_running(self) -> bool:
        """Return True if the llama-server process is currently alive."""
        process = self._process
        return process is not None and process.poll() is None

    def is_healthy(self, timeout: float = 1.0) -> bool:
        """Ping llama-server's `/health` endpoint over localhost."""
        if not self.is_running():
            return False
        conn = None
        try:
            conn = http.client.HTTPConnection(
                self.config.host,
                self.config.port,
                timeout=timeout,
            )
            conn.request("GET", "/health")
            resp = conn.getresponse()
            resp.read()
            return resp.status == 200
        except OSError:
            return False
        finally:
            if conn is not None:
                conn.close()

    def ensure_running(
        self,
        status_callback: Callable[[str], None] | None = None,
        timeout: float = 45.0,
        cancelled: threading.Event | None = None,
    ) -> None:
        """
        Make sure `llama-server.exe` is loaded and healthy.

        If it was unloaded to save VRAM (or hasn't started yet), this spawns it
        and waits until `/health` returns 200 OK.
        """
        with self._lock:
            self._last_used_at = time.monotonic()

            if self.is_healthy(timeout=1.0):
                return

            if status_callback:
                status_callback("Waking up local AI...")

            # Clean up any crashed/stale process handle before starting fresh
            self._terminate_process_locked()
            self.gpu_verified = False
            try:
                self._spawn_process_locked()
            except OSError:
                record_failure(self.config, "start")
                self._terminate_process_locked()
                raise

            # Poll `/health` until the model finishes loading into VRAM
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if cancelled is not None and cancelled.is_set():
                    self._terminate_process_locked()
                    raise InterruptedError("Model loading cancelled.")
                if not self.is_running():
                    record_failure(self.config, "exit")
                    code = self._process.returncode
                    self._terminate_process_locked()
                    raise RuntimeError(f"Local AI stopped during startup (code {code}).")
                if self.is_healthy(timeout=0.8):
                    if self.config.gpu_layers > 0 and self.config.gpu_device:
                        with self.config.log_path.open(encoding="utf-8", errors="replace") as stream:
                            log = stream.read(1024 * 1024)
                        if not gpu_offload_verified(log, self.config.gpu_device):
                            record_failure(self.config, "offload")
                            self._terminate_process_locked()
                            raise RuntimeError("The GPU could not load the model. Try CPU mode.")
                        self.gpu_verified = True
                    self._last_used_at = time.monotonic()
                    self._notify_state_change()
                    return
                time.sleep(0.15)

            record_failure(self.config, "timeout")
            self._terminate_process_locked()
            raise TimeoutError(
                f"llama-server did not become healthy within {timeout:.0f}s. "
                f"Check log: {self.config.log_path}"
            )

    @contextmanager
    def use(self) -> Iterator[None]:
        """
        Mark a lookup as active so the idle watchdog cannot unload the model
        while tokens are still streaming.
        """
        with self._lock:
            self._active_requests += 1
            self._last_used_at = time.monotonic()
        try:
            yield
        finally:
            with self._lock:
                self._active_requests = max(0, self._active_requests - 1)
                self._last_used_at = time.monotonic()

    def unload(self, reason: str = "manual") -> None:
        """Stop llama-server to release 100% of GPU VRAM immediately."""
        unloaded = False
        with self._lock:
            if self._process is not None or self._log_file is not None:
                print(f"[llm-server] Unloading model ({reason}) to free VRAM...")
                self._terminate_process_locked()
                unloaded = True
        if unloaded:
            self._notify_state_change()

    def shutdown(self) -> None:
        """Stop both the idle watchdog and llama-server when the app exits."""
        self._stop_watchdog.set()
        self.unload(reason="app shutdown")

    def _spawn_process_locked(self) -> None:
        """Launch llama-server.exe invisibly in the configured compute mode."""
        if not self.config.server_exe.exists():
            raise FileNotFoundError(
                f"llama-server.exe not found at {self.config.server_exe}. "
                "Run scripts/download_llm.py first."
            )
        if not self.config.model_path.exists():
            raise FileNotFoundError(
                f"GGUF model not found at {self.config.model_path}. "
                "Run scripts/download_llm.py first."
            )

        self.config.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._log_file = open(self.config.log_path, "w", encoding="utf-8", errors="replace")

        # Keep flags lean: single slot (-np 1), compact context (-c 2048),
        # prompt caching on, web UI off, and reasoning/thinking disabled by default.
        cmd = [
            str(self.config.server_exe),
            "--model", str(self.config.model_path),
            "--host", self.config.host,
            "--port", str(self.config.port),
            "--n-gpu-layers", str(self.config.gpu_layers),
            "--ctx-size", str(self.config.context_size),
            "--parallel", "1",
            "--flash-attn", "auto",
            "--cache-prompt",
            "--no-webui",
            "--reasoning", "on" if self.config.enable_thinking else "off",
            "--reasoning-budget", "-1" if self.config.enable_thinking else "0",
        ]
        # CREATE_NO_WINDOW prevents a black console window from flashing on Windows.
        creation_flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        env = None
        if self.config.gpu_layers == 0:
            # Zero GPU layers alone still allows CUDA initialization and compute.
            cmd.extend(["--device", "none"])
            env = {**os.environ, "CUDA_VISIBLE_DEVICES": "-1"}
        elif self.config.gpu_device:
            # Level 4 includes the offloaded layer count and per-device buffers.
            cmd.extend(["--device", self.config.gpu_device, "-lv", "4"])
        if self.config.gpu_layers > 0 and self._supports_load_mode(creation_flags):
            # Avoid keeping GPU-offloaded weights in the mapped working set.
            cmd.extend(["--load-mode", "none"])

        print(
            f"[llm-server] Starting on {self.config.host}:{self.config.port} "
            f"(ngl={self.config.gpu_layers}, idle_unload={self.config.idle_unload_seconds}s)..."
        )
        self._process = subprocess.Popen(
            cmd,
            cwd=str(self.config.server_exe.parent),
            stdout=self._log_file,
            stderr=subprocess.STDOUT,
            creationflags=creation_flags,
            env=env,
        )

    def _supports_load_mode(self, creation_flags: int) -> bool:
        """Check the installed server once, since setup can reuse older builds."""
        if self._checked_server != self.config.server_exe:
            self._checked_server = self.config.server_exe
            try:
                result = subprocess.run(
                    [str(self.config.server_exe), "--help"],
                    cwd=self.config.server_exe.parent,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    errors="replace",
                    timeout=3.0,
                    creationflags=creation_flags,
                )
                self._load_mode_supported = (
                    result.returncode == 0 and "--load-mode" in result.stdout.split()
                )
            except (OSError, subprocess.TimeoutExpired):
                self._load_mode_supported = False
        return self._load_mode_supported

    def _terminate_process_locked(self) -> None:
        """Gracefully terminate llama-server.exe (or force-kill if it hangs)."""
        if self._process is not None:
            if self._process.poll() is None:
                self._process.terminate()
                try:
                    self._process.wait(timeout=3.0)
                except subprocess.TimeoutExpired:
                    self._process.kill()
                    self._process.wait(timeout=2.0)
            self._process = None

        if self._log_file is not None:
            try:
                self._log_file.close()
            except OSError:
                pass
            self._log_file = None

    def _watchdog_loop(self) -> None:
        """Periodically check if llama-server has been idle longer than the timer."""
        while not self._stop_watchdog.wait(timeout=2.0):
            unload_after = self.config.idle_unload_seconds
            unloaded = False
            idle_elapsed = 0.0
            with self._lock:
                if self._process is not None and not self.is_running():
                    record_failure(self.config, "exit")
                    self._terminate_process_locked()
                if unload_after <= 0 or self._process is None or self._active_requests > 0:
                    continue
                idle_elapsed = time.monotonic() - self._last_used_at
                if idle_elapsed >= unload_after:
                    print(
                        f"[llm-server] Idle for {idle_elapsed:.0f}s "
                        f"(limit={unload_after}s) -> freeing VRAM."
                    )
                    self._terminate_process_locked()
                    unloaded = True
            if unloaded:
                self._notify_state_change()
                self._notify_idle_unload(idle_elapsed)

    def _notify_state_change(self) -> None:
        if self._on_state_change is not None:
            try:
                self._on_state_change()
            except Exception:
                pass

    def _notify_idle_unload(self, idle_elapsed: float) -> None:
        if self._on_idle_unload is not None:
            try:
                self._on_idle_unload(idle_elapsed)
            except Exception:
                pass
