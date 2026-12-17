"""Free memory, read before the models are loaded: they weigh about 2.6 GB on the processor, and a
computer that has no room for them freezes instead of failing."""

import ctypes
import sys
from collections.abc import Callable

PROCESSOR_MIN_FREE_GB = 3.5  # the models (about 2.6 GB) and some room for the rest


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
                    return int(line.split()[1]) / 1024**2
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
            f"Only {available:.1f} GB of memory is free and the models need about 2.6 GB "
            f"(at least {minimum_gb:g} GB is asked). Close some programs, or start anyway with --min-free-gb 0."
        )
