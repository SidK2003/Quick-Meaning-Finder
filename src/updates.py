"""User-initiated release checks and in-place Windows installer updates."""

import json
from pathlib import Path
import re
import shutil
import tempfile
import time
from tkinter import messagebox
from urllib.request import urlopen
import webbrowser

from .branding import APP_NAME
from . import __version__
from .config import AppConfig, update_user_config
from .install_location import UNINSTALLER_NAME, installed_executable

REPOSITORY = "SidK2003/Quick-Meaning-Finder"
TITLE = f"{APP_NAME} Update"


def version(value: str) -> tuple[int, ...]:
    if not re.fullmatch(r"v?\d+\.\d+\.\d+", value):
        raise ValueError("Expected a stable version number.")
    return tuple(map(int, value.removeprefix("v").split(".")))


def check_updates(popup) -> None:
    """Only contact GitHub when explicitly requested from the tray."""
    try:
        with urlopen(f"https://api.github.com/repos/{REPOSITORY}/releases/latest", timeout=10) as response:
            release = json.load(response)
        latest = release["tag_name"]
        newer = version(latest) > version(__version__)
    except (OSError, ValueError, KeyError, TypeError):
        popup.post_callback(lambda: messagebox.showerror(
            TITLE, "Could not check GitHub for updates. Please try again later.", parent=popup.root))
        return

    def show_result():
        if not newer:
            messagebox.showinfo(TITLE, f"You are up to date (v{__version__}).", parent=popup.root)
        elif messagebox.askyesno(
            TITLE, f"{latest} is available. You have v{__version__}.\n\n"
            "Open the GitHub release page to download the installer?", parent=popup.root,
        ):
            webbrowser.open(f"https://github.com/{REPOSITORY}/releases/tag/{latest}")

    popup.post_callback(show_result)


def upgrade(source: Path, folder: Path) -> Path:
    """Stage both binaries on the target volume. Commit settings last and roll back failures."""
    folder = folder.resolve()
    app = installed_executable(folder)
    config = folder / "data" / "config.json"
    targets = (folder / UNINSTALLER_NAME, app)
    for path in (*targets, config):
        if path.resolve() != path or path == source.resolve():
            raise OSError(f"Unsafe installation path: {path}")
    if not app.is_file():
        raise OSError("The installed app is missing. Check the installation folder.")
    previous = json.loads(config.read_text(encoding="utf-8"))
    if not isinstance(previous, dict):
        raise ValueError("Invalid installation settings.")
    if "installed_version" in previous and version(previous["installed_version"]) > version(__version__):
        raise ValueError("A newer version is already installed.")

    # Earlier installers persisted every default, even when never edited.
    changes = {"installed_version": __version__}
    if "selection_toggle_hotkey" not in previous:
        changes["selection_toggle_hotkey"] = AppConfig.selection_toggle_hotkey
    if "installed_version" not in previous:
        for key, old in (("max_tokens", 120), ("follow_up_max_tokens", 240),
                         ("context_size", 2048), ("idle_unload_seconds", 150)):
            if previous.get(key) == old:
                changes[key] = getattr(AppConfig, key)

    with tempfile.TemporaryDirectory(dir=folder, prefix=".update-") as tmp:
        stage = Path(tmp)
        for target in targets:
            shutil.copyfile(source, stage / target.name)
            if target.exists():
                shutil.copyfile(target, stage / (target.name + ".bak"))
        replaced = []
        try:
            for target in targets:
                deadline = time.monotonic() + 5
                while True:
                    try:
                        (stage / target.name).replace(target)
                        break
                    except PermissionError:
                        if time.monotonic() >= deadline:
                            raise
                        time.sleep(0.15)
                replaced.append(target)
            update_user_config(changes, config_file=config)
        except (OSError, ValueError):
            for target in reversed(replaced):
                backup = stage / (target.name + ".bak")
                if backup.exists():
                    backup.replace(target)
                else:
                    target.unlink()
            raise
    return app


def offer_upgrade(source: Path, folder: Path, lock) -> Path | None:
    """Run before normal startup so the installer never becomes the tray app."""
    try:
        config = json.loads((folder / "data" / "config.json").read_text(encoding="utf-8"))
        if not isinstance(config, dict):
            raise ValueError("Invalid installation settings.")
        current = config.get("installed_version", "Earlier build")
        if "installed_version" in config and version(current) > version(__version__):
            raise ValueError("A newer version is already installed.")
        if not installed_executable(folder).is_file():
            raise OSError("The installed app is missing. Check the installation folder.")
        if not messagebox.askokcancel(
            TITLE, f"Install {APP_NAME} {__version__}?\n\nInstalled: {current}\n{folder}\n\n"
            f"The app will close and restart as {APP_NAME}. Models, saved terms and custom settings will be kept. "
            "Open explanations will close. Save any you need first.", icon="info",
        ):
            return None
        if not lock.acquire_after_shutdown():
            raise OSError(f"Exit {APP_NAME} from its tray menu and run the installer again.")
        return upgrade(source, folder)
    except (OSError, ValueError, TypeError) as exc:
        messagebox.showerror(TITLE, f"Could not update {APP_NAME}.\n\n{exc}")
        return None
    finally:
        lock.release()
