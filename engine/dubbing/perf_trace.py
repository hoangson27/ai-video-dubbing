"""Opt-in, numeric measurements for one benchmark request."""

import json
import os
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from pathlib import Path
from time import perf_counter_ns


_trace = ContextVar("performance_trace", default=None)


class Trace:
    def __init__(self):
        self.spans = {}
        self.counters = Counter()
        self.markers = {}

    def record(self, name, elapsed_ns):
        row = self.spans.setdefault(name, {"count": 0, "total_ns": 0, "max_ns": 0})
        row["count"] += 1
        row["total_ns"] += elapsed_ns
        row["max_ns"] = max(row["max_ns"], elapsed_ns)

    def document(self):
        return {
            "version": 1,
            "spans": self.spans,
            "counters": dict(self.counters),
            "markers_ns": self.markers,
        }


def current():
    return _trace.get()


@contextmanager
def capture(trace):
    token = _trace.set(trace)
    try:
        yield trace
    finally:
        _trace.reset(token)


@contextmanager
def span(name):
    trace = current()
    if trace is None:
        yield
        return
    start = perf_counter_ns()
    try:
        yield
    finally:
        trace.record(name, perf_counter_ns() - start)


def timed(name):
    def decorate(function):
        @wraps(function)
        def wrapped(*args, **kwargs):
            trace = current()
            if trace is None:
                return function(*args, **kwargs)
            start = perf_counter_ns()
            try:
                return function(*args, **kwargs)
            finally:
                trace.record(name, perf_counter_ns() - start)
        return wrapped
    return decorate


def count(name, value=1):
    trace = current()
    if trace is not None:
        trace.counters[name] += value


def maximum(name, value):
    trace = current()
    if trace is not None:
        trace.counters[name] = max(trace.counters[name], value)


def mark(name):
    trace = current()
    if trace is not None:
        trace.markers[name] = perf_counter_ns()


def destination(requested, data_dir):
    if not requested:
        return None
    path = Path(requested)
    if not path.is_absolute() or path.suffix.lower() != ".json":
        return None
    path = path.resolve()
    if path == data_dir or not path.is_relative_to(data_dir):
        return None
    return path


def write(trace, path):
    # A trace never replaces a file or changes the result of a request.
    with path.open("x", encoding="utf-8") as stream:
        json.dump(trace.document(), stream, allow_nan=False, indent=2)


def sample_process_peak():
    if os.name != "nt" or current() is None:
        return
    import ctypes
    from ctypes import wintypes

    class MemoryCounters(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in (
                "peak_working_set", "working_set", "peak_paged", "paged",
                "peak_nonpaged", "nonpaged", "pagefile", "peak_pagefile",
            )
        ]

    counters = MemoryCounters()
    counters.size = ctypes.sizeof(counters)
    read = ctypes.windll.psapi.GetProcessMemoryInfo
    read.argtypes = [wintypes.HANDLE, ctypes.POINTER(MemoryCounters), wintypes.DWORD]
    if read(wintypes.HANDLE(-1), ctypes.byref(counters), counters.size):
        count("cli.python_peak_working_set_bytes", counters.peak_working_set)
