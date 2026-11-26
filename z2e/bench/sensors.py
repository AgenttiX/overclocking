"""Sensor and ECC readers for agx-z2e (Threadripper 3970X on the ROG Zenith II Extreme).

Reads only sysfs, so no root is needed:
- zenpower (zenpower3): Tctl, Tccd1-8, SVI2 core/SoC voltage, current and power
- asusec (asus-ec-sensors): VRM, chipset, water in/out
- jc42: the temperature sensors of the DIMMs
- cpufreq: the current clock of each logical CPU
- EDAC (amd64_edac): corrected (CE) and uncorrected (UE) memory errors
"""

from __future__ import annotations

import dataclasses
import glob
import os
import threading
from pathlib import Path

HWMON = Path("/sys/class/hwmon")
EDAC = Path("/sys/devices/system/edac/mc")


def _read(path: Path | str) -> str | None:
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None


def _hwmons(name: str) -> list[Path]:
    return sorted(h for h in HWMON.iterdir() if _read(h / "name") == name)


def _labelled(hwmon: Path, kind: str) -> dict[str, float]:
    """Values of the labelled sensors of one kind (temp, in, curr, power) in base units."""
    scale = {"temp": 1e3, "in": 1e3, "curr": 1e3, "power": 1e6}[kind]
    out = {}
    for label_file in hwmon.glob(f"{kind}*_label"):
        label = _read(label_file)
        value = _read(label_file.with_name(label_file.name.replace("_label", "_input")))
        if label and value not in (None, ""):
            out[label] = int(value) / scale
    return out


@dataclasses.dataclass
class Sample:
    tctl: float | None = None
    tccd_max: float | None = None
    vcore: float | None = None
    vsoc: float | None = None
    p_core: float | None = None
    p_soc: float | None = None
    vrm: float | None = None
    water_in: float | None = None
    water_out: float | None = None
    dimm_max: float | None = None
    mhz_max: float | None = None
    mhz_mean: float | None = None


def sample() -> Sample:
    s = Sample()
    for h in _hwmons("zenpower"):
        t, v, p = _labelled(h, "temp"), _labelled(h, "in"), _labelled(h, "power")
        s.tctl = t.get("Tctl")
        ccds = [val for key, val in t.items() if key.startswith("Tccd")]
        s.tccd_max = max(ccds) if ccds else None
        s.vcore, s.vsoc = v.get("SVI2_Core"), v.get("SVI2_SoC")
        s.p_core, s.p_soc = p.get("SVI2_P_Core"), p.get("SVI2_P_SoC")
    if not _hwmons("zenpower"):
        for h in _hwmons("k10temp"):
            s.tctl = _labelled(h, "temp").get("Tctl")
    for h in _hwmons("asusec"):
        t = _labelled(h, "temp")
        s.vrm, s.water_in, s.water_out = t.get("VRM"), t.get("Water_In"), t.get("Water_Out")
    dimms = [int(v) / 1e3 for h in _hwmons("jc42") if (v := _read(h / "temp1_input"))]
    s.dimm_max = max(dimms) if dimms else None
    freqs = [
        int(v) / 1e3
        for f in glob.glob("/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq")
        if (v := _read(f))
    ]
    if freqs:
        s.mhz_max, s.mhz_mean = max(freqs), sum(freqs) / len(freqs)
    return s


def edac_counts() -> dict[str, int]:
    """Corrected and uncorrected memory errors since boot (or since the counters were reset)."""
    ce = ue = 0
    for mc in EDAC.glob("mc[0-9]*"):
        ce += int(_read(mc / "ce_count") or 0)
        ue += int(_read(mc / "ue_count") or 0)
    return {"ce": ce, "ue": ue, "edac": any(EDAC.glob("mc[0-9]*"))}


def edac_per_rank() -> dict[str, int]:
    """Corrected errors per rank (e.g. rank10), to find the DIMM or channel that causes them."""
    out = {}
    for rank in sorted(EDAC.glob("mc[0-9]*/rank*")):
        n = int(_read(rank / "dimm_ce_count") or 0)
        if n:
            out[f"{rank.parent.name}/{rank.name}"] = n
    return out


class Recorder:
    """Samples the sensors in the background and keeps the min/mean/max of each field."""

    def __init__(self, interval: float = 0.5):
        self.interval = interval
        self.samples: list[Sample] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        while not self._stop.is_set():
            self.samples.append(sample())
            self._stop.wait(self.interval)

    def __enter__(self) -> Recorder:
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        self._thread.join()

    def summary(self) -> dict[str, dict[str, float]]:
        out = {}
        for field in dataclasses.fields(Sample):
            values = [v for s in self.samples if (v := getattr(s, field.name)) is not None]
            if values:
                out[field.name] = {
                    "min": round(min(values), 3),
                    "mean": round(sum(values) / len(values), 3),
                    "max": round(max(values), 3),
                }
        return out


def system_info() -> dict[str, str | None]:
    cpufreq = Path("/sys/devices/system/cpu/cpufreq/policy0")
    return {
        "bios": _read("/sys/class/dmi/id/bios_version"),
        "bios_date": _read("/sys/class/dmi/id/bios_date"),
        "kernel": os.uname().release,
        "cpufreq_driver": _read(cpufreq / "scaling_driver"),
        "governor": _read(cpufreq / "scaling_governor"),
        "epp": _read(cpufreq / "energy_performance_preference"),
        "boost": _read("/sys/devices/system/cpu/cpufreq/boost"),
        "smt": _read("/sys/devices/system/cpu/smt/control"),
        "cmdline": _read("/proc/cmdline"),
    }


if __name__ == "__main__":
    print(sample())
    print(edac_counts(), edac_per_rank())
    print(system_info())
