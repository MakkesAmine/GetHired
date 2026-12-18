"""How many threads to use. A container has a fraction of a processor, but its programs see every
core of the computer: the libraries then start far too many threads, which wait for each other.
Measured on a tenth of a core: the search of the skill index took 33 s with 16 threads, 0.8 s with
one. No library is needed to read this file, so it can run before numpy is loaded."""

import os
from math import ceil
from pathlib import Path

MAX_THREADS = 4  # more threads only cost memory: there are rarely more processors to use


def available_cpus(cpu_max: str | None, cores: int) -> int:
    """The threads worth using. A container shows every core of its host but may be allowed a
    fraction of one: `cpu_max` is what the container's limit file says ("quota period" or "max")."""
    try:
        quota, period = cpu_max.split() if cpu_max else ("max", "1")
        allowed = cores if quota == "max" else ceil(int(quota) / int(period))
    except (ValueError, AttributeError):
        allowed = cores
    return max(1, min(cores, allowed, MAX_THREADS))


def _cgroup_cpu_max() -> str | None:
    try:
        return Path("/sys/fs/cgroup/cpu.max").read_text(encoding="ascii").strip()
    except OSError:
        pass
    try:  # the older layout of the limits
        quota = Path("/sys/fs/cgroup/cpu/cpu.cfs_quota_us").read_text(encoding="ascii").strip()
        period = Path("/sys/fs/cgroup/cpu/cpu.cfs_period_us").read_text(encoding="ascii").strip()
        return f"{'max' if quota.startswith('-') else quota} {period}"
    except OSError:
        return None


def threads() -> int:
    """GETHIRED_THREADS if it is set, else what the processor limit of the container allows."""
    if (wanted := os.environ.get("GETHIRED_THREADS", "")).isdigit() and int(wanted) > 0:
        return int(wanted)
    cores = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count()
    return available_cpus(_cgroup_cpu_max(), cores or 1)


def limit_math_threads(environment=None) -> None:
    """Gives numpy's math libraries as many threads as the processor limit allows (they read these
    variables when numpy is loaded: this must run before). A value set by hand is kept."""
    environment = os.environ if environment is None else environment
    for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
        environment.setdefault(name, str(threads()))
