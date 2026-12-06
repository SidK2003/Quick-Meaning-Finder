"""Entry point for the standalone Windows executable."""

import ctypes
from pathlib import Path
import sys

from src.install_location import UNINSTALLER_NAME


if __name__ == "__main__":
    if Path(sys.executable).name.casefold() == UNINSTALLER_NAME.casefold():
        from src.uninstall import main
    else:
        from src.main import main
    # Restore normal Windows DLL lookup for the separately downloaded llama-server.
    ctypes.windll.kernel32.SetDllDirectoryW(None)
    # Report loader failures in setup instead of a separate Windows error dialog.
    ctypes.windll.kernel32.SetErrorMode(ctypes.windll.kernel32.GetErrorMode() | 0x0001 | 0x0002)
    raise SystemExit(main())
