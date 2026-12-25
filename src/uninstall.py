"""Uninstall the registered standalone Windows app for the current user."""

from base64 import b64encode
import ctypes
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from scripts.download_llm import MODEL_PRESETS
from scripts.stop_app import stop_bundled_server

from .branding import APP_NAME
from .autostart import set_autostart
from .install_location import (
    RETAINED_CONFIG, UNINSTALLER_NAME, forget_install_folder, installed_executable,
    installed_folder, remove_desktop_shortcuts,
)
from .single_instance import SingleInstanceLock


TITLE = f"Uninstall {APP_NAME}"


def _managed_path(root: Path, relative: str) -> Path:
    path = root / relative
    if path.resolve() != path or not path.is_relative_to(root):
        raise OSError(f"The installation contains a redirected path: {path}")
    return path


def _remove_app_files(root: Path, *, keep_settings: bool) -> None:
    files = [
        "data/app.log", "data/ai-setup.log", "data/llama-server.log", "data/app.pid", "data/engine-error.txt",
        "data/cache.db", "data/cache.db-wal", "data/cache.db-shm", "data/cache.db-journal",
    ]
    config = _managed_path(root, "data/config.json")
    retained = _managed_path(root, RETAINED_CONFIG)
    if keep_settings:
        if config.exists() and retained.exists():
            raise FileExistsError("A saved settings backup already exists. Move it before uninstalling.")
    else:
        files.append("data/config.json")
        for model in MODEL_PRESETS.values():
            model_file = f"models/{model['filename']}"
            files.extend((model_file, f"{model_file}.part"))
    owned_files = [_managed_path(root, name) for name in files]
    runtime = _managed_path(root, "runtime/llama")
    temporary = _managed_path(root, ".cache/tmp")
    executable = _managed_path(root, installed_executable(root).name)
    parents = [_managed_path(root, name) for name in ("data", "models", "runtime", ".cache")]

    if runtime.is_dir():
        for folder in ("runtime/llama", "runtime/llama/cpu", "runtime/llama/cuda", "runtime/llama/vulkan"):
            server = _managed_path(root, f"{folder}/llama-server.exe")
            if server.is_file():
                stop_bundled_server(server)
    # PyInstaller's bootloader can keep its executable open briefly after the app lets go of its lock.
    deadline = time.monotonic() + 5
    while True:
        try:
            executable.unlink(missing_ok=True)
            break
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.15)
    if keep_settings and config.is_file():
        # Inactive config keeps a subsequent installer on the setup path.
        config.rename(retained)
    for path in owned_files:
        path.unlink(missing_ok=True)
    if not keep_settings and runtime.is_dir():
        shutil.rmtree(runtime)
    if temporary.is_dir():
        bundle_dir = Path(getattr(sys, "_MEIPASS", temporary.parent)).resolve()
        if bundle_dir.is_relative_to(temporary):
            # The bootloader removes its own extraction directory when it exits.
            for path in temporary.iterdir():
                if path == bundle_dir:
                    continue
                if path.is_dir() and path.resolve() == path:
                    shutil.rmtree(path)
                elif not path.is_dir():
                    path.unlink()
        else:
            shutil.rmtree(temporary)
    for path in parents:
        if path.is_dir() and not any(path.iterdir()):
            path.rmdir()


