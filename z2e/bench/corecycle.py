"""Per-core stability test: a single-threaded load on one core at a time (like CoreCycler on Windows).

A single loaded core boosts the highest, so this is the test for PBO's Max CPU Boost Clock Override
and for the per-CCX ratios: an all-core stress test never reaches those clocks.

Usage (from the repository root):
    uv run z2e/bench/corecycle.py                        # all 32 cores, 2 min each, stress-ng with verification
    uv run z2e/bench/corecycle.py --minutes 10 --cores 20-23,8
    uv run z2e/bench/corecycle.py --cmd "stress-ng --vecfp 1 --verify --timeout 120s"
                                                         # any single-threaded command; it is pinned with taskset

A core fails if the command exits with an error, or if an ECC/machine check error count rises.
Also check `journalctl -k -b | grep -iE "mce|hardware error"` afterwards (rasdaemon: `sudo ras-mc-ctl --errors`).
"""

from __future__ import annotations

import argparse
import shlex
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import sensors  # noqa: E402


def parse_cores(text: str) -> list[int]:
    cores: list[int] = []
    for part in text.split(","):
        a, _, b = part.partition("-")
        cores.extend(range(int(a), int(b or a) + 1))
    return cores


def l3_of(cpu: int) -> str:
    return Path(f"/sys/devices/system/cpu/cpu{cpu}/cache/index3/id").read_text().strip()


class CoreClock:
    """Records the clock of one core while the test runs."""

    def __init__(self, core: int):
        self.path = Path(f"/sys/devices/system/cpu/cpu{core}/cpufreq/scaling_cur_freq")
        self.values: list[float] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        while not self._stop.wait(0.5):
            self.values.append(int(self.path.read_text()) / 1e3)

    def __enter__(self) -> CoreClock:
        self._thread.start()
        return self

    def __exit__(self, *_exc) -> None:
        self._stop.set()
        self._thread.join()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cores", default="0-31", help="logical CPUs 0-31 are the 32 physical cores")
    parser.add_argument("--minutes", type=float, default=2.0, help="per core")
    parser.add_argument("--cycles", type=int, default=1, help="passes over all the cores")
    parser.add_argument("--cmd", help="a single-threaded test command instead of stress-ng")
    args = parser.parse_args()

    seconds = int(args.minutes * 60)
    failed: dict[int, str] = {}
    for cycle in range(1, args.cycles + 1):
        for core in parse_cores(args.cores):
            if args.cmd:
                cmd = ["taskset", "-c", str(core), *shlex.split(args.cmd)]
            else:
                # 'all' cycles through ~70 integer and floating point methods, each verifying its result.
                cmd = ["stress-ng", "--cpu", "1", "--cpu-method", "all", "--verify", "--taskset", str(core),
                       "--timeout", f"{seconds}s", "--quiet"]
            before = sensors.edac_counts()
            with sensors.Recorder(interval=1.0) as rec, CoreClock(core) as clock:
                t = time.time()
                proc = subprocess.run(cmd, capture_output=True, text=True,
                                      timeout=seconds + 600 if not args.cmd else None)
                elapsed = time.time() - t
            after = sensors.edac_counts()
            s = rec.summary()
            # The median, as the first samples are from before the load starts.
            mhz = sorted(clock.values)[len(clock.values) // 2] if clock.values else None
            vmax = s.get("vcore", {}).get("max")
            status = "ok"
            if proc.returncode != 0:
                status = f"FAILED (exit {proc.returncode}): {(proc.stdout + proc.stderr).strip()[-300:]}"
            elif after["ce"] != before["ce"] or after["ue"] != before["ue"]:
                status = "FAILED: new ECC errors"
            if status != "ok":
                failed[core] = status
            print(f"cycle {cycle} core {core:2d} (CCX {l3_of(core)}): {elapsed:5.0f} s, "
                  f"{mhz or 0:.0f} MHz (median), max Vcore {vmax or 0:.3f} V  {status}", flush=True)
    print("\nall cores passed" if not failed else f"\nFAILED cores: {sorted(failed)}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
