"""
config.py — Central configuration and path management.

All paths resolve relative to the project folder on D: so that temporary files,
logs, models, and runtime binaries stay inside this workspace (never C:).
"""

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import tempfile


# Root directory of the project (two levels up from src/config.py)
PROJECT_ROOT = Path(__file__).resolve().parent.parent
RUNTIME_DIR = PROJECT_ROOT / "runtime" / "llama"
MODELS_DIR = PROJECT_ROOT / "models"
DATA_DIR = PROJECT_ROOT / "data"
CACHE_TMP_DIR = PROJECT_ROOT / ".cache" / "tmp"


def configure_local_environment() -> None:
    """
    Force Python and subprocess temp folders to stay inside `.cache/tmp`
    within this project folder instead of writing to the C: drive.
    """
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_TMP_DIR.mkdir(parents=True, exist_ok=True)

    tmp_str = str(CACHE_TMP_DIR)
    os.environ["TMP"] = tmp_str
    os.environ["TEMP"] = tmp_str
    tempfile.tempdir = tmp_str


@dataclass
class AppConfig:
    """Holds all runtime settings for Quick Meaning Finder."""

    # File paths (resolved inside PROJECT_ROOT)
    server_exe: Path = RUNTIME_DIR / "llama-server.exe"
    model_path: Path = MODELS_DIR / "Qwen3.5-2B-Q4_K_M.gguf"
    log_path: Path = DATA_DIR / "llama-server.log"

    # Local llama-server network settings (localhost-only for privacy & speed)
    host: str = "127.0.0.1"
    port: int = 8765

    # GPU / VRAM settings
    # 99 = offload all model layers to your RTX 4070 Super
    # 0  = CPU-only (0 MB VRAM)
    gpu_layers: int = 99
    context_size: int = 2048

    # Automatically stop llama-server after this many idle seconds to free VRAM.
    # Set to 0 to keep the model loaded permanently.
    idle_unload_seconds: int = 180

    # Global shortcut for manual trigger
    hotkey: str = "Ctrl+Shift+Space"

    # Phase 2: Floating quick-search button settings
    auto_float_button: bool = True
    float_button_timeout_ms: int = 3500
    require_ibeam_cursor: bool = True

    # Generation settings
    enable_thinking: bool = False
    temperature: float = 0.1
    max_tokens: int = 120

    # Apps where simulated Ctrl+C is unsafe or unwanted (case-insensitive)
    excluded_processes: tuple[str, ...] = field(
        default_factory=lambda: (
            "windowsterminal.exe",
            "cmd.exe",
            "powershell.exe",
            "pwsh.exe",
            "mintty.exe",
            "conemu64.exe",
            "alacritty.exe",
            "wezterm-gui.exe",
            "hyper.exe",
            "1password.exe",
            "bitwarden.exe",
            "keepass.exe",
            "keepassxc.exe",
        )
    )


def _resolve_project_path(raw_path: str) -> Path:
    """Convert a relative config path into an absolute path inside PROJECT_ROOT."""
    path = Path(raw_path)
    return path if path.is_absolute() else (PROJECT_ROOT / path)


def load_config(overrides: dict | None = None) -> AppConfig:
    """
    Build an AppConfig from defaults, optional `data/config.json`, and explicit
    overrides (such as the USER SETTINGS block at the top of `src/main.py`).
    """
    configure_local_environment()
    cfg = AppConfig()

    # Optional user overrides file in data/config.json (gitignored)
    user_config_file = DATA_DIR / "config.json"
    merged_data: dict = {}

    if user_config_file.exists():
        with open(user_config_file, "r", encoding="utf-8") as f:
            merged_data.update(json.load(f))

    if overrides:
        for key, value in overrides.items():
            if value is not None:
                merged_data[key] = value

    if "server_exe" in merged_data:
        cfg.server_exe = _resolve_project_path(str(merged_data["server_exe"]))
    if "model_path" in merged_data:
        cfg.model_path = _resolve_project_path(str(merged_data["model_path"]))
    if "host" in merged_data:
        cfg.host = str(merged_data["host"])
    if "port" in merged_data:
        cfg.port = int(merged_data["port"])
    if "gpu_layers" in merged_data:
        cfg.gpu_layers = int(merged_data["gpu_layers"])
    if "context_size" in merged_data:
        cfg.context_size = int(merged_data["context_size"])
    if "idle_unload_seconds" in merged_data:
        cfg.idle_unload_seconds = max(0, int(merged_data["idle_unload_seconds"]))
    if "hotkey" in merged_data:
        cfg.hotkey = str(merged_data["hotkey"])
    if "auto_float_button" in merged_data:
        cfg.auto_float_button = bool(merged_data["auto_float_button"])
    if "float_button_timeout_ms" in merged_data:
        cfg.float_button_timeout_ms = max(500, int(merged_data["float_button_timeout_ms"]))
    if "require_ibeam_cursor" in merged_data:
        cfg.require_ibeam_cursor = bool(merged_data["require_ibeam_cursor"])
    if "enable_thinking" in merged_data:
        cfg.enable_thinking = bool(merged_data["enable_thinking"])
    if "temperature" in merged_data:
        cfg.temperature = float(merged_data["temperature"])
    if "max_tokens" in merged_data:
        cfg.max_tokens = int(merged_data["max_tokens"])
    if "excluded_processes" in merged_data:
        cfg.excluded_processes = tuple(
            str(name).strip().lower() for name in merged_data["excluded_processes"] if str(name).strip()
        )

    return cfg
