"""
launch_app.py — Launches Quick Meaning Finder cleanly from any working directory.

Used by `start.bat`, Windows Auto-Start (registry Run key), and `onboarding.py`.
Ensures `PROJECT_ROOT` is on `sys.path`, `cwd` is `PROJECT_ROOT`, and temp/cache
paths stay strictly inside the project directory.
"""

import os
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    os.chdir(PROJECT_ROOT)
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))

    tmp_dir = PROJECT_ROOT / ".cache" / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    os.environ["TMP"] = str(tmp_dir)
    os.environ["TEMP"] = str(tmp_dir)

    from src.main import main as app_main

    return app_main()


if __name__ == "__main__":
    raise SystemExit(main())
