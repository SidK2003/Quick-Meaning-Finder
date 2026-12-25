"""
config.py — Central configuration and path management.

Source runs store data in the project folder. The standalone app stores its
files in the Windows installation folder chosen during setup.
"""

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import sys
import tempfile

from . import __version__
from .branding import APP_NAME, LEGACY_NAME
from .languages import LANGUAGES


PROJECT_ROOT = Path(__file__).resolve().parent.parent
IS_FROZEN = getattr(sys, "frozen", False)
DEFAULT_INSTALL_FOLDER = PROJECT_ROOT
REGISTERED_INSTALL_FOLDER = None
if IS_FROZEN:
    from .install_location import installed_folder

    local_app_data = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
    DEFAULT_INSTALL_FOLDER = Path(local_app_data) / APP_NAME
    REGISTERED_INSTALL_FOLDER = installed_folder()

APP_ROOT = REGISTERED_INSTALL_FOLDER or DEFAULT_INSTALL_FOLDER

RUNTIME_DIR = APP_ROOT / "runtime" / "llama"
MODELS_DIR = APP_ROOT / "models"
DATA_DIR = APP_ROOT / "data"
CACHE_TMP_DIR = APP_ROOT / ".cache" / "tmp"
USER_CONFIG_FILE = DATA_DIR / "config.json"
CONFIG_RESTART_NOTE = f"After saving edits, choose Exit from the {APP_NAME} tray menu and relaunch the app."


def configure_local_environment() -> None:
    """
    Keep Python and subprocess temporary files in the app's `.cache/tmp` folder.
    """
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_TMP_DIR.mkdir(parents=True, exist_ok=True)

    tmp_str = str(CACHE_TMP_DIR)
    os.environ["TMP"] = tmp_str
    os.environ["TEMP"] = tmp_str
    tempfile.tempdir = tmp_str


@dataclass
class AppConfig:
    """Holds all runtime settings for TxtSense."""

    server_exe: Path = RUNTIME_DIR / "llama-server.exe"
    model_path: Path = MODELS_DIR / "Qwen3.5-2B-Q4_K_M.gguf"
    log_path: Path = DATA_DIR / "llama-server.log"
    app_log_path: Path = DATA_DIR / "app.log"
    cache_path: Path = DATA_DIR / "cache.db"
    pid_path: Path = DATA_DIR / "app.pid"

    host: str = "127.0.0.1"
    port: int = 8765

    # A zero layer count selects the independent CPU engine.
    gpu_name: str = ""
    gpu_device: str = ""
    gpu_layers: int = 99
    context_size: int = 4096
    explanation_language: str = "en"
    idle_unload_seconds: int = 240

    ask_hotkey: str = "Ctrl+Alt+Space"
    hotkey: str = "Ctrl+Shift+Space"
    selection_toggle_hotkey: str = "Ctrl+Space"
    auto_float_button: bool = True
    instant_explain_mode: bool = False
    float_button_timeout_ms: int = 3500
    require_ibeam_cursor: bool = True
    cache_enabled: bool = True
    tray_notifications: bool = True

    known_models: tuple[Path, ...] = ()
    manual_models: tuple[Path, ...] = ()
    ai_enabled: bool = True
    ai_hint_seen: bool = False
    enable_thinking: bool = False
    temperature: float = 0.1
    max_tokens: int = 480
    follow_up_max_tokens: int = 480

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

    def has_model(self) -> bool:
        return is_gguf(self.model_path)


def is_gguf(path: Path) -> bool:
    try:
        with path.open("rb") as model:
            return model.read(4) == b"GGUF"
    except OSError:
        return False


def _resolve_app_path(raw_path: str) -> Path:
    path = Path(raw_path)
    return path if path.is_absolute() else (APP_ROOT / path)


def _to_portable_path(path: Path, root: Path) -> str:
    """Store paths relative to the app's data root when inside it."""
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except (ValueError, OSError):
        return str(path)


