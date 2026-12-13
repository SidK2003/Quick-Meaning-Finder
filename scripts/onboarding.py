"""
onboarding.py — Interactive setup and preferences wizard run inside the terminal by `start.bat`.

Guides the user through:
1. Brief intro explaining how Quick Meaning Finder works.
2. Setting up `llama-server` (CUDA or CPU) in `runtime/` and showing the compute mode.
3. Choosing a local model and downloading it to `models/` if needed.
4. Saved preferences (Windows Auto-Start, Auto Floating Button, Instant Explain Mode) +
   letting the user know settings can be toggled anytime from the tray icon.
5. Launching the app silently into the system tray.
"""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys


PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.download_llm import MODEL_PRESETS, SETUP_MODEL_PRESETS, download_llama_server, download_model  # noqa: E402
from scripts.prepare_dictionary import prepare_dictionary  # noqa: E402
from scripts.stop_app import main as stop_running_app  # noqa: E402
from src.autostart import is_autostart_enabled, set_autostart  # noqa: E402
from src.config import DATA_DIR, MODELS_DIR, USER_CONFIG_FILE, load_config, save_user_config, update_user_config  # noqa: E402
from src.gpu_check import detect_nvidia_gpu, has_cuda_backend  # noqa: E402


ONBOARDED_MARKER = DATA_DIR / ".onboarded"


def _ask_yes_no(question: str, default: bool) -> bool:
    """Prompt for Yes/No cleanly, respecting default on Enter or EOF."""
    hint = "[Y/n]" if default else "[y/N]"
    while True:
        try:
            raw = input(f"{question} {hint}: ").strip().lower()
        except EOFError:
            return default
        if not raw:
            return default
        if raw in ("y", "yes"):
            return True
        if raw in ("n", "no"):
            return False
        print("  Please enter 'y' (yes) or 'n' (no).")


def _ask_model(current_path: Path) -> Path:
    print("--- AI Model ---")
    choices = {}
    for number, key in enumerate(SETUP_MODEL_PRESETS, start=1):
        preset = MODEL_PRESETS[key]
        print(f"  {number}) {preset['name']} - {preset['description']}")
        choices[str(number)] = MODELS_DIR / preset["filename"]

    options = "/".join(choices)
    while True:
        try:
            choice = input(f"Choose a model [{options}, Enter for {current_path.name}]: ").strip()
        except EOFError:
            return current_path
        if not choice:
            return current_path
        if choice in choices:
            return choices[choice]
        print(f"  Please enter one of {options}, or press Enter for the current model.")


def _launch_background() -> None:
    """Start Quick Meaning Finder detached in the system tray (zero console clutter)."""
    pythonw = PROJECT_ROOT / ".venv" / "Scripts" / "pythonw.exe"
    if not pythonw.exists():
        pythonw = PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"
    launch_script = PROJECT_ROOT / "scripts" / "launch_app.py"

    env = os.environ.copy()
    tmp_dir = str(PROJECT_ROOT / ".cache" / "tmp")
    env["TMP"] = tmp_dir
    env["TEMP"] = tmp_dir

    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW

    subprocess.Popen(
        [str(pythonw), str(launch_script)],
        cwd=str(PROJECT_ROOT),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
        close_fds=True,
    )


