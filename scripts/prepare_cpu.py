"""Build the offline Windows x64 server archive from a pinned llama.cpp release."""

from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from scripts.download_llm import download_file
from src.config import PROJECT_ROOT


CACHE = PROJECT_ROOT / ".cache"
VERSION = "b13171"


def verified_file(name: str, url: str, digest: str) -> Path:
    path = CACHE / name
    if path.is_file() and sha256(path.read_bytes()).hexdigest() == digest:
        return path
    download_file(url, path, force=True)
    if sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Unexpected checksum for {name}")
    return path


def prepare_cpu() -> None:
    name = f"llama-{VERSION}-bin-win-cpu-x64.zip"
    archive = verified_file(
        name, f"https://github.com/ggml-org/llama.cpp/releases/download/{VERSION}/{name}",
        "5d91f747a77f5418ba825ec7f6b7a51c31fdbada720a51ad6ba3c3982525fbef",
    )
    license_file = verified_file(
        f"llama-{VERSION}-LICENSE", f"https://raw.githubusercontent.com/ggml-org/llama.cpp/{VERSION}/LICENSE",
        "94f29bbed6a22c35b992c5c6ebf0e7c92f13b836b90f36f461c9cf2f0f1d010d",
    )
    with TemporaryDirectory(dir=CACHE) as folder:
        package = Path(folder) / "llama-cpu.zip"
        build_package(archive, license_file, package)
        package.replace(CACHE / "llama-cpu.zip")


def build_package(archive: Path, license_file: Path, package: Path) -> None:
    with ZipFile(archive) as source, ZipFile(package, "w", ZIP_DEFLATED) as target:
        for filename in source.namelist():
            if filename.endswith("-impl.dll") and filename != "llama-server-impl.dll":
                continue
            if filename.endswith(".dll") or filename.startswith("LICENSE") or filename == "llama-server.exe":
                target.writestr(filename, source.read(filename))
        target.write(license_file, "LICENSE-llama.cpp")
        # Ship the x64 VC++ runtime app-local so first use works offline.
        system = Path(os.environ["SystemRoot"]) / "System32"
        for filename in ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
            target.write(system / filename, filename)


if __name__ == "__main__":
    prepare_cpu()
