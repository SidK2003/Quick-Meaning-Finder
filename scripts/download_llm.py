"""Download llama-server and GGUF models using only the standard library."""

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
from typing import Callable


PROJECT_ROOT = Path(__file__).resolve().parent.parent

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import MODELS_DIR, RUNTIME_DIR  # noqa: E402
from src.gpu_check import detect_nvidia_gpu  # noqa: E402

# GitHub API endpoint + rate-limit-free HTML fallback for llama.cpp releases
LLAMA_RELEASES_API = "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=10"
LLAMA_RELEASES_HTML = "https://github.com/ggml-org/llama.cpp/releases"

# Curated GGUF models hosted on Hugging Face.
EXPERIMENTAL_MODEL = "qwen3.5-9b-q6-k"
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
    EXPERIMENTAL_MODEL: {
        "name": "Qwen3.5 9B Q6_K (Experimental)",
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
SETUP_MODEL_PRESETS = ("qwen3.5-2b", "qwen3.5-4b", EXPERIMENTAL_MODEL)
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


def select_cuda_release_assets(assets: list[dict]) -> tuple[dict, dict | None]:
    """Pick the matching Windows x64 CUDA binary zip and cudart DLL zip."""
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
            "Could not find any Windows x64 CUDA asset in the llama.cpp release."
        )

    cuda_versions = sorted(
        bin_by_cuda.keys(),
        key=lambda v: [int(p) for p in v.split(".") if p.isdigit()],
    )
    preferred_12 = [v for v in cuda_versions if v.startswith("12.")]
    chosen_cuda = preferred_12[-1] if preferred_12 else cuda_versions[-1]

    return bin_by_cuda[chosen_cuda], cudart_by_cuda.get(chosen_cuda)


def select_cpu_release_assets(assets: list[dict]) -> tuple[dict, dict | None]:
    """Pick the Windows x64 CPU binary zip (much smaller for non-NVIDIA PCs)."""
    cpu_pattern = re.compile(r"^llama-.*-bin-win-cpu-x64\.zip$", re.IGNORECASE)
    for asset in assets:
        name = asset.get("name", "")
        if cpu_pattern.match(name):
            return asset, None
    raise RuntimeError("Could not find any Windows x64 CPU asset in the llama.cpp release.")


def _fetch_releases_via_html() -> list[dict]:
    """Rate-limit-free fallback scraping GitHub release tags + expanded_assets."""
    releases_html = fetch_text(LLAMA_RELEASES_HTML)
    tags: list[str] = []
    for tag in re.findall(r"/ggml-org/llama\.cpp/releases/tag/(b\d+)", releases_html):
        if tag not in tags:
            tags.append(tag)
        if len(tags) >= 6:
            break

    results: list[dict] = []
    for tag in tags:
        expanded_url = f"https://github.com/ggml-org/llama.cpp/releases/expanded_assets/{tag}"
        expanded_html = fetch_text(expanded_url)
        hrefs = re.findall(
            r'href="(/ggml-org/llama\.cpp/releases/download/[^"]+\.zip)"',
            expanded_html,
        )
        assets = [
            {
                "name": href.rsplit("/", 1)[-1],
                "browser_download_url": f"https://github.com{href}",
            }
            for href in hrefs
        ]
        results.append({"tag_name": tag, "draft": False, "assets": assets})
    return results


def _get_recent_releases() -> list[dict]:
    """Try GitHub REST API first; fall back to HTML release scraping on 403/rate-limit."""
    try:
        return fetch_json(LLAMA_RELEASES_API)
    except urllib.error.HTTPError as err:
        if err.code in (403, 429):
            print("[info] GitHub API rate limit hit; using direct release page fallback...")
            return _fetch_releases_via_html()
        raise
    except Exception:
        return _fetch_releases_via_html()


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
    """Resolve 'auto' to 'cuda' if an NVIDIA GPU is detected, otherwise 'cpu'."""
    if requested in ("cuda", "cpu"):
        return requested
    gpu = detect_nvidia_gpu()
    if gpu.has_nvidia_gpu:
        print(f"[gpu-check] Detected NVIDIA GPU: {gpu.gpu_name} -> downloading CUDA build")
        return "cuda"
    print("[gpu-check] No compatible NVIDIA GPU found -> downloading lightweight CPU build")
    return "cpu"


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
        runtime_dir = RUNTIME_DIR
    server_exe = runtime_dir / "llama-server.exe"
    has_cuda = (runtime_dir / "ggml-cuda.dll").exists()

    if server_exe.is_file() and not force:
        if chosen_backend == "cpu" or has_cuda:
            print(f"[skip] llama-server.exe already present at {server_exe}")
            return server_exe
        print("[info] Upgrading existing CPU runtime to CUDA build for detected NVIDIA GPU...")

    print(f"\n=== Step 1/2: Fetching latest llama.cpp Windows ({chosen_backend.upper()}) release ===")
    releases = _get_recent_releases()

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
            if chosen_backend == "cuda":
                bin_asset, cudart_asset = select_cuda_release_assets(assets)
            else:
                bin_asset, cudart_asset = select_cpu_release_assets(assets)
            tag = release.get("tag_name", "unknown")
            break
        except RuntimeError:
            continue

    if not bin_asset:
        raise RuntimeError(
            f"Could not find any Windows x64 {chosen_backend.upper()} build in recent llama.cpp releases."
        )
    print(f"Latest release: {tag}")
    print(f"Selected binary: {bin_asset['name']}")
    if cudart_asset:
        print(f"Selected CUDA runtime DLLs: {cudart_asset['name']}")

    runtime_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=runtime_dir.parent) as folder:
        staging = Path(folder)
        new_runtime = staging / "llama"
        assets = (bin_asset, cudart_asset) if cudart_asset else (bin_asset,)
        for asset in assets:
            archive = staging / Path(asset["name"]).name
            download_file(asset["browser_download_url"], archive, progress=progress)
            print(f"[extract] Extracting {archive.name}")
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
        choices=["auto", "cuda", "cpu"],
        default="auto",
        help="Runtime backend to download (default: auto-detect NVIDIA GPU)",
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
            download_llama_server(force=args.force, backend=args.backend)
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