def _rename_instant_mode_setting(settings: dict) -> None:
    legacy_key = "instant_lookup_mode"
    if legacy_key in settings:
        settings.setdefault("instant_explain_mode", settings.pop(legacy_key))


def load_config(defaults: dict | None = None, *, prepare_environment: bool = True) -> AppConfig:
    """
    Build an AppConfig using this order of priority (later wins):
    1. Built-in AppConfig defaults
    2. `defaults` passed from the top of `src/main.py`
    3. Optional `data/config.json` (if the user created/edited it via Tray Settings)
    """
    if prepare_environment:
        configure_local_environment()
    cfg = AppConfig()
    merged_data: dict = {}

    if defaults:
        for key, value in defaults.items():
            if value is not None:
                merged_data[key] = value

    if USER_CONFIG_FILE.exists():
        with open(USER_CONFIG_FILE, "r", encoding="utf-8") as f:
            saved = json.load(f)
        _rename_instant_mode_setting(saved)
        merged_data.update(saved)

    if "server_exe" in merged_data:
        cfg.server_exe = _resolve_app_path(str(merged_data["server_exe"]))
    elif not IS_FROZEN and not cfg.server_exe.is_file():
        # The standalone download script also installs engines side by side.
        for backend in ("cuda", "vulkan", "cpu"):
            server = RUNTIME_DIR / backend / "llama-server.exe"
            if server.is_file():
                cfg.server_exe = server
                cfg.gpu_layers = 0 if backend == "cpu" else cfg.gpu_layers
                break
    if "model_path" in merged_data:
        cfg.model_path = _resolve_app_path(str(merged_data["model_path"]))
    if "host" in merged_data:
        cfg.host = str(merged_data["host"])
    if "port" in merged_data:
        cfg.port = int(merged_data["port"])
    if "gpu_layers" in merged_data:
        cfg.gpu_layers = int(merged_data["gpu_layers"])
    cfg.gpu_name = str(merged_data.get("gpu_name", ""))
    cfg.gpu_device = str(merged_data.get("gpu_device", ""))
    code = str(merged_data.get("explanation_language", "en")).lower()
    cfg.explanation_language = code if code in LANGUAGES else "en"
    if "context_size" in merged_data:
        cfg.context_size = int(merged_data["context_size"])
    if "idle_unload_seconds" in merged_data:
        cfg.idle_unload_seconds = max(0, int(merged_data["idle_unload_seconds"]))
    cfg.ask_hotkey = str(merged_data.get("ask_hotkey", cfg.ask_hotkey))
    cfg.selection_toggle_hotkey = str(merged_data.get("selection_toggle_hotkey", cfg.selection_toggle_hotkey)).strip()
    if "hotkey" in merged_data:
        cfg.hotkey = str(merged_data["hotkey"])
    if "auto_float_button" in merged_data:
        cfg.auto_float_button = bool(merged_data["auto_float_button"])
    if "instant_explain_mode" in merged_data:
        cfg.instant_explain_mode = bool(merged_data["instant_explain_mode"])
    if "float_button_timeout_ms" in merged_data:
        cfg.float_button_timeout_ms = max(500, int(merged_data["float_button_timeout_ms"]))
    if "require_ibeam_cursor" in merged_data:
        cfg.require_ibeam_cursor = bool(merged_data["require_ibeam_cursor"])
    if "cache_enabled" in merged_data:
        cfg.cache_enabled = bool(merged_data["cache_enabled"])
    if "tray_notifications" in merged_data:
        cfg.tray_notifications = bool(merged_data["tray_notifications"])
    if "ai_enabled" in merged_data:
        cfg.ai_enabled = bool(merged_data["ai_enabled"])
    if "known_models" in merged_data:
        cfg.known_models = tuple(_resolve_app_path(path) for path in merged_data["known_models"])
    cfg.manual_models = tuple(_resolve_app_path(path) for path in merged_data.get("manual_models", []))
    # Retain the active model when upgrading or switching after a manual config edit.
    if "model_path" in merged_data and (cfg.ai_enabled or cfg.model_path.parent != MODELS_DIR):
        if cfg.model_path not in cfg.known_models:
            cfg.known_models += (cfg.model_path,)
    if "ai_hint_seen" in merged_data:
        cfg.ai_hint_seen = bool(merged_data["ai_hint_seen"])
    if "enable_thinking" in merged_data:
        cfg.enable_thinking = bool(merged_data["enable_thinking"])
    if "temperature" in merged_data:
        cfg.temperature = float(merged_data["temperature"])
    if "max_tokens" in merged_data:
        cfg.max_tokens = int(merged_data["max_tokens"])
    if "follow_up_max_tokens" in merged_data:
        cfg.follow_up_max_tokens = int(merged_data["follow_up_max_tokens"])
    if "excluded_processes" in merged_data:
        cfg.excluded_processes = tuple(
            str(name).strip().lower() for name in merged_data["excluded_processes"] if str(name).strip()
        )

    return cfg


