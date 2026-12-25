"""Remember the Windows installation folder and place the executable there."""

import filecmp
from itertools import count
from pathlib import Path
import re
import shutil
import tempfile
import winreg

from .branding import APP_NAME, EXECUTABLE_NAME, LEGACY_LAUNCHERS, LEGACY_NAME

UNINSTALLER_NAME = "Uninstall.exe"
RETAINED_CONFIG = "data/txtsense-settings.json"
# Stable across upgrades, including installations on custom drives.
INSTALL_KEY = r"Software\QuickMeaningFinder"
INSTALL_VALUE = "InstallFolder"


def installed_executable(folder: Path) -> Path:
    """Preserve the exact target of existing shortcuts and startup commands."""
    candidates = (folder / name for name in (EXECUTABLE_NAME, *LEGACY_LAUNCHERS))
    matches = [path for path in candidates if path.exists()]
    if len(matches) > 1:
        raise OSError("Multiple app launchers found. Check the installation folder before continuing.")
    return matches[0] if matches else folder / EXECUTABLE_NAME


def has_retained_data(folder: Path) -> bool:
    return (folder / RETAINED_CONFIG).is_file() or (folder / "data" / "saved_terms.db").is_file()


def setup_destination(folder: Path) -> Path:
    """Browse normally selects a parent. Allow an exact retained installation too."""
    if has_retained_data(folder) or folder.name.casefold() == APP_NAME.casefold():
        return folder
    return folder / APP_NAME


def installed_folder() -> Path | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, INSTALL_KEY) as key:
            folder, kind = winreg.QueryValueEx(key, INSTALL_VALUE)
    except OSError:
        return None
    if kind == winreg.REG_SZ and Path(folder).is_absolute():
        return Path(folder)
    return None


def remember_install_folder(folder: Path) -> None:
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, INSTALL_KEY, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, INSTALL_VALUE, 0, winreg.REG_SZ, str(folder))


def forget_install_folder(folder: Path) -> None:
    """Remove the saved folder for this installation, if it is still registered."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, INSTALL_KEY, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
            registered, kind = winreg.QueryValueEx(key, INSTALL_VALUE)
            if kind == winreg.REG_SZ and Path(registered).resolve() == folder:
                winreg.DeleteValue(key, INSTALL_VALUE)
    except FileNotFoundError:
        pass


def install_executable(source: Path, target: Path, *, replace_existing: bool = False) -> Path:
    if source.resolve() == target.resolve():
        return target
    if target.exists():
        if target.is_file() and filecmp.cmp(source, target, shallow=False):
            return target
        if not replace_existing or not target.is_file():
            raise FileExistsError(f"{target.parent} already contains a different {target.name}. Choose another folder.")

    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as handle:
        temporary = Path(handle.name)
    try:
        shutil.copyfile(source, temporary)
        if replace_existing:
            temporary.replace(target)
        else:
            temporary.rename(target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def create_desktop_shortcut(executable: Path) -> Path:
    """Create a Windows desktop link to the installed app for the current user."""
    from comtypes import COMError
    from comtypes.client import CreateObject

    try:
        shell = CreateObject("WScript.Shell", dynamic=True)
        desktop = shell.SpecialFolders.Item("Desktop")
        if not desktop:
            raise FileNotFoundError("Windows could not find the user's desktop folder.")
        for number in count(1):
            name = APP_NAME if number == 1 else f"{APP_NAME} ({number})"
            path = Path(desktop) / f"{name}.lnk"
            shortcut = shell.CreateShortcut(str(path))
            if path.exists():
                if shortcut.TargetPath and Path(shortcut.TargetPath) == executable:
                    return path
                continue
            shortcut.TargetPath = str(executable)
            shortcut.WorkingDirectory = str(executable.parent)
            shortcut.Description = APP_NAME
            shortcut.Save()
            return path
    except COMError as error:
        raise OSError("Windows could not save the desktop shortcut.") from error


def remove_desktop_shortcuts(executable: Path) -> None:
    """Remove app-named desktop links that point to this installation."""
    from comtypes import COMError
    from comtypes.client import CreateObject

    try:
        shell = CreateObject("WScript.Shell", dynamic=True)
        desktop = shell.SpecialFolders.Item("Desktop")
        if not desktop:
            return
        labels = "|".join(map(re.escape, (APP_NAME, LEGACY_NAME)))
        for path in Path(desktop).glob("*.lnk"):
            if not re.fullmatch(rf"(?:{labels})(?: \(\d+\))?\.lnk", path.name, re.IGNORECASE):
                continue
            try:
                target = shell.CreateShortcut(str(path)).TargetPath
            except COMError:
                continue
            if target and Path(target).resolve() == executable.resolve():
                path.unlink(missing_ok=True)
    except COMError as error:
        raise OSError(f"Windows could not check the desktop for {APP_NAME} shortcuts.") from error
