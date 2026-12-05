"""
gpu_check.py — Lightweight NVIDIA GPU & CUDA runtime detection for Windows.

Used at setup time (choosing CUDA vs CPU llama-server build) and at runtime
(automatically falling back to CPU mode with a clear notice when no compatible
NVIDIA GPU or CUDA backend is available).
"""

import ctypes
from dataclasses import dataclass
from pathlib import Path
import subprocess
import sys


@dataclass(frozen=True)
class GpuCheckResult:
    """Result of probing the system for a usable NVIDIA CUDA GPU."""

    has_nvidia_gpu: bool
    gpu_name: str | None
    source: str


def _detect_via_nvcuda() -> GpuCheckResult | None:
    """Fast (~15 ms) in-process probe using the NVIDIA driver's nvcuda.dll."""
    try:
        nvcuda = ctypes.WinDLL("nvcuda.dll")
    except OSError:
        return None

    try:
        if nvcuda.cuInit(0) != 0:
            return None

        count = ctypes.c_int(0)
        if nvcuda.cuDeviceGetCount(ctypes.byref(count)) != 0 or count.value <= 0:
            return None

        device = ctypes.c_int(0)
        if nvcuda.cuDeviceGet(ctypes.byref(device), 0) != 0:
            return GpuCheckResult(True, "NVIDIA GPU", "nvcuda")

        name_buf = ctypes.create_string_buffer(256)
        if nvcuda.cuDeviceGetName(name_buf, len(name_buf), device) == 0:
            decoded = name_buf.value.decode("utf-8", errors="replace").strip()
            return GpuCheckResult(True, decoded or "NVIDIA GPU", "nvcuda")

        return GpuCheckResult(True, "NVIDIA GPU", "nvcuda")
    except Exception:
        return None


def _detect_via_nvidia_smi() -> GpuCheckResult | None:
    """Fallback probe via nvidia-smi (silent, no console flash)."""
    creation_flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=3.0,
            creationflags=creation_flags,
        )
        if proc.returncode == 0:
            lines = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
            if lines:
                return GpuCheckResult(True, lines[0], "nvidia-smi")
    except Exception:
        pass
    return None


def detect_nvidia_gpu() -> GpuCheckResult:
    """Detect whether this Windows machine has a working NVIDIA GPU."""
    via_dll = _detect_via_nvcuda()
    if via_dll is not None:
        return via_dll

    via_smi = _detect_via_nvidia_smi()
    if via_smi is not None:
        return via_smi

    return GpuCheckResult(has_nvidia_gpu=False, gpu_name=None, source="none")


def has_cuda_backend(server_exe: Path) -> bool:
    """Return True if the bundled llama-server folder includes CUDA backend DLLs."""
    server_dir = server_exe.parent
    return (server_dir / "ggml-cuda.dll").exists()
