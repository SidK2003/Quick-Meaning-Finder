"""Discover GPUs without loading graphics drivers into the tray process."""

from dataclasses import dataclass
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from .branding import APP_NAME
from .config import AppConfig, IS_FROZEN, PROJECT_ROOT, RUNTIME_DIR


VERSION = "b13171"
BUNDLE = PROJECT_ROOT / ("assets" if IS_FROZEN else ".cache") / f"llama-{VERSION}.zip"
SERVER_NAME = "llama-server.exe"


@dataclass(frozen=True)
class GPU:
    name: str
    device: str
    integrated: bool = False

    @property
    def backend(self) -> str:
        return "cuda" if self.device.startswith("CUDA") else "vulkan"


def engine_backend(server: Path) -> str:
    for backend in ("cuda", "vulkan"):
        if server.with_name(f"ggml-{backend}.dll").is_file():
            return backend
    return "cpu"


def parse_devices(output: str) -> list[GPU]:
    # Shared memory can exceed a dedicated card's VRAM. Use the driver's UMA
    # flag from verbose output, never the reported memory size or device order.
    uma = dict(re.findall(r"ggml_vulkan:\s*(\d+) = .*?\|\s*uma:\s*([01])", output))
    devices = []
    for device, name in re.findall(r"^\s*((?:CUDA|Vulkan)\d+): (.+?) \(\d+ MiB,", output, re.M):
        integrated = device.startswith("Vulkan") and uma.get(device[6:]) != "0"
        devices.append(GPU(name, device, integrated))
    return devices


def list_devices(server: Path) -> list[GPU]:
    result = subprocess.run(
        [str(server), "-v", "--list-devices"], cwd=server.parent, capture_output=True,
        text=True, errors="replace", timeout=8, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return parse_devices(result.stdout + "\n" + result.stderr) if result.returncode == 0 else []


def unpack_engine(folder: Path, backend: str) -> None:
    # A CPU launch must work even if initializing the Vulkan driver crashes.
    try:
        with ZipFile(BUNDLE) as archive:
            for name in archive.namelist():
                if backend == "cpu" and name == "ggml-vulkan.dll":
                    continue
                archive.extract(name, folder)
    except BadZipFile as error:
        raise OSError(f"The bundled AI engine is damaged. Reinstall {APP_NAME}.") from error


def vulkan_devices() -> list[GPU]:
    for server in (RUNTIME_DIR / "vulkan" / SERVER_NAME, RUNTIME_DIR / SERVER_NAME):
        if server.is_file() and engine_backend(server) == "vulkan":
            return list_devices(server)
    if BUNDLE.is_file():
        # Setup can discover GPUs before the user chooses an installation folder.
        with TemporaryDirectory() as temp:
            unpack_engine(Path(temp), "vulkan")
            return list_devices(Path(temp) / SERVER_NAME)
    return []


def detect_gpus() -> list[GPU]:
    try:
        devices = vulkan_devices()
    except (OSError, subprocess.TimeoutExpired):
        devices = []
    # CUDA is optional and downloaded only on request. Resolve the actual CUDA
    # ordinal against llama-server after installation, before starting a model.
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], capture_output=True,
            text=True, errors="replace", timeout=3, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        names = [n.strip() for n in result.stdout.splitlines() if n.strip()] if not result.returncode else []
    except (OSError, subprocess.TimeoutExpired):
        names = []
    cuda = [GPU(name, f"CUDA{i}") for i, name in enumerate(names)]
    if not cuda:
        for folder in (RUNTIME_DIR / "cuda", RUNTIME_DIR):
            server = folder / SERVER_NAME
            if server.is_file() and engine_backend(server) == "cuda":
                try:
                    cuda = list_devices(server)
                except (OSError, subprocess.TimeoutExpired):
                    pass
                break
    cuda_names = {card.name for card in cuda}
    devices = [gpu for gpu in devices if gpu.name not in cuda_names]
    return cuda + sorted(devices, key=lambda gpu: gpu.integrated)


def match_gpu(devices: list[GPU], name: str, device: str) -> GPU | None:
    # Ordinals may change after a reboot or driver update.
    matches = [gpu for gpu in devices if gpu.name == name]
    return next((gpu for gpu in matches if gpu.device == device), matches[0] if matches else None)


def preferred_gpu(config: AppConfig, devices: list[GPU]) -> GPU | None:
    if config.gpu_name:
        return match_gpu(devices, config.gpu_name, config.gpu_device)
    return next((gpu for gpu in devices if not gpu.integrated), None)
