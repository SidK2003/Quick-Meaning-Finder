"""Download llama-server and GGUF models using only the standard library."""

import argparse
import json
from hashlib import sha256
import shutil
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable


PROJECT_ROOT = Path(__file__).resolve().parent.parent

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import MODELS_DIR, RUNTIME_DIR  # noqa: E402
from src.gpu_check import BUNDLE, VERSION, detect_gpus, engine_backend  # noqa: E402

ENGINE_FILES = {
    "cpu": ("5d91f747a77f5418ba825ec7f6b7a51c31fdbada720a51ad6ba3c3982525fbef",),
    "vulkan": ("71436f810fce3195ce5f90603184cc14da31f5401c60d1624ef8c723ff74a0cd",),
    "cuda": (
        "eeb76673d161f9711eccc069628d922ed2e21447f9204908a8b51c48bf07207b",
        "8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6",
    ),
}


def verify_archive(path: Path, digest: str) -> None:
    checksum = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(chunk)
    if checksum.hexdigest() != digest:
        raise ValueError(f"Unexpected checksum for {path.name}")


def engine_archives(backend: str):
    suffix = "cuda-12.4" if backend == "cuda" else backend
    for index, digest in enumerate(ENGINE_FILES[backend]):
        prefix = "cudart-llama" if index else f"llama-{VERSION}"
        name = f"{prefix}-bin-win-{suffix}-x64.zip"
        yield name, f"https://github.com/ggml-org/llama.cpp/releases/download/{VERSION}/{name}", digest


# Curated GGUF models hosted on Hugging Face.
QWEN_9B = "qwen3.5-9b-q6-k"
MODEL_PRESETS = {
    "qwen3.5-2b": {
        "name": "Qwen3.5 2B",
        "repo": "unsloth/Qwen3.5-2B-GGUF",
        "filename": "Qwen3.5-2B-Q4_K_M.gguf",
        "description": "Smaller model with lower memory use (~1.28 GB download)",
    },
    "qwen3.5-4b": {
        "name": "Qwen3.5 4B",
        "repo": "unsloth/Qwen3.5-4B-GGUF",
        "filename": "Qwen3.5-4B-Q4_K_M.gguf",
        "description": "Larger model with higher memory use (~2.74 GB download)",
    },
    QWEN_9B: {
        "name": "Qwen3.5 9B Q6_K (Requires more resources)",
        "repo": "unsloth/Qwen3.5-9B-GGUF",
        "filename": "Qwen3.5-9B-Q6_K.gguf",
        "description": "7.46 GB download. Uses more RAM or VRAM while running and may be slow on CPU.",
    },
    "qwen3.5-0.8b": {
        "name": "Qwen3.5 0.8B",
        "repo": "unsloth/Qwen3.5-0.8B-GGUF",
        "filename": "Qwen3.5-0.8B-Q8_0.gguf",
        "description": "Ultra-lightweight (~0.8 GB) for smallest footprint",
    },
}

USER_AGENT = "QuickMeaningFinder-Downloader/1.0"
SETUP_MODEL_PRESETS = ("qwen3.5-2b", "qwen3.5-4b", QWEN_9B)
DownloadProgress = Callable[[str, int, int], None]


def fetch_text(url: str, accept: str = "text/html") -> str:
    """Fetch a text/HTML/JSON response from a URL using Python's stdlib."""
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": accept,
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8", errors="replace")


def fetch_json(url: str) -> dict | list:
    """Fetch and parse a JSON document from a URL using Python's stdlib."""
    return json.loads(fetch_text(url, accept="application/json"))


def download_file(
    url: str,
    destination: Path,
    force: bool = False,
    *,
    progress: DownloadProgress | None = None,
    expected_header: bytes = b"",
) -> Path:
    """
    Download `url` to `destination` safely.

    Writes first to a `.part` file and renames it only after completion so an
    interrupted download never leaves a corrupted half-finished file behind.
    """
    destination.parent.mkdir(parents=True, exist_ok=True)

    if destination.exists() and destination.stat().st_size > 0 and not force:
        size_mb = destination.stat().st_size / (1024 * 1024)
        print(f"[skip] Already exists: {destination.name} ({size_mb:.1f} MB)")
        return destination

    temp_file = destination.with_name(destination.name + ".part")
    if temp_file.exists():
        temp_file.unlink()

    print(f"[download] {url}")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})

    try:
        if progress is not None:
            progress(destination.name, 0, 0)
        with urllib.request.urlopen(request, timeout=60) as response:
            total_header = response.headers.get("Content-Length")
            total_bytes = int(total_header) if total_header and total_header.isdigit() else 0

            downloaded = 0
            chunk_size = 1024 * 256  # 256 KB chunks keep memory usage tiny

            with open(temp_file, "wb") as out_file:
                while True:
                    chunk = response.read(chunk_size)
                    if not chunk:
                        break
                    out_file.write(chunk)
                    downloaded += len(chunk)

                    if progress is not None:
                        progress(destination.name, downloaded, total_bytes)
                        continue
                    done_mb = downloaded / (1024 * 1024)
                    if total_bytes > 0:
                        total_mb = total_bytes / (1024 * 1024)
                        percent = (downloaded / total_bytes) * 100
                        print(
                            f"\r  -> {destination.name}: {percent:5.1f}% ({done_mb:.1f} / {total_mb:.1f} MB)",
                            end="",
                            flush=True,
                        )
                    else:
                        print(f"\r  -> {destination.name}: {done_mb:.1f} MB", end="", flush=True)

        if not downloaded or (total_bytes and downloaded != total_bytes):
            raise IOError(f"Incomplete download of {destination.name}.")
        if expected_header:
            with temp_file.open("rb") as contents:
                if contents.read(len(expected_header)) != expected_header:
                    raise ValueError(f"Downloaded {destination.name} is not a valid GGUF file.")
        if progress is None:
            print()
        temp_file.replace(destination)
        return destination

    except Exception:
        if temp_file.exists():
            temp_file.unlink()
        raise