def ai_preferences(cfg: AppConfig, root: Path = APP_ROOT) -> dict:
    """Store managed paths relative to TxtSense and preserve external GGUF locations."""
    return {
        "ai_enabled": cfg.ai_enabled,
        "known_models": [_to_portable_path(path, root) for path in cfg.known_models],
        "manual_models": [_to_portable_path(path, root) for path in cfg.manual_models],
        "gpu_layers": cfg.gpu_layers,
        "gpu_name": cfg.gpu_name,
        "gpu_device": cfg.gpu_device,
        "model_path": _to_portable_path(cfg.model_path, root),
        "server_exe": _to_portable_path(cfg.server_exe, root),
    }


def save_user_config(cfg: AppConfig, *, root: Path = APP_ROOT) -> Path:
    """Persist current settings to `data/config.json` (gitignored)."""
    payload = {
        **ai_preferences(cfg, root),
        **({"installed_version": __version__} if IS_FROZEN else {}),
        "host": cfg.host,
        "port": cfg.port,
        "context_size": cfg.context_size,
        "explanation_language": cfg.explanation_language,
        "idle_unload_seconds": cfg.idle_unload_seconds,
        "ask_hotkey": cfg.ask_hotkey,
        "hotkey": cfg.hotkey,
        "selection_toggle_hotkey": cfg.selection_toggle_hotkey,
        "auto_float_button": cfg.auto_float_button,
        "instant_explain_mode": cfg.instant_explain_mode,
        "float_button_timeout_ms": cfg.float_button_timeout_ms,
        "require_ibeam_cursor": cfg.require_ibeam_cursor,
        "cache_enabled": cfg.cache_enabled,
        "tray_notifications": cfg.tray_notifications,
        "ai_hint_seen": cfg.ai_hint_seen,
        "enable_thinking": cfg.enable_thinking,
        "temperature": cfg.temperature,
        "max_tokens": cfg.max_tokens,
        "follow_up_max_tokens": cfg.follow_up_max_tokens,
        "excluded_processes": list(cfg.excluded_processes),
    }
    return update_user_config(payload, config_file=root / "data" / "config.json")


def update_user_config(changes: dict, *, config_file: Path = USER_CONFIG_FILE) -> Path:
    """Merge preferences into the current file and publish a complete JSON document."""
    config_file.parent.mkdir(parents=True, exist_ok=True)
    saved = {"_note": CONFIG_RESTART_NOTE}
    if config_file.exists():
        saved.update(json.loads(config_file.read_text(encoding="utf-8")))
    if saved.get("_note") == CONFIG_RESTART_NOTE.replace(APP_NAME, LEGACY_NAME):
        saved["_note"] = CONFIG_RESTART_NOTE
    saved.update(changes)
    _rename_instant_mode_setting(saved)
    with tempfile.NamedTemporaryFile(dir=config_file.parent, delete=False) as temp:
        path = Path(temp.name)
    try:
        path.write_text(json.dumps(saved, indent=2), encoding="utf-8")
        path.replace(config_file)
    finally:
        path.unlink(missing_ok=True)
    return config_file
