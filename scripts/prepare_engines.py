"""Prepare a single offline Windows x64 bundle for CPU and Vulkan."""

from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from scripts.download_llm import download_file, engine_archives
from src.config import PROJECT_ROOT
from src.gpu_check import BUNDLE, VERSION


CACHE = PROJECT_ROOT / ".cache"


def verified_file(name: str, url: str, digest: str) -> Path:
    path = CACHE / name
    if path.is_file() and sha256(path.read_bytes()).hexdigest() == digest:
        return path
    download_file(url, path, force=True)
    if sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Unexpected checksum for {name}")
    return path


def prepare_engines() -> None:
    # Upstream's Vulkan build is the CPU build plus ggml-vulkan.dll.
    archive = verified_file(*next(engine_archives("vulkan")))
    license_file = verified_file(
        f"llama-{VERSION}-LICENSE", f"https://raw.githubusercontent.com/ggml-org/llama.cpp/{VERSION}/LICENSE",
        "94f29bbed6a22c35b992c5c6ebf0e7c92f13b836b90f36f461c9cf2f0f1d010d",
    )
    with TemporaryDirectory(dir=CACHE) as folder:
        # PyInstaller otherwise scans nested DLLs and embeds duplicates at the root.
        package = Path(folder) / BUNDLE.name
        with ZipFile(archive) as source, ZipFile(package, "w", ZIP_DEFLATED) as target:
            for name in source.namelist():
                if name.endswith("-impl.dll") and name != "llama-server-impl.dll":
                    continue
                if name.endswith(".dll") or name.startswith("LICENSE") or name == "llama-server.exe":
                    target.writestr(name, source.read(name))
            for required in ("ggml-vulkan.dll", "ggml-cpu-x64.dll", "llama-server.exe", "llama-server-impl.dll"):
                if required not in target.namelist():
                    raise ValueError(f"Engine package is missing {required}")
            target.write(license_file, "LICENSE-llama.cpp")
            system = Path(os.environ["SystemRoot"]) / "System32"
            for name in ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
                target.write(system / name, name)
        package.replace(BUNDLE)


if __name__ == "__main__":
    prepare_engines()
