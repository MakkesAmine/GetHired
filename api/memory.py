"""Free memory, read before the models are loaded: a computer that has no room for them freezes
instead of failing."""

import ctypes
import os
import sys
from collections.abc import Callable
from pathlib import Path

ONNX_MIN_FREE_GB = 0.4  # the models run by ONNX Runtime take about 300 MB (core/runtime.py)
TORCH_MIN_FREE_GB = 3.5  # the PyTorch models (about 2.6 GB) and some room for the rest


def default_minimum() -> float:
    """What the models in use need: the PyTorch ones (GETHIRED_MODELS=torch) are ten times larger."""
    return TORCH_MIN_FREE_GB if os.environ.get("GETHIRED_MODELS") == "torch" else ONNX_MIN_FREE_GB


def limited_by(available_gb: float, limit: str, used: str) -> float:
    """A container may be allowed less memory than its computer has: what is left of its limit.
    `limit` and `used` are the texts of the container's files; "max" means no limit."""
    try:
        return min(available_gb, (int(limit) - int(used)) / 1024**3)
    except ValueError:
        return available_gb


def free_gb() -> float | None:
    """The physical memory that programs can still take, in GB. None where it cannot be read."""
    try:
        if sys.platform == "win32":
            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong),
                            ("total", ctypes.c_ulonglong), ("available", ctypes.c_ulonglong),
                            ("total_page_file", ctypes.c_ulonglong), ("free_page_file", ctypes.c_ulonglong),
                            ("total_virtual", ctypes.c_ulonglong), ("free_virtual", ctypes.c_ulonglong),
                            ("free_extended", ctypes.c_ulonglong)]

            status = Status()
            status.length = ctypes.sizeof(Status)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return None
            return status.available / 1024**3
        with open("/proc/meminfo", encoding="ascii") as meminfo:
            for line in meminfo:
                if line.startswith("MemAvailable:"):
                    available = int(line.split()[1]) / 1024**2
                    try:
                        cgroup = Path("/sys/fs/cgroup")
                        return limited_by(
                            available,
                            (cgroup / "memory.max").read_text(encoding="ascii").strip(),
                            (cgroup / "memory.current").read_text(encoding="ascii").strip(),
                        )
                    except OSError:
                        return available
    except (OSError, ValueError, AttributeError):
        return None
    return None


def require_free(minimum_gb: float, free: Callable[[], float | None] | None = None) -> None:
    """Stops the program with a clear message when less than `minimum_gb` is free."""
    if minimum_gb <= 0:
        return
    available = (free or free_gb)()  # looked up now, so a test can replace it
    if available is not None and available < minimum_gb:
        raise SystemExit(
            f"Only {available:.1f} GB of memory is free and at least {minimum_gb:g} GB is asked for the "
            "models. Close some programs, or start anyway with --min-free-gb 0."
        )
