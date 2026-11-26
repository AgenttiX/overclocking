"""Radeon VII benchmarks, stability test, monitoring and OverDrive state (Linux, amdgpu).

The GPU code (rvii_bench.hip) is built and run in a ROCm container for gfx906, so the host needs no ROCm; the
sensors are read from amdgpu's sysfs on the host. Nothing here changes a clock, voltage or power limit.

Usage (from the repository root):
    uv run radeon-vii/bench/rvii.py state                     # OverDrive, clocks, power limit, sensors
    uv run radeon-vii/bench/rvii.py run --label stock --note "..."
    uv run radeon-vii/bench/rvii.py compare --relative
    uv run radeon-vii/bench/rvii.py stress --minutes 20       # FMA + VRAM errors, with live sensors
    uv run radeon-vii/bench/rvii.py stress --what vram        # only the VRAM test (for the HBM2 clock)
    uv run radeon-vii/bench/rvii.py monitor                   # live sensors every 2 s

Stop the containers that use the Radeon VII first (rvii-experts, llama-cpp-radeon-vii): `docker ps`.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import platform
import re
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE / "build"
RESULTS = HERE.parent / "results"
IMAGE = "mixa3607/rocm-gfx906:10.1-complete"
PCI_ID = "0x66af"  # Vega 20 (Radeon VII)
TESTS = ["read", "copy", "fp32", "fp64", "fp16", "vram"]
OVERDRIVE_BIT = 0x4000  # PP_OVERDRIVE_MASK of amdgpu.ppfeaturemask


def find_device() -> Path:
    for card in sorted(Path("/sys/class/drm").glob("card[0-9]*")):
        dev = card / "device"
        if not re.fullmatch(r"card\d+", card.name):
            continue
        try:
            if (dev / "device").read_text().strip() == PCI_ID:
                return dev.resolve()
        except OSError:
            continue
    sys.exit("no Radeon VII (1002:66af) found in /sys/class/drm")


def read(path: Path) -> str | None:
    try:
        return path.read_text().strip()
    except OSError:
        return None


def current_level(text: str | None) -> int | None:
    """The clock (MHz) marked with * in pp_dpm_sclk / pp_dpm_mclk."""
    for line in (text or "").splitlines():
        if line.endswith("*"):
            m = re.search(r"(\d+)\s*Mhz", line, re.I)
            return int(m.group(1)) if m else None
    return None


def find_water_sensor() -> Path | None:
    """The water temperature of the loop from asus-ec-sensors (the Water_In sensor of the board), if present."""
    for hwmon in Path("/sys/class/hwmon").glob("hwmon*"):
        if read(hwmon / "name") != "asusec":
            continue
        for label in hwmon.glob("temp*_label"):
            if read(label) == "Water_In":
                return label.with_name(label.name.replace("_label", "_input"))
    return None


class Gpu:
    def __init__(self) -> None:
        self.dev = find_device()
        self.hwmon = next((self.dev / "hwmon").glob("hwmon*"))
        self.water = find_water_sensor()

    def hw(self, name: str, scale: float = 1.0) -> float | None:
        v = read(self.hwmon / name)
        return int(v) / scale if v is not None and v.lstrip("-").isdigit() else None

    def sample(self) -> dict[str, float | None]:
        busy = read(self.dev / "gpu_busy_percent")
        water = read(self.water) if self.water else None
        return {
            "sclk_mhz": self.hw("freq1_input", 1e6),
            "mclk_mhz": self.hw("freq2_input", 1e6),
            "power_w": self.hw("power1_input", 1e6) or self.hw("power1_average", 1e6),
            "vddgfx_v": self.hw("in0_input", 1e3),
            "edge_c": self.hw("temp1_input", 1e3),
            "junction_c": self.hw("temp2_input", 1e3),
            "hbm_c": self.hw("temp3_input", 1e3),
            "busy_pct": float(busy) if busy and busy.isdigit() else None,
            "water_c": int(water) / 1e3 if water and water.lstrip("-").isdigit() else None,
        }

    def state(self) -> dict[str, object]:
        mask = read(Path("/sys/module/amdgpu/parameters/ppfeaturemask"))
        mask_int = int(mask, 16) if mask else 0
        od = read(self.dev / "pp_od_clk_voltage")
        profile = read(self.dev / "pp_power_profile_mode") or ""
        active = next((ln.split()[1].rstrip("*:") for ln in profile.splitlines() if "*" in ln), None)
        return {
            "pci": self.dev.name,
            "vbios": read(self.dev / "vbios_version"),
            "ppfeaturemask": mask,
            "overdrive_enabled": bool(mask_int & OVERDRIVE_BIT),
            "pp_od_clk_voltage": od,
            "performance_level": read(self.dev / "power_dpm_force_performance_level"),
            "power_profile": active,
            "sclk_levels": read(self.dev / "pp_dpm_sclk"),
            "mclk_levels": read(self.dev / "pp_dpm_mclk"),
            "power_cap_w": self.hw("power1_cap", 1e6),
            "power_cap_default_w": self.hw("power1_cap_default", 1e6),
            "power_cap_max_w": self.hw("power1_cap_max", 1e6),
            "pcie": f"{read(self.dev / 'current_link_speed')} x{read(self.dev / 'current_link_width')}",
        }


class Recorder:
    """Samples the sensors in the background; summary() gives min / mean / max of each."""

    def __init__(self, gpu: Gpu, interval: float = 0.25) -> None:
        self.gpu, self.interval = gpu, interval
        self.samples: list[dict[str, float | None]] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            self.samples.append(self.gpu.sample())

    def __enter__(self) -> Recorder:
        self._thread.start()
        return self

    def __exit__(self, *_exc) -> None:
        self._stop.set()
        self._thread.join()

    def summary(self, busy_only: bool = True) -> dict[str, dict[str, float]]:
        samples = self.samples
        if busy_only:  # the container's start and the build are not part of the test
            loaded = [s for s in samples if (s["busy_pct"] or 0) >= 50]
            samples = loaded or samples
        out: dict[str, dict[str, float]] = {}
        for key in samples[0] if samples else []:
            values: list[float] = [v for s in samples if (v := s[key]) is not None]
            if values:
                out[key] = {"min": min(values), "mean": round(statistics.fmean(values), 3), "max": max(values)}
        return out


def docker_cmd(args: list[str], image: str) -> list[str]:
    devices = ["--device", "/dev/kfd", "--device", "/dev/dri"]
    groups: list[str] = []
    for node in [Path("/dev/kfd"), *Path("/dev/dri").glob("renderD*")]:
        gid = str(node.stat().st_gid)
        if gid not in groups:
            groups.append(gid)
    return ["docker", "run", "--rm", *devices, *[a for g in groups for a in ("--group-add", g)],
            "--user", f"{os.getuid()}:{os.getgid()}", "-e", "HOME=/tmp",
            "-v", f"{HERE}:/src:ro", "-v", f"{BUILD}:/work", image, *args]


def build(image: str) -> None:
    BUILD.mkdir(exist_ok=True)
    binary, source = BUILD / "rvii_bench", HERE / "rvii_bench.hip"
    if binary.exists() and binary.stat().st_mtime > source.stat().st_mtime:
        return
    print(f"building rvii_bench.hip in {image} ...", flush=True)
    subprocess.run(docker_cmd(["hipcc", "-O3", "--offload-arch=gfx906", "-o", "/work/rvii_bench",
                               "/src/rvii_bench.hip"], image), check=True)


def check_containers(force: bool) -> None:
    try:
        names = subprocess.run(["docker", "ps", "--format", "{{.Names}}"], capture_output=True, text=True,
                               check=True).stdout.split()
    except (OSError, subprocess.CalledProcessError):
        return
    busy = [n for n in names if re.search(r"rvii|radeon|gfx906|llama|vllm", n, re.I)]
    if busy and not force:
        sys.exit(f"containers that may use the GPUs are running: {', '.join(busy)}; stop them or use --force")


def run_test(gpu: Gpu, image: str, test: str, extra: list[str] | None = None,
             live: bool = False) -> tuple[dict, dict, int]:
    """Runs one test of rvii_bench in the container; returns its JSON result, the sensor summary and the exit code."""
    cmd = docker_cmd(["/work/rvii_bench", test, *(extra or [])], image)
    with Recorder(gpu) as rec:
        if live:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            err, out = proc.stderr, proc.stdout
            assert err is not None and out is not None
            reader = threading.Thread(target=lambda: [print("  " + ln.rstrip(), flush=True) for ln in err],
                                      daemon=True)
            reader.start()
            while proc.poll() is None:
                time.sleep(10)
                if rec.samples:
                    print("  " + format_sample(rec.samples[-1]), flush=True)
            stdout = out.read()
            reader.join(timeout=2)
            code = proc.returncode
        else:
            p = subprocess.run(cmd, capture_output=True, text=True)
            stdout, code = p.stdout, p.returncode
            if code not in (0, 1):
                print(p.stderr.strip()[-500:], file=sys.stderr)
    result: dict = {}
    for line in stdout.splitlines():
        if line.startswith("{"):
            result = json.loads(line)
    return result, rec.summary(), code


def format_sample(s: dict[str, float | None]) -> str:
    def f(key: str, fmt: str) -> str:
        v = s.get(key)
        return format(v, fmt) if v is not None else "-"

    return (f"sclk {f('sclk_mhz', '4.0f')} MHz  mclk {f('mclk_mhz', '4.0f')} MHz  {f('power_w', '5.1f')} W  "
            f"{f('vddgfx_v', '.3f')} V  edge {f('edge_c', '.0f')}  junction {f('junction_c', '.0f')}  "
            f"HBM {f('hbm_c', '.0f')}  water {f('water_c', '.1f')} °C  busy {f('busy_pct', '.0f')} %")


def cmd_run(args: argparse.Namespace) -> None:
    gpu = Gpu()
    check_containers(args.force)
    build(args.image)
    state = gpu.state()
    started = dt.datetime.now()
    results: dict[str, dict] = {}
    failed = False
    for test in args.tests:
        result, sensors, code = run_test(gpu, args.image, test)
        failed |= code != 0
        results[test] = {**result, "exit_code": code, "sensors": sensors}
        value = result.get("gbs_median") or result.get("gflops_median")
        unit = "GB/s" if "gbs_median" in result else "GFLOPS"
        extra = ""
        if test == "vram":
            value, unit = result.get("check_gbs"), "GB/s check"
            extra = f", {result.get('gib')} GiB, bit errors {result.get('bit_errors')}"
        elif "mismatches" in result:
            extra = f", checksum mismatches {result['mismatches']}"
        sclk = sensors.get("sclk_mhz", {}).get("mean")
        power = sensors.get("power_w", {}).get("max")
        tj = sensors.get("junction_c", {}).get("max")
        print(f"{test:5s} {value or 0:9.1f} {unit}{extra}  (sclk {sclk or 0:.0f} MHz mean, {power or 0:.0f} W max, "
              f"junction {tj or 0:.0f} °C max){'  FAILED' if code else ''}", flush=True)
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{started:%Y-%m-%dT%H%M%S}-{args.label}.json"
    data = {
        "label": args.label, "note": args.note, "date": started.isoformat(timespec="seconds"),
        "host": platform.node(), "kernel": platform.release(), "image": args.image,
        "state": state, "results": results,
    }
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    print(f"saved {path.relative_to(Path.cwd()) if path.is_relative_to(Path.cwd()) else path}")
    if failed:
        sys.exit("FAILED: errors or checksum mismatches (see above)")


def load_results() -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted(RESULTS.glob("*.json"))]


def cmd_compare(args: argparse.Namespace) -> None:
    runs = load_results()
    if not runs:
        sys.exit(f"no results in {RESULTS}")
    rows = [("read", "gbs_median"), ("copy", "gbs_median"), ("fp32", "gflops_median"), ("fp64", "gflops_median"),
            ("fp16", "gflops_median"), ("vram", "check_gbs")]
    first = runs[0]["results"]
    print("test".ljust(8) + "".join(r["label"][:14].rjust(15) for r in runs))
    for test, key in rows:
        line = test.ljust(8)
        for r in runs:
            v = r["results"].get(test, {}).get(key)
            base = first.get(test, {}).get(key)
            if v is None:
                cell = "-"
            elif args.relative and base:
                cell = f"{100 * v / base:.1f} %"
            else:
                cell = f"{v:.0f}"
            line += cell.rjust(15)
        print(line)
    for name, path in [("sclk MHz", ("fp32", "sclk_mhz", "mean")), ("W max", ("fp32", "power_w", "max")),
                       ("Tj max", ("fp32", "junction_c", "max")), ("HBM max", ("vram", "hbm_c", "max"))]:
        line = name.ljust(8)
        for r in runs:
            v = r["results"].get(path[0], {}).get("sensors", {}).get(path[1], {}).get(path[2])
            line += (f"{v:.0f}" if v is not None else "-").rjust(15)
        print(line)
    # The FMA checksums do not depend on the clocks: a run that differs from the first run is an error.
    for test in ("fp32", "fp64", "fp16"):
        ref = first.get(test, {}).get("checksum")
        bad = [r["label"] for r in runs[1:] if r["results"].get(test, {}).get("checksum") not in (None, ref)]
        if bad:
            print(f"WARNING: {test} checksum differs from the first run in: {', '.join(bad)}")


def cmd_stress(args: argparse.Namespace) -> None:
    gpu = Gpu()
    check_containers(args.force)
    build(args.image)
    what = {"all": "FP32/FP16/FP64 FMA (checksums) and the VRAM pattern", "core": "FP32/FP16/FP64 FMA (checksums)",
            "vram": "the VRAM pattern"}[args.what]
    print(f"stress for {args.minutes} min: {what}, sensors every 10 s", flush=True)
    result, sensors, code = run_test(gpu, args.image, "stress", [str(int(args.minutes * 60)), args.what], live=True)
    print(json.dumps(result))
    for key in ("sclk_mhz", "power_w", "vddgfx_v", "junction_c", "hbm_c", "water_c"):
        if key in sensors:
            print(f"  {key:11s} min {sensors[key]['min']:8.3f}  mean {sensors[key]['mean']:8.3f}  "
                  f"max {sensors[key]['max']:8.3f}")
    print("FAILED" if code else "passed (also check `journalctl -k -b | grep -i amdgpu` for resets and faults)")
    sys.exit(1 if code else 0)


def cmd_monitor(args: argparse.Namespace) -> None:
    gpu = Gpu()
    try:
        while True:
            print(f"{dt.datetime.now():%H:%M:%S}  {format_sample(gpu.sample())}", flush=True)
            time.sleep(args.interval)
    except (KeyboardInterrupt, BrokenPipeError):
        pass


def cmd_state(_args: argparse.Namespace) -> None:
    gpu = Gpu()
    s = gpu.state()
    for key, value in s.items():
        if isinstance(value, str) and "\n" in value:
            print(f"{key}:")
            print("    " + value.replace("\n", "\n    "))
        else:
            print(f"{key}: {value}")
    if not s["overdrive_enabled"]:
        print("\nOverDrive is off: add amdgpu.ppfeaturemask=0xfff7ffff to the kernel command line (radeon-vii/README.md)")
    print("\n" + format_sample(gpu.sample()))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--image", default=IMAGE, help="ROCm image with hipcc for gfx906")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("run", help="benchmarks, saved as JSON into radeon-vii/results/")
    p.add_argument("--label", default="run")
    p.add_argument("--note", default="", help="conditions: settings, containers stopped, ...")
    p.add_argument("--tests", nargs="+", default=TESTS, choices=TESTS)
    p.add_argument("--force", action="store_true", help="run even if GPU containers are running")
    p.set_defaults(func=cmd_run)
    p = sub.add_parser("compare", help="table of all saved runs")
    p.add_argument("--relative", action="store_true", help="in %% of the first run")
    p.set_defaults(func=cmd_compare)
    p = sub.add_parser("stress", help="stability test: FMA checksums and VRAM errors")
    p.add_argument("--minutes", type=float, default=20)
    p.add_argument("--what", choices=["all", "core", "vram"], default="all",
                   help="core: only the FMA tests (core clock, voltage); vram: only the VRAM test (HBM2 clock)")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_stress)
    p = sub.add_parser("monitor", help="live sensors")
    p.add_argument("--interval", type=float, default=2.0)
    p.set_defaults(func=cmd_monitor)
    p = sub.add_parser("state", help="OverDrive, clocks, power limit")
    p.set_defaults(func=cmd_state)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
