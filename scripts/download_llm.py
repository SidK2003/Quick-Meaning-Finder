"""
download_llm.py — Downloads llama-server (Windows CUDA + cudart DLLs) and a
lightweight GGUF model strictly into this project's `runtime/` and `models/`
directories so nothing is written to the C: drive.

Uses ONLY Python's built-in standard library (no external dependencies needed).
"""

import argparse
import json
import re
import shutil
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path


# ---------------------------------------------------------------------------
# Paths: Everything resolves relative to this project's root folder (D:\...)
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
RUNTIME_DIR = PROJECT_ROOT / "runtime" / "llama"
MODELS_DIR = PROJECT_ROOT / "models"
CACHE_TMP_DIR = PROJECT_ROOT / ".cache" / "tmp"

# Ensure Python's temp module also stays inside this project (never C:\Users\...)
CACHE_TMP_DIR.mkdir(parents=True, exist_ok=True)
tempfile.tempdir = str(CACHE_TMP_DIR)

# GitHub API endpoint listing recent official llama.cpp releases
# (We scan recent releases instead of `/latest` because tag-only releases like v1.1.1
# occasionally have empty asset lists.)
LLAMA_RELEASES_API = "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=10"

# Curated lightweight GGUF models hosted on Hugging Face.
# Qwen3.5-2B (Q4_K_M) gives the strongest balance of tiny size (~1.5 GB),
# sharp vocabulary/idiom quality, and reliable "Unknown term" adherence.
MODEL_PRESETS = {
    "qwen3.5-2b": {
        "repo": "unsloth/Qwen3.5-2B-GGUF",
        "filename": "Qwen3.5-2B-Q4_K_M.gguf",
        "description": "Best quality-to-size balance (~1.5 GB, ~1.8-2.2 GB VRAM active)",
    },
    "qwen3.5-0.8b": {
        "repo": "unsloth/Qwen3.5-0.8B-GGUF",
        "filename": "Qwen3.5-0.8B-Q8_0.gguf",
        "description": "Ultra-lightweight (~0.8 GB) for smallest footprint",
    },
}

USER_AGENT = "QuickMeaningFinder-Downloader/1.0"


def fetch_json(url: str) -> dict | list:
    """Fetch and parse a JSON document from a URL using Python's stdlib."""
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def download_file(url: str, destination: Path, force: bool = False) -> Path:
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

                    # Print a clean, single-line progress indicator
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

        print()  # Newline after progress finishes
        shutil.move(str(temp_file), str(destination))
        return destination

    except Exception:
        # Clean up partial file if anything fails
        if temp_file.exists():
            temp_file.unlink()
        raise


def select_cuda_release_assets(assets: list[dict]) -> tuple[dict, dict | None]:
    """
    Pick the matching Windows x64 CUDA binary zip and cudart DLL zip from
    llama.cpp release assets.

    Returns:
        (llama_bin_asset, cudart_asset_or_None)
    """
    # Regex captures the CUDA version tag (e.g., "12.4", "13.1") so we pair matching zips
    bin_pattern = re.compile(r"^llama-.*-bin-win-cuda-([0-9.]+)-x64\.zip$", re.IGNORECASE)
    cudart_pattern = re.compile(r"^cudart-llama-bin-win-cuda-([0-9.]+)-x64\.zip$", re.IGNORECASE)

    bin_by_cuda: dict[str, dict] = {}
    cudart_by_cuda: dict[str, dict] = {}

    for asset in assets:
        name = asset.get("name", "")
        if match := bin_pattern.match(name):
            bin_by_cuda[match.group(1)] = asset
        elif match := cudart_pattern.match(name):
            cudart_by_cuda[match.group(1)] = asset

    if not bin_by_cuda:
        raise RuntimeError(
            "Could not find any Windows x64 CUDA asset in the latest llama.cpp release."
        )

    # Prefer CUDA 12.x when available because it works smoothly across standard
    # NVIDIA drivers (including RTX 40-series) without requiring the newest toolkit.
    cuda_versions = sorted(
        bin_by_cuda.keys(),
        key=lambda v: [int(p) for p in v.split(".") if p.isdigit()],
    )
    preferred_12 = [v for v in cuda_versions if v.startswith("12.")]
    chosen_cuda = preferred_12[-1] if preferred_12 else cuda_versions[-1]

    return bin_by_cuda[chosen_cuda], cudart_by_cuda.get(chosen_cuda)


