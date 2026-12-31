"""Measure first display, last-page navigation and process peak working set on Windows."""
import argparse
import ctypes
import json
import os
from pathlib import Path
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
parser = argparse.ArgumentParser()
parser.add_argument("file", type=Path)
parser.add_argument("--source-root", type=Path, default=Path(__file__).resolve().parents[1] / "src")
args = parser.parse_args()
sys.path.insert(0, str(args.source_root.resolve()))
from PySide6.QtWidgets import QApplication
from tifviewer.main import MainWindow


class MemoryCounters(ctypes.Structure):
    _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong)] + [
        (name, ctypes.c_size_t) for name in (
            "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
            "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
            "PagefileUsage", "PeakPagefileUsage",
        )
    ]


def peak_mb():
    counters = MemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    kernel = ctypes.windll.kernel32
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    psapi = ctypes.windll.psapi
    psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]
    if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
        raise OSError("GetProcessMemoryInfo failed")
    return round(counters.PeakWorkingSetSize / 1024**2, 1)


app = QApplication([])
window = MainWindow()
window.show()


def wait_for(condition):
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        app.processEvents()
        if condition():
            return
        time.sleep(0.005)
    raise TimeoutError("Display timed out")


def displayed():
    item = window.image_view.image_item
    return item is not None and (not hasattr(item, "_cache") or item._cache is not None)


start = time.perf_counter()
window.load_file(str(args.file.resolve()))
wait_for(displayed)
window.image_view.viewport().repaint()
first = time.perf_counter()
wait_for(lambda: window.thumbnail_completed + window.thumbnail_failed == window.page_count)
thumbs = time.perf_counter()
flip_ms = None
if window.page_count > 1:
    old = window.image_view.image_item
    flip_start = time.perf_counter()
    window.load_page(window.page_count - 1)
    wait_for(lambda: window.image_view.image_item is not old and displayed())
    flip_ms = round((time.perf_counter() - flip_start) * 1000)
result = {"file": args.file.name, "first_ms": round((first-start)*1000),
          "thumbnails_ms": round((thumbs-start)*1000), "last_page_ms": flip_ms,
          "peak_working_set_mib": peak_mb(), "thumbnail_errors": window.thumbnail_failed}
window.close()
print(json.dumps(result))
