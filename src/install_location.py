"""Remember the Windows installation folder and place the executable there."""

import filecmp
from itertools import count
from pathlib import Path
import re
import shutil
import tempfile
import winreg


EXECUTABLE_NAME = "QMF.exe"
UNINSTALLER_NAME = "Uninstall.exe"
INSTALL_KEY = r"Software\QuickMeaningFinder"
INSTALL_VALUE = "InstallFolder"


def installed_executable(folder: Path) -> Path:
    """Keep pre-1.6 shortcuts and Run entries pointing to the same executable."""
    current = folder / EXECUTABLE_NAME
    legacy = folder / "QuickMeaningFinder.exe"
    return legacy if not current.exists() and legacy.is_file() else current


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
            name = "Quick Meaning Finder" if number == 1 else f"Quick Meaning Finder ({number})"
            path = Path(desktop) / f"{name}.lnk"
            shortcut = shell.CreateShortcut(str(path))
            if path.exists():
                if shortcut.TargetPath and Path(shortcut.TargetPath) == executable:
                    return path
                continue
            shortcut.TargetPath = str(executable)
            shortcut.WorkingDirectory = str(executable.parent)
            shortcut.Description = "Quick Meaning Finder"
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
        for path in Path(desktop).glob("Quick Meaning Finder*.lnk"):
            if not re.fullmatch(r"Quick Meaning Finder(?: \(\d+\))?\.lnk", path.name, re.IGNORECASE):
                continue
            try:
                target = shell.CreateShortcut(str(path)).TargetPath
            except COMError:
                continue
            if target and Path(target).resolve() == executable.resolve():
                path.unlink(missing_ok=True)
    except COMError as error:
        raise OSError("Windows could not check the desktop for Quick Meaning Finder shortcuts.") from error
