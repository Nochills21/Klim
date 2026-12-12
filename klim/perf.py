from __future__ import annotations

import ctypes
import glob
import os
import sys
import threading
import time

BLAS_THREADS = 4
_STARTED = time.monotonic()
_LAST = [time.process_time(), time.perf_counter()]

_PROCESS_POWER_THROTTLING = 4
_EXECUTION_SPEED = 0x1
_IGNORE_TIMER_RESOLUTION = 0x4


def disable_power_throttling() -> bool:
    if sys.platform != "win32":
        return False
    try:
        from ctypes import wintypes

        class _State(ctypes.Structure):
            _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k32.SetProcessInformation.restype = wintypes.BOOL
        for mask in (_EXECUTION_SPEED | _IGNORE_TIMER_RESOLUTION, _EXECUTION_SPEED):
            st = _State(1, mask, 0)
            if k32.SetProcessInformation(k32.GetCurrentProcess(), _PROCESS_POWER_THROTTLING,
                                         ctypes.byref(st), ctypes.sizeof(st)):
                return True
        return False
    except Exception:
        return False


def limit_blas_threads(n: int = BLAS_THREADS) -> int | None:
    try:
        import numpy
        libs = os.path.join(os.path.dirname(numpy.__file__), os.pardir, "numpy.libs")
        for path in glob.glob(os.path.join(libs, "*openblas*")):
            lib = ctypes.CDLL(path)
            for setter, getter in (("scipy_openblas_set_num_threads64_", "scipy_openblas_get_num_threads64_"),
                                   ("openblas_set_num_threads", "openblas_get_num_threads")):
                if hasattr(lib, setter):
                    getattr(lib, setter)(int(n))
                    return int(getattr(lib, getter)()) if hasattr(lib, getter) else int(n)
    except Exception:
        pass
    return None


def rss_mb() -> float:
    """Resident memory of this process in MiB; 0.0 where unavailable."""
    if sys.platform != "win32":
        return 0.0
    try:
        class _Counters(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
            ]
        c = _Counters()
        c.cb = ctypes.sizeof(_Counters)
        k32 = ctypes.WinDLL("kernel32")
        psapi = ctypes.WinDLL("psapi")
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(_Counters), ctypes.c_ulong]
        psapi.GetProcessMemoryInfo.restype = ctypes.c_int
        if not psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(c), c.cb):
            return 0.0
        return c.WorkingSetSize / (1024 * 1024)
    except Exception:
        return 0.0


def system_snapshot() -> dict:
    """A cheap health line: CPU share since the last call, RAM, threads and uptime.

    Two Win32 calls and a counter read; safe to call from the UI timer.
    """
    cpu_s, wall = time.process_time(), time.perf_counter()
    dc, dw = cpu_s - _LAST[0], wall - _LAST[1]
    _LAST[0], _LAST[1] = cpu_s, wall
    pct = 100.0 * dc / dw if dw > 0 else 0.0
    return {"cpu_pct": round(pct, 1), "rss_mb": round(rss_mb(), 1),
            "threads": threading.active_count(), "cpus": os.cpu_count() or 1,
            "uptime_s": round(time.monotonic() - _STARTED)}


def tune_process() -> dict:
    return {"power_throttling_off": disable_power_throttling(), "blas_threads": limit_blas_threads()}
