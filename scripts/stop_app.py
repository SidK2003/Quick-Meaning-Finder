"""Stop the tray app by its shutdown event and clean up its bundled server."""

import os
from pathlib import Path
import subprocess
import sys
import time


PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import AppConfig
from src.single_instance import ShutdownSignal, SingleInstanceLock


def _stop_bundled_server() -> None:
    """Close any orphan running the exact bundled executable."""
    command = """
$ErrorActionPreference = 'Stop'
foreach ($server in (Get-Process -Name llama-server -ErrorAction SilentlyContinue)) {
    try {
        # Keep a handle to this process while checking its executable and stopping it.
        $null = $server.Handle
        if ($server.HasExited) { continue }
        if ($server.Path -eq $env:QMF_BUNDLED_SERVER) {
            $server.Kill()
            if (-not $server.WaitForExit(5000)) { throw 'Timed out stopping llama-server.' }
        }
    } catch [System.InvalidOperationException] {
        if (-not $server.HasExited) { throw }
    }
}
exit 0
"""
    env = dict(os.environ, QMF_BUNDLED_SERVER=str(AppConfig().server_exe.resolve()))
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", command],
        env=env, creationflags=subprocess.CREATE_NO_WINDOW, check=True,
    )


def main() -> int:
    # Holding the same lock as the app prevents a new launch during cleanup.
    # A stale PID is only metadata. It never identifies a process to kill.
    lock = SingleInstanceLock(AppConfig().pid_path)
    deadline = time.monotonic() + 12
    try:
        while not lock.acquire():
            ShutdownSignal.trigger()
            if time.monotonic() >= deadline:
                print("[error] The app still holds its lock. Try Exit from the tray.", file=sys.stderr)
                return 1
            time.sleep(0.15)
        _stop_bundled_server()
        print("[ok] Quick Meaning Finder is stopped.")
        return 0
    except (OSError, subprocess.CalledProcessError) as err:
        print(f"[error] Could not finish shutdown: {err}", file=sys.stderr)
        return 1
    finally:
        lock.release()


if __name__ == "__main__":
    raise SystemExit(main())
