"""Python bindings for the C++ metrics core (ctypes, no pybind11 needed).

The shared library is built from cpp/metrics.cpp by scripts/build_cpp.sh
and lives next to this package as libmetrics.so. Every call in this module
is a thin, typed wrapper over the C ABI declared in cpp/metrics.h.
"""
import ctypes
import json
import os

_LIB_NAME = "libmetrics.so"


def _load_library():
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(here, _LIB_NAME),
        os.path.join(os.path.dirname(here), _LIB_NAME),
        os.path.join(os.getcwd(), _LIB_NAME),
    ]
    for path in candidates:
        if os.path.exists(path):
            return ctypes.CDLL(path)
    raise FileNotFoundError(
        "libmetrics.so not found; run scripts/build_cpp.sh first. "
        f"Looked in: {candidates}"
    )


_lib = None


def _lib_handle():
    global _lib
    if _lib is None:
        _lib = _load_library()
        _lib.metrics_create.restype = ctypes.c_void_p
        _lib.metrics_create.argtypes = []
        _lib.metrics_destroy.argtypes = [ctypes.c_void_p]
        _lib.metrics_counter_inc.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_double]
        _lib.metrics_gauge_set.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_double]
        _lib.metrics_histogram_observe.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_double]
        _lib.metrics_timer_start.restype = ctypes.c_uint64
        _lib.metrics_timer_start.argtypes = [ctypes.c_void_p]
        _lib.metrics_timer_stop.argtypes = [ctypes.c_void_p, ctypes.c_uint64, ctypes.c_char_p]
        _lib.metrics_snapshot_json.restype = ctypes.c_void_p
        _lib.metrics_snapshot_json.argtypes = [ctypes.c_void_p]
        _lib.metrics_free_string.argtypes = [ctypes.c_void_p]
    return _lib


class Metrics:
    """A registry of counters, gauges, histograms and timers (C++ core)."""

    def __init__(self):
        lib = _lib_handle()
        self._ptr = lib.metrics_create()
        if not self._ptr:
            raise RuntimeError("metrics_create failed")

    def close(self):
        if self._ptr:
            _lib_handle().metrics_destroy(ctypes.c_void_p(self._ptr))
            self._ptr = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def counter_inc(self, name, value=1.0):
        _lib_handle().metrics_counter_inc(
            ctypes.c_void_p(self._ptr), name.encode(), float(value))

    def gauge_set(self, name, value):
        _lib_handle().metrics_gauge_set(
            ctypes.c_void_p(self._ptr), name.encode(), float(value))

    def histogram_observe(self, name, value):
        _lib_handle().metrics_histogram_observe(
            ctypes.c_void_p(self._ptr), name.encode(), float(value))

    def timer_start(self):
        return _lib_handle().metrics_timer_start(ctypes.c_void_p(self._ptr))

    def timer_stop(self, handle, name):
        _lib_handle().metrics_timer_stop(
            ctypes.c_void_p(self._ptr), int(handle), name.encode())

    def snapshot(self):
        """Return the registry snapshot as a parsed dict."""
        lib = _lib_handle()
        raw = lib.metrics_snapshot_json(ctypes.c_void_p(self._ptr))
        if not raw:
            raise RuntimeError("metrics_snapshot_json failed")
        try:
            text = ctypes.cast(raw, ctypes.c_char_p).value.decode()
        finally:
            lib.metrics_free_string(ctypes.c_void_p(raw))
        return json.loads(text)
