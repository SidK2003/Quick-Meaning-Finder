"""
autostart.py — Windows Auto-Start management via HKCU Run registry key.

Registers the app under the current user's Windows startup entries. At sign-in,
the tray listener starts and loads the local model on the first uncached lookup.
"""

from pathlib import Path
import sys

from .config import IS_FROZEN, PROJECT_ROOT, REGISTERED_INSTALL_FOLDER

if sys.platform == "win32":
    import winreg
else:  # pragma: no cover
    winreg = None


RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_VALUE_NAME = "QuickMeaningFinder"


def get_autostart_command(project_root: Path | None = None, *, executable: Path | None = None) -> str:
    """Return the exact command registered for Windows startup."""
    if executable is not None:
        return f'"{executable}" --autostart'
    if IS_FROZEN:
        executable = Path(sys.executable)
        if REGISTERED_INSTALL_FOLDER is not None:
            from .install_location import EXECUTABLE_NAME

            installed_executable = REGISTERED_INSTALL_FOLDER / EXECUTABLE_NAME
            if installed_executable.is_file():
                executable = installed_executable
        return f'"{executable}" --autostart'
    root = (project_root or PROJECT_ROOT).resolve()
    pythonw_exe = root / ".venv" / "Scripts" / "pythonw.exe"
    if not pythonw_exe.exists():
        pythonw_exe = root / ".venv" / "Scripts" / "python.exe"
    launch_script = root / "scripts" / "launch_app.py"
    return f'"{pythonw_exe}" "{launch_script}" --autostart'


def is_autostart_enabled(project_root: Path | None = None, *, executable: Path | None = None) -> bool:
    """Return True if Windows Auto-Start is currently enabled for this project."""
    if winreg is None:
        return False

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, APP_VALUE_NAME)
    except OSError:
        return False

    if IS_FROZEN or executable is not None:
        return str(value).casefold() == get_autostart_command(executable=executable).casefold()
    root = (project_root or PROJECT_ROOT).resolve()
    launch_script = str((root / "scripts" / "launch_app.py").resolve()).lower()
    return launch_script in str(value).lower()


def set_autostart(enabled: bool, project_root: Path | None = None, *, executable: Path | None = None) -> bool:
    """Enable or disable Windows Auto-Start cleanly. Returns the resulting state."""
    if winreg is None:
        return False

    if enabled:
        cmd = get_autostart_command(project_root, executable=executable)
        try:
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                RUN_KEY_PATH,
                0,
                winreg.KEY_SET_VALUE,
            )
        except FileNotFoundError:
            key = winreg.CreateKeyEx(
                winreg.HKEY_CURRENT_USER,
                RUN_KEY_PATH,
                0,
                winreg.KEY_SET_VALUE,
            )
        with key:
            winreg.SetValueEx(key, APP_VALUE_NAME, 0, winreg.REG_SZ, cmd)
        return True

    if not is_autostart_enabled(project_root, executable=executable):
        return False

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            RUN_KEY_PATH,
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            winreg.DeleteValue(key, APP_VALUE_NAME)
    except FileNotFoundError:
        pass
    return False
