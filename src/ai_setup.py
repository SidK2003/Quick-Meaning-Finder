"""Prepare a candidate AI configuration before committing it to QMF."""

from contextlib import closing
from dataclasses import replace
from pathlib import Path
import socket
import subprocess
from tempfile import TemporaryDirectory
from threading import Event
from typing import Callable

from scripts.download_llm import MODEL_PRESETS, download_llama_server, download_model, extract_zip_flat_into

from .config import AppConfig, IS_FROZEN, PROJECT_ROOT
from .gpu_check import has_cuda_backend
from .llm_client import LlamaClient
from .llm_server import LlamaServerManager


CPU_ARCHIVE = PROJECT_ROOT / ("assets" if IS_FROZEN else ".cache") / "llama-cpu.zip"
SERVER_NAME = "llama-server.exe"


class EngineDependencyError(RuntimeError):
    """Windows could not load a required DLL for the local engine."""


def check_engine(server_exe: Path, *, gpu: bool = False) -> None:
    options = ["--version", "--help"]
    if gpu:
        options.append("--list-devices")
    for option in options:
        result = subprocess.run(
            [str(server_exe), option], cwd=server_exe.parent, capture_output=True,
            text=True, errors="replace", timeout=15, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if (result.returncode & 0xFFFFFFFF) in (0xC0000135, 0xC0000139):
            raise EngineDependencyError(
                "Windows could not load a library needed by the local engine. "
                "Install Microsoft Visual C++ Redistributable (x64), then try again."
            )
        if result.returncode:
            raise RuntimeError(f"The local engine could not start (code {result.returncode}).")
        output = result.stdout + result.stderr
        if option == "--help":
            required = {"--reasoning", "--reasoning-budget", "--device", "--cache-prompt", "--no-webui"}
            if not required.issubset(output.replace(",", " ").split()):
                raise RuntimeError("This llama-server version lacks required options.")
        if option == "--list-devices" and "CUDA0:" not in output:
            raise RuntimeError("The engine could not access the NVIDIA GPU. Try CPU mode.")


def prepare_engine(root: Path, gpu: bool, report: Callable) -> Path:
    runtime = root / "runtime" / "llama"
    backend = "cuda" if gpu else "cpu"
    # Older installations keep their CPU or CUDA build directly in runtime/llama.
    for folder in (runtime / backend, runtime):
        server = folder / SERVER_NAME
        if not server.is_file() or (gpu and not has_cuda_backend(server)):
            continue
        try:
            check_engine(server, gpu=gpu)
            return server
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
            print(f"Cannot reuse {server}: {error}")

    runtime.mkdir(parents=True, exist_ok=True)
    target = runtime / backend
    with TemporaryDirectory(dir=runtime) as folder:
        staging = Path(folder)
        new = staging / "new"
        if not gpu and CPU_ARCHIVE.is_file():
            report("Installing the bundled CPU engine")
            extract_zip_flat_into(CPU_ARCHIVE, new)
        elif not gpu and IS_FROZEN:
            raise FileNotFoundError("The installer is missing its CPU engine.")
        else:
            report(f"Downloading the {backend.upper()} engine")
            download_llama_server(backend=backend, runtime_dir=new, progress=report)
        check_engine(new / SERVER_NAME, gpu=gpu)
        if gpu and not has_cuda_backend(new / SERVER_NAME):
            raise RuntimeError("The downloaded engine lacks CUDA support.")
        report("Finishing engine setup")
        previous = staging / "previous"
        if target.exists():
            target.rename(previous)
        try:
            new.rename(target)
        except OSError:
            if previous.exists():
                previous.rename(target)
            raise
    return target / SERVER_NAME


def probe_model(config: AppConfig, root: Path, cancelled: Event) -> None:
    # Probe on a separate local port without touching the user's configured port.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    probe = replace(config, host="127.0.0.1", port=port, log_path=root / "data" / "ai-setup.log")
    server = LlamaServerManager(probe)
    try:
        server.ensure_running(cancelled=cancelled)
        # Check generation without waiting for a long reply from a custom model.
        with closing(LlamaClient(probe).stream_explanation("sunrise", cancelled)) as tokens:
            if not any(token.strip() for token in tokens) and not cancelled.is_set():
                raise RuntimeError("The model returned an empty answer.")
    finally:
        server.shutdown()


def prepare_ai(
    config: AppConfig, root: Path, preset: str, local_path: Path, gpu: bool,
    report: Callable, cancelled: Event, *, relocate: Path | None = None,
) -> AppConfig:
    if preset == "skip":
        return replace(config, ai_enabled=False, gpu_layers=0)
    models = root / "models"
    path = local_path if preset == "local" else models / MODEL_PRESETS[preset]["filename"]
    candidate = replace(config, ai_enabled=True, model_path=path, gpu_layers=99 if gpu else 0)
    if not candidate.has_model():
        if preset == "local":
            raise ValueError("Choose a readable GGUF model file.")
        report("Preparing the model download")
        download_model(preset, force=True, progress=report, models_dir=models)
    report("Checking the AI engine")
    candidate.server_exe = prepare_engine(root, gpu, report)
    report("Testing the model with a short explanation")
    probe_model(candidate, root, cancelled)
    if cancelled.is_set():
        raise InterruptedError("Setup cancelled.")
    known = [item for item in config.known_models if item != relocate]
    if path not in known:
        known.append(path)
    candidate.known_models = tuple(known)
    return candidate
