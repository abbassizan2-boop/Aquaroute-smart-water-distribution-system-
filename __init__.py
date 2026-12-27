"""Searching & sorting algorithms with built-in step recording."""

from __future__ import annotations

import gc
from time import perf_counter

from .catalog import CATALOG, ORDER
from .searching import binary_search, linear_search
from .sorting import (bubble_sort, heap_sort, insertion_sort, merge_sort,
                      quick_sort, selection_sort)
from .tracer import Counter, Recorder

FUNCS = {
    "linear": linear_search,
    "binary": binary_search,
    "bubble": bubble_sort,
    "selection": selection_sort,
    "insertion": insertion_sort,
    "merge": merge_sort,
    "quick": quick_sort,
    "heap": heap_sort,
}

SORTS = [k for k in ORDER if CATALOG[k]["kind"] == "sort"]
SEARCHES = [k for k in ORDER if CATALOG[k]["kind"] == "search"]


def is_sorted(a) -> bool:
    return all(a[i] <= a[i + 1] for i in range(len(a) - 1))


def run_counted(key, data, target=None, repeats=1, counter=None):
    """Run an algorithm with counting only; return ``(stats, result)``.

    ``time_us`` is the best of ``repeats`` wall-clock runs, in microseconds.
    It includes the cost of counting, which every algorithm pays per operation,
    so the numbers are comparable with each other (not with uninstrumented code).
    """
    func = FUNCS[key]
    best = None
    gc_was_on = gc.isenabled()
    gc.disable()                       # keep collector pauses out of the timing
    try:
        for _ in range(max(1, repeats)):
            t = (counter or Counter)(list(data))
            t0 = perf_counter()
            res = func(t, target)
            dt = (perf_counter() - t0) * 1e6
            if best is None or dt < best:
                best = dt
    finally:
        if gc_was_on:
            gc.enable()
    stats = {
        "comparisons": t.comparisons,
        "swaps": t.swaps,
        "writes": t.writes,
        "peak_aux": t.peak_aux,
        "time_us": round(best, 2),
    }
    return stats, (res if CATALOG[key]["kind"] == "search" else t.a)


def run_recorded(key, data, target=None, limit=40000):
    """Run an algorithm and record animation steps."""
    t = Recorder(list(data), limit=limit, target=target)
    res = FUNCS[key](t, target)
    return t, (res if CATALOG[key]["kind"] == "search" else t.a)


__all__ = ["CATALOG", "ORDER", "FUNCS", "SORTS", "SEARCHES", "Counter",
           "Recorder", "run_counted", "run_recorded", "is_sorted"]
