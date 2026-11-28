#!/usr/bin/env python3
"""Measure the cost of the 1 Hz band update vs a full frame.

Runs the real renderer against a file sink, so it needs no framebuffer:

  python3 tools/measure_1hz.py --config config.json --seconds 60
"""
import argparse
import os
import resource
import sys
import time
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "..", "app")
sys.path.insert(0, APP)

import neo_display  # noqa: E402
from config import Config  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config")
    ap.add_argument("--seconds", type=int, default=60)
    args = ap.parse_args()

    cfg = Config(args.config)
    layout, size = neo_display.layout_for(cfg)
    when = datetime(2026, 11, 27, 14, 30)

    schedule, state, image = neo_display.frame(cfg, when, size, layout)
    print("layout %s %dx%d, state %s" % (layout, size[0], size[1], state))

    start_cpu = resource.getrusage(resource.RUSAGE_SELF)
    start = time.perf_counter()
    full_ms = []
    band_ms = []
    band_bytes = 0

    for tick in range(args.seconds):
        moment = when + timedelta(seconds=tick)
        mark = time.perf_counter()
        neo_display.frame(cfg, moment, size, layout)
        full_ms.append((time.perf_counter() - mark) * 1000)

        mark = time.perf_counter()
        _, (band, rect) = neo_display.band_frame(cfg, moment, layout)
        band_ms.append((time.perf_counter() - mark) * 1000)
        band_bytes += band.width * band.height * 4

    elapsed = time.perf_counter() - start
    end_cpu = resource.getrusage(resource.RUSAGE_SELF)

    def stats(values):
        return min(values), sum(values) / len(values), max(values)

    f_min, f_avg, f_max = stats(full_ms)
    b_min, b_avg, b_max = stats(band_ms)
    cpu = (end_cpu.ru_utime + end_cpu.ru_stime) - (start_cpu.ru_utime + start_cpu.ru_stime)

    print("full frame : %6.1f ms avg (min %.1f max %.1f)  ~%.1f MB/frame"
          % (f_avg, f_min, f_max, size[0] * size[1] * 4 / 1e6))
    print("band only  : %6.1f ms avg (min %.1f max %.1f)  ~%.2f MB/tick"
          % (b_avg, b_min, b_max, band_bytes / args.seconds / 1e6))
    renders = 2 * args.seconds
    print("cpu        : %6.2f ms per render (%.2f s for %d renders)"
          % (1000.0 * cpu / renders, cpu, renders))
    print("rss        : %6.1f MB" % (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0))
    print("duty cycle : %.2f %% of one core at 1 Hz (band only)" % (100.0 * b_avg / 1000.0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
