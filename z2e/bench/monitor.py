"""Watch the temperatures, voltages, power, clocks and ECC errors during a stress test.

Usage (from the repository root, in a second terminal while the stress test runs):
    uv run z2e/bench/monitor.py                  # a line every 2 s
    uv run z2e/bench/monitor.py --csv log.csv    # also write a CSV log
    uv run z2e/bench/monitor.py --tctl-limit 90  # warn above 90 °C (default 90)

A new corrected (CE) or uncorrected (UE) ECC error means that the memory overclock is NOT stable,
even if the stress test itself reports no errors: ECC corrects single-bit errors before the test sees them.
"""

from __future__ import annotations

import argparse
import csv
import dataclasses
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import sensors  # noqa: E402


def fmt(v: float | None, spec: str) -> str:
    return "-" if v is None else format(v, spec)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--interval", type=float, default=2.0)
    parser.add_argument("--csv", type=Path, help="append the samples to this CSV file")
    parser.add_argument("--tctl-limit", type=float, default=90.0)
    parser.add_argument("--dimm-limit", type=float, default=50.0)
    args = parser.parse_args()

    start = sensors.edac_counts()
    if not start["edac"]:
        print("WARNING: no EDAC memory controller: ECC errors cannot be seen (is ECC enabled in the BIOS?)")
    writer = f = None
    if args.csv:
        new = not args.csv.exists()
        f = args.csv.open("a", newline="")
        writer = csv.writer(f)
        if new:
            writer.writerow(["time", *[x.name for x in dataclasses.fields(sensors.Sample)], "ce", "ue"])
    header = "time      Tctl  Tccd  Vcore  Vsoc  Pcore  Psoc   VRM  DIMM  water  MHzmax MHzavg   CE  UE"
    t0 = time.time()
    peak = sensors.Sample()
    try:
        for i in range(10**9):
            if i % 20 == 0:
                print(header)
            s = sensors.sample()
            e = sensors.edac_counts()
            ce, ue = e["ce"] - start["ce"], e["ue"] - start["ue"]
            for field in ("tctl", "tccd_max", "vcore", "p_core", "vrm", "dimm_max", "mhz_max"):
                if getattr(s, field) is not None and (getattr(peak, field) or -1e9) < getattr(s, field):
                    setattr(peak, field, getattr(s, field))
            flags = []
            if s.tctl and s.tctl > args.tctl_limit:
                flags.append("HOT CPU")
            if s.dimm_max and s.dimm_max > args.dimm_limit:
                flags.append("HOT DIMM")
            if ce or ue:
                flags.append(f"ECC ERRORS {sensors.edac_per_rank()}")
            elapsed = time.strftime("%H:%M:%S", time.gmtime(time.time() - t0))
            print(
                f"{elapsed}  {fmt(s.tctl, '4.1f')}  {fmt(s.tccd_max, '4.1f')}  {fmt(s.vcore, '.3f')}  "
                f"{fmt(s.vsoc, '.3f')}  {fmt(s.p_core, '5.1f')}  {fmt(s.p_soc, '4.1f')}  {fmt(s.vrm, '4.0f')}  "
                f"{fmt(s.dimm_max, '4.1f')}  {fmt(s.water_in, '4.1f')}  {fmt(s.mhz_max, '6.0f')} "
                f"{fmt(s.mhz_mean, '6.0f')}  {ce:3d} {ue:3d}  {' '.join(flags)}",
                flush=True,
            )
            if writer and f:
                writer.writerow([f"{time.time():.0f}", *dataclasses.astuple(s), ce, ue])
                f.flush()
            time.sleep(args.interval)
    except (KeyboardInterrupt, BrokenPipeError):
        pass
    end = sensors.edac_counts()
    print(
        f"\npeaks: Tctl {fmt(peak.tctl, '.1f')} °C, Tccd {fmt(peak.tccd_max, '.1f')} °C, "
        f"Vcore {fmt(peak.vcore, '.3f')} V, core power {fmt(peak.p_core, '.0f')} W, VRM {fmt(peak.vrm, '.0f')} °C, "
        f"DIMM {fmt(peak.dimm_max, '.1f')} °C, {fmt(peak.mhz_max, '.0f')} MHz"
    )
    print(f"ECC errors during the run: {end['ce'] - start['ce']} corrected, {end['ue'] - start['ue']} uncorrected")


if __name__ == "__main__":
    main()