def _remove_uninstaller_on_exit(root: Path, uninstaller: Path) -> subprocess.Popen:
    # Windows keeps the running executable open. A hidden helper deletes it after the bootloader exits.
    cleanup = r"""
$root = [IO.Path]::GetFullPath($env:QMF_UNINSTALL_ROOT)
$target = [IO.Path]::GetFullPath($env:QMF_UNINSTALL_FILE)
if ([IO.Path]::GetDirectoryName($target) -ine $root -or [IO.Path]::GetFileName($target) -ine 'Uninstall.exe') { exit 1 }
Wait-Process -Id ([int]$env:QMF_UNINSTALL_PID) -ErrorAction SilentlyContinue
for ($attempt = 0; $attempt -lt 40; $attempt++) {
    $folder = Get-Item -LiteralPath $root -ErrorAction SilentlyContinue
    if (!$folder -or ($folder.Attributes -band [IO.FileAttributes]::ReparsePoint)) { exit }
    try {
        [IO.File]::Delete($target)
        break
    } catch [IO.IOException], [UnauthorizedAccessException] {
        Start-Sleep -Milliseconds 250
    }
}
if (![IO.File]::Exists($target)) {
    foreach ($folder in @('.cache\tmp', '.cache', '')) {
        $path = Join-Path $root $folder
        try { [IO.Directory]::Delete($path, $false) } catch [IO.IOException], [UnauthorizedAccessException] {}
    }
}
"""
    powershell = Path(os.environ["SystemRoot"]) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    env = dict(os.environ, QMF_UNINSTALL_ROOT=str(root), QMF_UNINSTALL_FILE=str(uninstaller), QMF_UNINSTALL_PID=str(os.getpid()))
    return subprocess.Popen(
        [str(powershell), "-NoProfile", "-NonInteractive", "-EncodedCommand", b64encode(cleanup.encode("utf-16le")).decode("ascii")],
        cwd=powershell.parent,
        env=env,
        creationflags=subprocess.CREATE_NO_WINDOW,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _message(text: str, flags: int) -> int:
    return ctypes.windll.user32.MessageBoxW(None, text, TITLE, flags)


def main() -> int:
    folder = installed_folder()
    uninstaller = Path(sys.executable).resolve()
    if folder is None or uninstaller != folder.resolve() / UNINSTALLER_NAME:
        _message(f"Open Uninstall.exe from the registered {APP_NAME} installation folder.", 0x10)
        return 1
    root = uninstaller.parent
    if _message(
        f"Remove {APP_NAME} from this folder?\n\n{root}\n\n"
        "This removes the app and cached explanations. Saved Terms and external models stay on disk. "
        "You can choose what to do with downloaded models and settings next.",
        0x134,  # Yes/No, warning, default to No
    ) != 6:  # IDYES
        return 0

    choice = _message(
        "Keep downloaded models and settings for a future installation?\n\n"
        "Yes keeps them and the AI engine in this folder.\n"
        "No deletes downloaded presets, settings and the AI engine.\n"
        "Cancel leaves the app installed.",
        0x23,  # Yes/No/Cancel, default Yes
    )
    if choice not in (6, 7):
        return 0
    keep_settings = choice == 6
    lock = SingleInstanceLock(None)
    try:
        if not lock.acquire_after_shutdown():
            raise OSError(f"Choose Exit from the {APP_NAME} tray menu, then run Uninstall.exe again.")
        app_file = installed_executable(root)
        _remove_app_files(root, keep_settings=keep_settings)
        forget_install_folder(root)

        remaining = []
        for label, cleanup in (
            ("Windows startup entry", lambda: set_autostart(False, executable=folder / app_file.name)),
            ("Desktop shortcut", lambda: remove_desktop_shortcuts(app_file)),
            (UNINSTALLER_NAME, lambda: _remove_uninstaller_on_exit(root, uninstaller)),
        ):
            try:
                cleanup()
            except (OSError, ImportError) as error:
                remaining.append(f"{label} ({error})")
        if remaining:
            items = "\n".join(remaining)
            _message(f"The app and its installation record were removed. These items still need cleanup.\n\n{items}", 0x30)
            return 1
        detail = f"\n\nTo reuse your settings and models, reinstall in this folder:\n{root}" if keep_settings else ""
        _message(f"{APP_NAME} was uninstalled.{detail}", 0x40)
        return 0
    except (OSError, subprocess.CalledProcessError, ImportError) as error:
        _message(f"Uninstall could not finish.\n\n{error}", 0x10)
        return 1
    finally:
        lock.release()