def extract_zip_flat_into(zip_path: Path, target_dir: Path) -> None:
    """
    Extract files from `zip_path` into `target_dir`.

    If the archive nests files inside a top-level subfolder, we preserve only the
    filenames so `llama-server.exe` and all `.dll` files sit side-by-side directly
    inside `runtime/llama/`.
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


def download_llama_server(force: bool = False) -> Path:
    """Download and extract llama-server.exe (CUDA) + runtime DLLs into runtime/llama/."""
    server_exe = RUNTIME_DIR / "llama-server.exe"
    if server_exe.exists() and not force:
        print(f"[skip] llama-server.exe already present at {server_exe}")
        return server_exe

    print("\n=== Step 1/2: Fetching latest llama.cpp Windows CUDA release info ===")
    releases = fetch_json(LLAMA_RELEASES_API)

    tag = None
    bin_asset = None
    cudart_asset = None

    for release in releases:
        if release.get("draft"):
            continue
        assets = release.get("assets", [])
        if not assets:
            continue
        try:
            bin_asset, cudart_asset = select_cuda_release_assets(assets)
            tag = release.get("tag_name", "unknown")
            break
        except RuntimeError:
            continue

    if not bin_asset:
        raise RuntimeError(
            "Could not find any Windows x64 CUDA build in recent llama.cpp releases."
        )
    print(f"Latest release: {tag}")
    print(f"Selected binary: {bin_asset['name']}")
    if cudart_asset:
        print(f"Selected CUDA runtime DLLs: {cudart_asset['name']}")

    # Download archives into local .cache/tmp, extract, then delete the zips to save disk space
    bin_zip = CACHE_TMP_DIR / bin_asset["name"]
    download_file(bin_asset["browser_download_url"], bin_zip, force=True)

    print(f"[extract] Extracting {bin_zip.name} -> {RUNTIME_DIR}")
    extract_zip_flat_into(bin_zip, RUNTIME_DIR)
    bin_zip.unlink(missing_ok=True)

    if cudart_asset:
        cudart_zip = CACHE_TMP_DIR / cudart_asset["name"]
        download_file(cudart_asset["browser_download_url"], cudart_zip, force=True)
        print(f"[extract] Extracting {cudart_zip.name} -> {RUNTIME_DIR}")
        extract_zip_flat_into(cudart_zip, RUNTIME_DIR)
        cudart_zip.unlink(missing_ok=True)

    if not server_exe.exists():
        raise FileNotFoundError(
            f"Extraction finished, but {server_exe} was not found!"
        )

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


def download_model(preset_key: str, force: bool = False) -> Path:
    """Download the selected GGUF model strictly into this project's `models/` folder."""
    preset = MODEL_PRESETS[preset_key]
    repo = preset["repo"]
    filename = preset["filename"]
    dest = MODELS_DIR / filename

    print(f"\n=== Step 2/2: Model ({preset_key}) ===")
    print(f"Repo: {repo}")
    print(f"Info: {preset['description']}")

    if not dest.exists() or force:
        verify_hf_file_exists(repo, filename)

    url = f"https://huggingface.co/{repo}/resolve/main/{filename}"
    download_file(url, dest, force=force)
    print(f"[ok] Model ready at: {dest}")
    return dest


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Download llama-server (CUDA) and lightweight GGUF model into this project."
    )
    parser.add_argument(
        "--model",
        choices=list(MODEL_PRESETS.keys()),
        default="qwen3.5-2b",
        help="Which model preset to download (default: qwen3.5-2b)",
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
            download_llama_server(force=args.force)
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
