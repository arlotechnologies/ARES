"""Measure fast-path routing time (text in, tool call out). Speech and tool execution are not included.

    python scripts/bench.py
"""
from __future__ import annotations

import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ares.router import Router          # noqa: E402
from ares.textutil import normalize     # noqa: E402
from ares.tools import build_registry   # noqa: E402
from tests.test_router import CATALOGUE, HINDI_TELUGU, VARIANTS  # noqa: E402


def main() -> None:
    router = Router(build_registry())
    phrases = [case[0] for case in CATALOGUE + VARIANTS + HINDI_TELUGU]
    for phrase in phrases:                      # warm up the pattern cache
        router.route(normalize(phrase))
    times = []
    for _ in range(50):
        for phrase in phrases:
            start = time.perf_counter()
            router.route(normalize(phrase))
            times.append((time.perf_counter() - start) * 1000)
    times.sort()
    print(f"phrases: {len(phrases)}   runs: {len(times)}")
    print(f"median: {statistics.median(times):.3f} ms   p95: {times[int(len(times) * 0.95)]:.3f} ms   "
          f"max: {times[-1]:.3f} ms")


if __name__ == "__main__":
    main()
