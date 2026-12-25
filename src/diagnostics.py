"""Opt-in local troubleshooting. Never include raw logs, file names or user text."""

from pathlib import Path
import re
import subprocess
import sys
import winreg

from scripts.download_llm import MODEL_PRESETS
from .branding import APP_NAME
from . import __version__
from .config import AppConfig, MODELS_DIR
from .gpu_check import GPU, engine_backend


ERRORS = {
    "start": "Engine could not start",
    "timeout": "Model loading timed out",
    "offload": "GPU offload not verified",
    "exit": "Engine exited unexpectedly",
    "device": "Selected GPU unavailable",
}


def record_failure(config: AppConfig, reason: str) -> None:
    try:
        config.log_path.with_name("engine-error.txt").write_text(
            f"{engine_backend(config.server_exe)} {reason}", encoding="ascii",
        )
    except OSError:
        pass


def last_failure(config: AppConfig) -> str:
    try:
        backend, reason = config.log_path.with_name("engine-error.txt").read_text(encoding="ascii").split()
        if backend in ("cuda", "vulkan", "cpu") and reason in ERRORS:
            return f"{backend.upper()} - {ERRORS[reason]}"
    except (OSError, ValueError):
        pass
    return "None recorded"


def driver_version(name: str) -> str:
    display = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, display) as key:
            for i in range(winreg.QueryInfoKey(key)[0]):
                try:
                    with winreg.OpenKey(key, winreg.EnumKey(key, i)) as card:
                        if winreg.QueryValueEx(card, "DriverDesc")[0] == name:
                            version = winreg.QueryValueEx(card, "DriverVersion")[0]
                            if re.fullmatch(r"[\d.]+", str(version)):
                                return str(version)
                except OSError:
                    continue
    except OSError:
        pass
    return "Unknown"


def engine_version(server: Path) -> str:
    try:
        result = subprocess.run(
            [str(server), "--version"], cwd=server.parent, capture_output=True,
            text=True, errors="replace", timeout=4, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        match = re.search(r"\bbuild (\d+)\b", result.stdout + result.stderr)
        if match:
            return "b" + match[1]
    except (OSError, subprocess.TimeoutExpired):
        pass
    return "Unknown"


def report(config: AppConfig, devices: list[GPU], selected: GPU | None, loaded: bool, verified: bool) -> str:
    windows = sys.getwindowsversion()
    lines = [f"{APP_NAME} {__version__}", f"Windows build: {windows.build}"]
    if config.ai_enabled:
        model = next((item["name"] for item in MODEL_PRESETS.values()
                      if MODELS_DIR / item["filename"] == config.model_path), "Local GGUF")
        lines.extend([
            f"Processing mode: {'GPU - ' + selected.name if selected else 'CPU'}",
            f"Engine: {engine_backend(config.server_exe).upper()} {engine_version(config.server_exe)}",
            f"Model: {model} ({'loaded' if loaded else 'unloaded'})",
            f"Idle unload: {config.idle_unload_seconds}s",
        ])
        if selected:
            lines.append("GPU offload this session: " + ("Verified" if verified else "Not yet verified"))
        for gpu in devices:
            lines.append(f"Detected: {gpu.name} ({gpu.device}, driver {driver_version(gpu.name)})")
        if not devices:
            lines.append("No compatible GPU detected")
    else:
        lines.append("AI disabled")
    lines.append(f"Last engine error: {last_failure(config)}")
    return "\n".join(lines)