def extract_zip_flat_into(zip_path: Path, target_dir: Path) -> None:
    """
    Extract files from `zip_path` into `target_dir`.

    Preserves only filenames so `llama-server.exe` and all `.dll` files sit
    side-by-side directly inside `runtime/llama/`.
    """
    target_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            if member.is_dir():
                continue

            filename = Path(member.filename).name
            if not filename:
                continue

            dest_path = target_dir / filename
            with zf.open(member, "r") as src, open(dest_path, "wb") as dst:
                shutil.copyfileobj(src, dst)


def resolve_backend(requested: str) -> str:
    if requested != "auto":
        return requested
    devices = detect_gpus()
    return devices[0].backend if devices and not devices[0].integrated else "cpu"


def download_llama_server(
    force: bool = False,
    backend: str = "auto",
    *,
    progress: DownloadProgress | None = None,
    runtime_dir: Path | None = None,
) -> Path:
    """Download and extract llama-server.exe + runtime DLLs into runtime/llama/."""
    chosen_backend = resolve_backend(backend)
    if runtime_dir is None:
        runtime_dir = RUNTIME_DIR / chosen_backend
    server_exe = runtime_dir / "llama-server.exe"
    if server_exe.is_file() and not force and engine_backend(server_exe) == chosen_backend:
        return server_exe

    runtime_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=runtime_dir.parent) as folder:
        staging = Path(folder)
        new_runtime = staging / "llama"
        for name, url, digest in engine_archives(chosen_backend):
            archive = staging / name
            download_file(url, archive, progress=progress)
            verify_archive(archive, digest)
            extract_zip_flat_into(archive, new_runtime)
            archive.unlink()

        if not (new_runtime / server_exe.name).is_file():
            raise FileNotFoundError("The downloaded runtime does not contain llama-server.exe.")

        previous_runtime = staging / "previous"
        if runtime_dir.exists():
            runtime_dir.rename(previous_runtime)
        try:
            new_runtime.rename(runtime_dir)
        except OSError:
            if previous_runtime.exists():
                previous_runtime.rename(runtime_dir)
            raise

    print(f"[ok] llama-server ready at: {server_exe}")
    return server_exe


def verify_hf_file_exists(repo: str, filename: str) -> None:
    """Verify via Hugging Face API that the target GGUF filename exists in the repo."""
    api_url = f"https://huggingface.co/api/models/{repo}"
    metadata = fetch_json(api_url)
    siblings = {item.get("rfilename") for item in metadata.get("siblings", [])}
    if filename not in siblings:
        raise FileNotFoundError(
            f"File '{filename}' was not found in Hugging Face repo '{repo}'."
        )


def download_model(
    preset_key: str,
    force: bool = False,
    *,
    progress: DownloadProgress | None = None,
    models_dir: Path | None = None,
) -> Path:
    """Download the selected GGUF model into the app's models folder."""
    preset = MODEL_PRESETS[preset_key]
    repo = preset["repo"]
    filename = preset["filename"]
    dest = (MODELS_DIR if models_dir is None else models_dir) / filename

    print(f"\n=== Step 2/2: Model ({preset_key}) ===")
    print(f"Repo: {repo}")
    print(f"Info: {preset['description']}")

    if not dest.exists() or force:
        verify_hf_file_exists(repo, filename)

    url = f"https://huggingface.co/{repo}/resolve/main/{filename}"
    download_file(url, dest, force=force, progress=progress, expected_header=b"GGUF")
    print(f"[ok] Model ready at: {dest}")
    return dest


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Download llama-server and a GGUF model into this project."
    )
    parser.add_argument(
        "--model",
        choices=list(MODEL_PRESETS.keys()),
        default="qwen3.5-2b",
        help="Which model preset to download (default: qwen3.5-2b)",
    )
    parser.add_argument(
        "--backend",
        choices=["auto", "cuda", "vulkan", "cpu"],
        default="auto",
        help="Runtime backend to download (default: auto-detect GPU)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-download even if files already exist",
    )
    parser.add_argument(
        "--skip-server",
        action="store_true",
        help="Only download the GGUF model (skip llama-server)",
    )
    parser.add_argument(
        "--skip-model",
        action="store_true",
        help="Only download llama-server (skip the GGUF model)",
    )
    args = parser.parse_args()

    try:
        if not args.skip_server:
            if args.backend == "auto" and not BUNDLE.is_file():
                # A fresh source checkout needs the Vulkan probe to discover Radeon GPUs.
                from scripts.prepare_engines import prepare_engines
                prepare_engines()
            backend = resolve_backend(args.backend)
            if args.force:
                download_llama_server(force=True, backend=backend)
            else:
                from src.ai_setup import prepare_engine
                prepare_engine(PROJECT_ROOT, backend, print)
        if not args.skip_model:
            download_model(args.model, force=args.force)
    except urllib.error.HTTPError as err:
        print(f"\n[error] HTTP error {err.code}: {err.reason}", file=sys.stderr)
        return 1
    except urllib.error.URLError as err:
        print(f"\n[error] Network error: {err.reason}", file=sys.stderr)
        return 1
    except Exception as err:
        print(f"\n[error] {err}", file=sys.stderr)
        return 1

    print("\nAll downloads finished cleanly inside this project folder!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
