"""Performance benchmarks for comparing CPU and RAM overclocking settings on agx-z2e.

Usage (from the repository root):
    uv run z2e/bench/bench.py run --label stock --note "DDR4-3466 CL20, PBO Auto"
    uv run z2e/bench/bench.py run --label pbo --quick
    uv run z2e/bench/bench.py compare

Tests:
- membw:      memory bandwidth (STREAM-style read/copy/triad), 1 thread per core     -> LLM / CPU offload
- membw_8t:   the same with 8 threads, 1 per CCX on the CPUs of the CPU expert pool of
              ../agx-ai/vllm-rtx3090-flash-next (1,5,...,29)                         -> LLM MoE experts on the CPU
- latency:    memory latency (pointer chase, 1 GiB)                                  -> games
- dgemm_1t:   FP64 matrix multiplication on 1 core (NumPy/OpenBLAS)                   -> single-thread
- sysbench_1t: integer single-thread (sysbench cpu), if sysbench is installed         -> single-thread
- dgemm_all:  FP64 matrix multiplication on all 32 cores                              -> scientific FP64 (BLAS)
- fma_1t:     peak AVX2 FMA on 1 core (effective clock under AVX load)                -> single-thread
- fma_all:    peak AVX2 FMA on all 32 cores (the FP64 ceiling, the worst case for power) -> scientific FP64
Every test records the sensors (temperatures, voltages, power, clocks) while it runs,
and the run records the ECC error counters before and after.

Results are saved as JSON in z2e/results/ (committed, so that the history of settings stays in git).
Stop other heavy work (e.g. vLLM requests, the browser) before a run: the results vary by a few percent anyway.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import sensors  # noqa: E402

HERE = Path(__file__).parent
BUILD = HERE / "build"
RESULTS = HERE.parent / "results"
CORES = 32

DGEMM_CODE = textwrap.dedent(
    """
    import sys, time
    import numpy as np
    n, duration = int(sys.argv[1]), float(sys.argv[2])
    rng = np.random.default_rng(0)
    a, b = rng.random((n, n)), rng.random((n, n))
    a @ b
    rates = []
    start = time.perf_counter()
    while time.perf_counter() - start < duration:
        t = time.perf_counter()
        a @ b
        rates.append(2 * n**3 / (time.perf_counter() - t) / 1e9)
    rates.sort()
    print(f"best {rates[-1]:.1f} median {rates[len(rates) // 2]:.1f} runs {len(rates)}")
    """
)


def build(name: str, openmp: bool) -> Path:
    BUILD.mkdir(exist_ok=True)
    src, exe = HERE / f"{name}.c", BUILD / name
    if not exe.exists() or exe.stat().st_mtime < src.stat().st_mtime:
        cmd = ["gcc", "-O3", "-march=native", *(["-fopenmp"] if openmp else []), str(src), "-o", str(exe)]
        subprocess.run(cmd, check=True)
    return exe


def run(cmd: list[str], env: dict[str, str] | None = None) -> str:
    out = subprocess.run(cmd, check=True, capture_output=True, text=True, env={**os.environ, **(env or {})})
    return out.stdout


def find(pattern: str, text: str) -> tuple[str, ...]:
    m = re.search(pattern, text)
    if m is None:
        raise RuntimeError(f"unexpected output: {text!r}")
    return m.groups()


def measured(fn):
    """Runs fn() while recording the sensors; returns its results plus the sensor summary."""
    with sensors.Recorder() as rec:
        result = fn()
    return {"result": result, "sensors": rec.summary()}


def test_membw(quick: bool) -> dict:
    exe = build("membw", openmp=True)
    env = {"OMP_NUM_THREADS": str(CORES), "OMP_PROC_BIND": "spread", "OMP_PLACES": "cores"}
    out = run([str(exe), "1" if quick else "2"], env)
    return {k: float(v) for k, v in re.findall(r"^(read|copy|triad)\s+([\d.]+) GB/s", out, re.M)}


# The CPUs of the CPU expert pool of ../agx-ai/vllm-rtx3090-flash-next (QWEN38_CPU_EXPERTS_CPUS): core 1 of each CCX.
POOL_CPUS = "{1},{5},{9},{13},{17},{21},{25},{29}"


def test_membw_8t(quick: bool) -> dict:
    exe = build("membw", openmp=True)
    env = {"OMP_NUM_THREADS": "8", "OMP_PROC_BIND": "close", "OMP_PLACES": POOL_CPUS}
    out = run([str(exe), "1" if quick else "2"], env)
    return {k: float(v) for k, v in re.findall(r"^(read|copy|triad)\s+([\d.]+) GB/s", out, re.M)}


def test_latency(quick: bool) -> dict:
    exe = build("latency", openmp=False)
    out = run([str(exe), "512" if quick else "1024"])
    return {"ns": float(find(r"latency ([\d.]+) ns", out)[0])}


def _dgemm(threads: int, n: int, seconds: float) -> dict:
    env = {"OPENBLAS_NUM_THREADS": str(threads), "OMP_NUM_THREADS": str(threads)}
    out = run([sys.executable, "-c", DGEMM_CODE, str(n), str(seconds)], env)
    best, median, runs = find(r"best ([\d.]+) median ([\d.]+) runs (\d+)", out)
    return {"gflops_best": float(best), "gflops_median": float(median), "runs": int(runs), "n": n}


def test_dgemm_1t(quick: bool) -> dict:
    return _dgemm(1, 4096, 10 if quick else 20)


def test_dgemm_all(quick: bool) -> dict:
    return _dgemm(CORES, 8192, 20 if quick else 60)


def _fma(threads: int, seconds: float) -> dict:
    exe = build("fma", openmp=True)
    env = {"OMP_NUM_THREADS": str(threads), "OMP_PROC_BIND": "spread", "OMP_PLACES": "cores"}
    out = run([str(exe), str(seconds)], env)
    gflops, mhz = find(r"fma ([\d.]+) GFLOPS, \d+ threads, effective (\d+) MHz", out)
    return {"gflops": float(gflops), "effective_mhz": float(mhz)}


def test_fma_1t(quick: bool) -> dict:
    return _fma(1, 5 if quick else 10)


def test_fma_all(quick: bool) -> dict:
    return _fma(CORES, 20 if quick else 60)


def test_sysbench_1t(quick: bool) -> dict | None:
    if not shutil.which("sysbench"):
        return None
    out = run(["sysbench", "cpu", "--threads=1", f"--time={5 if quick else 15}", "run"])
    return {"events_per_s": float(find(r"events per second:\s+([\d.]+)", out)[0])}


TESTS = {
    "membw": test_membw,
    "membw_8t": test_membw_8t,
    "latency": test_latency,
    "dgemm_1t": test_dgemm_1t,
    "sysbench_1t": test_sysbench_1t,
    "fma_1t": test_fma_1t,
    "dgemm_all": test_dgemm_all,
    "fma_all": test_fma_all,
}


def memory_info() -> dict | None:
    """Configured memory speed from dmidecode, if it can run without a password (root or sudo -n)."""
    cmd = ["dmidecode", "-t", "memory"] if os.geteuid() == 0 else ["sudo", "-n", "dmidecode", "-t", "memory"]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    speeds = set(re.findall(r"Configured Memory Speed: (\d+) MT/s", out))
    return {"configured_mts": sorted(speeds)} if speeds else None


def cmd_run(args: argparse.Namespace) -> None:
    selected = args.tests.split(",") if args.tests else list(TESTS)
    record = {
        "label": args.label,
        "note": args.note,
        "time": dt.datetime.now().isoformat(timespec="seconds"),
        "system": sensors.system_info(),
        "memory": memory_info(),
        "numpy": __import__("numpy").__version__,
        "edac_before": sensors.edac_counts(),
        "tests": {},
    }
    for name in selected:
        print(f"{name} ...", end=" ", flush=True)
        res = measured(lambda: TESTS[name](args.quick))
        if res["result"] is None:
            print("skipped")
            continue
        record["tests"][name] = res
        tctl = res["sensors"].get("tctl", {}).get("max")
        print(res["result"], f"(Tctl max {tctl} °C)" if tctl else "")
    record["edac_after"] = sensors.edac_counts()
    record["edac_ranks"] = sensors.edac_per_rank()
    new_ce = record["edac_after"]["ce"] - record["edac_before"]["ce"]
    new_ue = record["edac_after"]["ue"] - record["edac_before"]["ue"]
    if new_ce or new_ue:
        print(f"WARNING: {new_ce} corrected and {new_ue} uncorrected memory errors during the run: NOT STABLE")
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{record['time'][:19].replace(':', '')}-{args.label}.json"
    path.write_text(json.dumps(record, indent=2) + "\n")
    print(f"saved {path}")


def headline(record: dict) -> dict[str, float | None]:
    t = record["tests"]

    def get(test: str, *keys: str) -> float | None:
        value = t.get(test)
        for k in keys:
            value = value.get(k) if isinstance(value, dict) else None
        return value

    return {
        "read GB/s": get("membw", "result", "read"),
        "triad GB/s": get("membw", "result", "triad"),
        "8T read GB/s": get("membw_8t", "result", "read"),
        "lat ns": get("latency", "result", "ns"),
        "1T GFLOPS": get("dgemm_1t", "result", "gflops_median"),
        "1T FMA MHz": get("fma_1t", "result", "effective_mhz"),
        "sysbench 1T": get("sysbench_1t", "result", "events_per_s"),
        "nT DGEMM GF": get("dgemm_all", "result", "gflops_median"),
        "nT FMA GF": get("fma_all", "result", "gflops"),
        "nT FMA MHz": get("fma_all", "result", "effective_mhz"),
        "nT FMA W": get("fma_all", "sensors", "p_core", "mean"),
        "nT FMA Tctl": get("fma_all", "sensors", "tctl", "max"),
        "new CE": record["edac_after"]["ce"] - record["edac_before"]["ce"],
    }


def cmd_compare(args: argparse.Namespace) -> None:
    files = sorted(RESULTS.glob("*.json"))
    if not files:
        print(f"no results in {RESULTS}")
        return
    rows = [(json.loads(f.read_text()), f) for f in files]
    base = headline(rows[0][0]) if args.relative else None
    cols = list(headline(rows[0][0]))
    print(f"{'label':<22}" + "".join(f"{c:>13}" for c in cols))
    for record, _ in rows:
        h = headline(record)
        cells = []
        for c in cols:
            v = h[c]
            if v is None:
                cells.append(f"{'-':>13}")
            elif base and (b := base[c]) and c != "new CE":
                cells.append(f"{(v / b - 1) * 100:>+12.1f}%")
            else:
                cells.append(f"{v:>13.1f}" if isinstance(v, float) else f"{v:>13}")
        print(f"{record['label'][:22]:<22}" + "".join(cells))
    if args.relative:
        print(f"(relative to {rows[0][1].name})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("run", help="run the benchmarks and save the results")
    p.add_argument("--label", required=True, help="short name of the settings, e.g. stock, pbo-ppt400, ddr3600")
    p.add_argument("--note", default="", help="the BIOS settings in words, e.g. 'DDR4-3600 CL18 1.30 V, SOC 1.05 V'")
    p.add_argument("--tests", help=f"comma-separated subset of {','.join(TESTS)}")
    p.add_argument("--quick", action="store_true", help="shorter runs (~2 min instead of ~5 min)")
    p.set_defaults(func=cmd_run)
    p = sub.add_parser("compare", help="print a table of all saved results, oldest first")
    p.add_argument("--relative", action="store_true", help="show the change in percent from the oldest result")
    p.set_defaults(func=cmd_compare)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