def run_onboarding(no_launch: bool = False) -> int:
    os.chdir(PROJECT_ROOT)
    cfg = load_config()

    if ONBOARDED_MARKER.exists():
        print("Quick Meaning Finder settings")
        print("Press Enter to keep each current choice.")
    else:
        print()
        print("=" * 68)
        print("  Quick Meaning Finder — First-Time Setup & Walkthrough")
        print("=" * 68)
        print("  What this app does:")
        print("  - Highlight any word, phrase, or sentence anywhere on Windows")
        print("    (browsers, PDFs, Word, VS Code, Notepad, etc.).")
        print("  - Click the floating 'Explain' button (or press Ctrl+Shift+Space)")
        print("    to get a fast, plain-English explanation right next to your cursor.")
        print("  - 100% local & private: everything stays strictly inside this folder:")
        print(f"      {PROJECT_ROOT}")
        print("=" * 68)
        print()

    print(f"All model and engine downloads are saved in {PROJECT_ROOT}.")
    prepare_dictionary()

    # 1. Set up the runtime and show the compute mode.
    if not cfg.server_exe.is_file():
        download_llama_server(backend="auto")
        if not cfg.server_exe.is_file():
            raise FileNotFoundError(f"Check the configured server path: {cfg.server_exe}")

    gpu = detect_nvidia_gpu()
    cuda_ready = has_cuda_backend(cfg.server_exe)

    print()
    print("--- Hardware Check ---")
    if gpu.has_nvidia_gpu and cuda_ready:
        print(f"  [GPU] Compatible NVIDIA GPU found: {gpu.gpu_name}")
        print(f"  Compute mode: {'Eco-GPU' if cfg.gpu_layers > 0 else 'CPU'}")
    else:
        print("  [CPU] Your selected model will run on the CPU because GPU acceleration is unavailable.")
        if not USER_CONFIG_FILE.exists():
            cfg.gpu_layers = 0

    # 2. Select and validate the model before saving the new path.
    print()
    previous_model = cfg.model_path
    cfg.model_path = _ask_model(previous_model)
    if not cfg.has_model():
        preset = next((key for key, info in MODEL_PRESETS.items()
                       if cfg.model_path == MODELS_DIR / info["filename"]), None)
        if preset is None:
            raise ValueError(f"Provide a GGUF model at {cfg.model_path} or update data/config.json.")
        print(f"[Setup] Downloading {cfg.model_path.name}...")
        download_model(preset, force=True)
        if not cfg.has_model():
            raise ValueError(f"Downloaded model has no GGUF header: {cfg.model_path}")
    print(f"   -> AI model: {cfg.model_path.name}")

    # 3. Review saved preferences
    print()
    print("--- Quick Preferences ---")
    print("  (Tip: After setup, right-click the blue magnifying-glass icon in your")
    print("   Windows system tray anytime to pause/resume features, switch GPU/CPU,")
    print("   unload VRAM, or edit settings.)")
    print()

    enable_autostart = _ask_yes_no(
        "1) Start Quick Meaning Finder automatically when Windows boots?\n"
        "   (Only the lightweight tray listener starts; the AI model stays unloaded)",
        default=is_autostart_enabled(PROJECT_ROOT),
    )
    try:
        set_autostart(enable_autostart, PROJECT_ROOT)
        print(f"   -> Windows Auto-Start: {'ENABLED' if enable_autostart else 'DISABLED'}")
    except PermissionError as err:
        print(f"   -> [warning] Could not update Windows Auto-Start registry entry ({err}).")
        enable_autostart = is_autostart_enabled(PROJECT_ROOT)
    print()

    enable_instant = _ask_yes_no(
        "2) Enable Instant Explain Mode? (Skips the 'Explain' button and pops up\n"
        "   explanations directly whenever you select text — toggleable in tray)",
        default=cfg.instant_explain_mode,
    )
    cfg.instant_explain_mode = enable_instant

    if enable_instant:
        enable_float = True
        print("   -> Instant Explain Mode: ON (direct popup)")
        print("   -> How to use: Select any text with your cursor, and the explanation will appear automatically.")
    else:
        print("   -> Instant Explain Mode: OFF")
        print()
        enable_float = _ask_yes_no(
            "3) Show the floating 'Explain' button automatically when you select text?\n"
            "   (You can toggle this anytime from the system tray icon)",
            default=cfg.auto_float_button,
        )
        if enable_float:
            print("   -> Auto Floating Button: ON")
            print("   -> How to use: Select any text with your cursor and click the 'Explain' button that pops up.")
        else:
            hotkey_hint = (
                f"default: {cfg.hotkey}"
                if cfg.hotkey.strip().lower() == "ctrl+shift+space"
                else f"current: {cfg.hotkey}"
            )
            print("   -> Auto Floating Button: PAUSED (hotkey only)")
            print(f"   -> How to use: Select any text with your cursor and press the hotkey ({hotkey_hint}).")
    cfg.auto_float_button = enable_float

    # Persist config + onboarding marker strictly inside data/
    if USER_CONFIG_FILE.exists():
        changes = {
            "auto_float_button": enable_float,
            "instant_explain_mode": enable_instant,
        }
        if cfg.model_path != previous_model:
            changes["model_path"] = cfg.model_path.relative_to(PROJECT_ROOT).as_posix()
        update_user_config(changes)
    else:
        save_user_config(cfg)
    ONBOARDED_MARKER.parent.mkdir(parents=True, exist_ok=True)
    ONBOARDED_MARKER.write_text(
        json.dumps(
            {
                "version": 1,
                "completed_at": datetime.now(timezone.utc).isoformat(),
                "gpu_detected": gpu.has_nvidia_gpu,
                "gpu_name": gpu.gpu_name,
                "autostart": enable_autostart,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    print()
    print(f"[Saved] Configuration written to {USER_CONFIG_FILE.relative_to(PROJECT_ROOT)}")

    if not no_launch:
        if cfg.pid_path.exists():
            print("[Restart] Stopping previous instance to apply updated settings...")
            if stop_running_app() != 0:
                return 1
        print("[Launch] Starting Quick Meaning Finder in the system tray...")
        _launch_background()
        print()
        print("All set! Look for the blue magnifying-glass icon in your Windows system tray.")
        print("Use end.bat anytime to stop the app completely.")

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Interactive first-run setup for Quick Meaning Finder")
    parser.add_argument(
        "--no-launch",
        action="store_true",
        help="Complete setup without launching the background tray app",
    )
    args, _unknown = parser.parse_known_args()
    try:
        return run_onboarding(no_launch=args.no_launch)
    except KeyboardInterrupt:
        print("\n[cancelled] Setup cancelled by user.")
        return 1
    except Exception as err:
        print(f"\n[error] Setup failed: {err}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
