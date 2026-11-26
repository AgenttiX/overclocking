# agx-z2e: CPU and RAM overclocking

Overclocking guides for agx-z2e: ASUS ROG Zenith II Extreme, AMD Threadripper 3970X and 8 x 16 GB Kingston
KSM26ED8/16ME DDR4 ECC UDIMMs, running Kubuntu (Windows occasionally). Not applied yet: these are the instructions for
the first try, with baseline measurements from 2026-11-26.

- [`RAM.md`](RAM.md): the memory, step by step (do this first)
- [`CPU.md`](CPU.md): the CPU, step by step
- [`bench/`](bench): benchmark, monitoring and per-core stability scripts (run with `uv`)
- [`results/`](results): benchmark results as JSON, one file per run, committed
- [`zentimings/`](zentimings): ZenTimings reports (JSON, from Windows) of each memory setting, and their parser

## Hardware

| Item | Value |
| --- | --- |
| Motherboard | ASUS ROG Zenith II Extreme (TRX40), BIOS **2601** (the latest, 2026-09; 2402 = AGESA PI 1.0.0.F). agx.fi notes that 1603 was buggy |
| CPU | AMD Ryzen Threadripper 3970X, 32 cores (4 CCDs, 8 CCXs), 280 W |
| RAM | 8 x 16 GB Kingston KSM26ED8/16ME (DDR4-2666 CL19 1.2 V, ECC UDIMM, dual-rank, Micron E-die), 2 DIMMs per channel in 4 channels; at **stock** (DDR4-2666) since 2026-11-26, before that at **DDR4-3466** CL20 1.25 V |
| Cooling | custom loop: EK-Quantum Momentum block for this board (CPU + VRM), Alphacool water blocks on the RAM, 2 x 480 + 2 x 360 mm radiators, 2 x D5 |
| PSU | Corsair AX1600i |
| GPUs | RTX 3090 (vLLM, desktop), Radeon VII (vLLM experts, ROCm), GTX Titan |
| OS | Kubuntu 26.04, kernel 7.0, `amd-pstate-epp`; Linux sensors: zenpower3 (CPU), asus-ec-sensors (VRM, water), jc42 (DIMMs), EDAC `amd64_edac` (ECC) |

The full BIOS settings are on [agx.fi](https://agx.fi/it/hardware.html#bios-settings). Note: the BIOS of this board
calls the overclocking menu **Ai Tweaker** (older manuals and reviews: Extreme Tweaker).

## What to expect

Baselines (2026-11-26, `uv run z2e/bench/bench.py run`, no Docker containers running, CPU at stock with PBO Auto):

| Test | Stock DDR4-2666 | DDR4-3466 CL20 (Auto timings) | Relevant for |
| --- | --- | --- | --- |
| Memory read / triad, 32 threads (1 per core) | 64.1 / 47.6 GB/s (theoretical 85.3) | 78.7 / 59.4 GB/s (theoretical 110.9) | LLMs on the CPU |
| Memory read, 8 threads (1 per CCX, the CPUs of the CPU expert pool) | 66.6 GB/s | 84.8 GB/s (+27 %) | MoE experts on the CPU |
| Memory latency | 107.1 ns | 91.2 ns (−15 %) | games, MoE experts on the CPU |
| 1 thread: DGEMM / AVX2 FMA / sysbench | 55-56 GFLOPS / 66 GFLOPS (4.10 GHz) / 1884 events/s | 53-55 GFLOPS / 66 GFLOPS (4.10 GHz) / 1810-1914 events/s; up to 4.44 GHz | games |
| 32 threads: AVX2 FMA / DGEMM | **1978 GFLOPS at 3.86 GHz, 134 W** + 6 W SoC / 999-1038 GFLOPS | **1952 GFLOPS at 3.81 GHz, 126 W** + 22 W SoC, Tctl 68 °C / 964-1017 GFLOPS | FP64 simulations |

- **The memory overclock gave what its clock promised**: +23-27 % bandwidth for +30 % transfer rate, −15 % latency,
  and in vllm-rtx3090-flash-next +7-16 % decode (below). The timings were Auto, i.e. as loose in nanoseconds as at
  2666 ([RAM.md](RAM.md#what-auto-uses-zentimings-2026-11-26)).
- **It cost ~1.4 % of all-core clock** (3.81 vs 3.86 GHz in `fma_all`, Vcore 1.147 vs 1.172 V): the higher SOC
  voltage (1.03 V instead of 0.885 V) takes 16 W more SoC power, and the boost algorithm then gives the cores a little
  less voltage. With a per-CCX overclock (the fp64 profile of [CPU.md](CPU.md)) the voltage is set manually, so this
  does not apply there.
- The single-thread differences (+4 % at stock in sysbench and DGEMM) are not from the memory: the mean clock of all
  cores was higher in the 3466 run (2424 vs 2247 MHz during sysbench), so something else probably ran then. A new 3466
  run is the first step of [RAM.md](RAM.md#step-0-preparations).

| Goal | What limits it | What helps | Expected gain (my estimate) |
| --- | --- | --- | --- |
| **LLMs** (MoE experts on the CPU) | the RAM bandwidth that 8 threads reach, which depends on the latency too | RAM: back to 3466 first (+27 % bandwidth, +7-16 % decode, measured), then frequency (3600, maybe 3733), timings, tRFC; a little: CPU clock and EPP `performance` | over 3466: **+5-10 % bandwidth → +2-5 % decode** |
| **Games** | single-thread clock and **memory latency** | RAM timings (latency), then PBO +200 MHz, EPP `performance` | latency −8-12 %; 1T clock +0-3 % |
| **FP64 simulations** | the all-core clock under AVX2, which the boost algorithm caps at 3.81 GHz long before the 280 W power limit | per-CCX manual overclock (4.1-4.25 GHz); PBO scalar a little | **+8-12 %** in the fp64 BIOS profile |

### LLMs: vllm-rtx3090-flash-next

[`../agx-ai/vllm-rtx3090-flash-next`](../../agx-ai/vllm-rtx3090-flash-next/README.md) runs Qwen3.8-Flash-Next with
the hot experts on the RTX 3090, a share of the cold experts on the Radeon VII, and the rest of the cold experts
computed **on the CPU** by a pool of 8 threads, one per CCX (CPUs 1, 5, ..., 29, with loader threads on 2, 6, ..., 30).
Its decode trace (2026-11-24) shows that the CPU experts take ~32 ms of a ~53 ms step (~60 %), that the kernel reads
the experts at 61-63 GB/s of the ~71 GB/s that plain loads reach with the same 8 threads, and that the RAM is idle
~40 % of the step while the GPU computes. So the decode is bound by the RAM bandwidth that 8 threads reach:

- **Bandwidth.** The CPU part shrinks about in proportion to the bandwidth, and the rest of the step does not.
  Measured: from 2666 to 3466 (+27 % with 8 threads), flash-next decoded 7-16 % faster (chat 54.3 → 60.4, generation
  at 6.4k 67.9 → 72.4, edits 69.8 → 81.0 t/s, same images, 2026-11-24/25 in its README). That is 0.26-0.6 % of decode
  per % of bandwidth, so +5-10 % bandwidth over 3466 should give roughly +2-5 % decode.
- **Latency matters as well.** One Zen 2 core can only keep a limited number of cache misses in flight, so the
  bandwidth of each of the 8 threads is about that number x 64 bytes / latency. Lower latency (tighter timings,
  tRFC, a higher FCLK) therefore raises the pool's bandwidth even without a higher transfer rate. This is why the RAM
  guide tightens the timings rather than only raising the frequency.
- **CPU clock, a little.** Experts with 2-4 tokens (~27 % of them) are computed at ~9 GB/s per core from the L3, i.e.
  compute-bound, and each layer waits for the slowest of the 8 threads. PBO's higher boost and EPP `performance`
  (flash-next's own idea #3) help those.

How to measure the effect: `bench.py` (`membw_8t` and `latency`) for the hardware, then the flash-next kernel benchmark
([`cpu_moe_bench/run.sh`](../../agx-ai/vllm-rtx3090-flash-next/cpu_moe_bench/run.sh): the RAM bandwidth and the
expert kernel with 8, 16 and 24 threads, offline, with the server stopped) and the server's decode speed, before and
after each RAM step. Retune the pool's thread count afterwards, as the flash-next README suggests.

## Order of work

1. [Preparations](#preparations) (below).
2. [RAM.md](RAM.md) with the CPU at its current settings: frequency, then primary timings, tRFC and the rest.
   This gives most of the gain for LLMs and games.
3. [CPU.md](CPU.md): OS settings, then PBO (the "daily" profile), then the per-CCX overclock (the "fp64" profile).
4. A final overnight test of the combination, and a week of normal use while watching the ECC and MCE counters.

## Preparations

1. **Save the BIOS settings**: Tool > ASUS User Profile > save the 3466 settings to profile 1 ("agx.fi 3466") **and**
   to a USB stick (the profiles are lost when the BIOS is flashed). Photograph the Ai Tweaker pages, too. The computer
   is at stock since 2026-11-26; if the 3466 settings were not saved, re-enter them from
   [agx.fi](https://agx.fi/it/hardware.html#bios-settings) and check them against the ZenTimings report
   ([RAM.md](RAM.md#step-0-preparations)).
2. **Windows and BitLocker**: changes to the BIOS can make BitLocker ask for the recovery key. Have the key at hand
   (Microsoft account or a printout) before the first boot to Windows after a change.
3. **Linux packages**:
   ```bash
   sudo apt install stressapptest stress-ng rasdaemon
   sudo systemctl enable --now rasdaemon
   ```
   mprime (Prime95 for Linux) from [mersenne.org](https://www.mersenne.org/download/), and y-cruncher from [numberworld.org](http://www.numberworld.org/y-cruncher/) (static Linux build; extract it into
   its own directory). [OCCT](https://ocbase.com/) has a Linux version too.
4. **Windows tools** (optional, but ZenTimings is needed after each RAM step: its JSON export goes into
   [`zentimings/`](zentimings)):
   [ZenTimings](https://github.com/irusanov/ZenTimings), [HWiNFO64](https://www.hwinfo.com/),
   [TestMem5](https://github.com/CoolCmd/TestMem5) with the 1usmus_v3 and anta777 configs,
   [y-cruncher](http://www.numberworld.org/y-cruncher/), [CoreCycler](https://github.com/sp00n/corecycler).
5. **Benchmarks**: `uv sync`, then one baseline run before any change (done on 2026-11-26 for stock and for 3466).
6. **Before each test**: stop vLLM (`docker compose stop` in its directory) and other heavy programs; the results
   vary by 2-5 % from run to run anyway, so repeat a run when a difference is small.

## Recovery

| Problem | What to do |
| --- | --- |
| No POST after a change | Wait: the board retries the memory training and loads safe settings itself after a few failures. Otherwise press **Safe Boot** (boots with safe settings but keeps the changes, so that they can be fixed in the BIOS), and as the last resort **Clear CMOS** (rear I/O) and load a saved profile |
| Q-code on the LiveDash / Q-LED | **07**: FCLK above the IO die's limit; **50-55**: memory training or invalid speed; **56-5A**: CPU errors; **0E**/**0F**: microcode (manual E23176 and 1usmus) |
| A corrupted BIOS | the second BIOS chip (BIOS switch button), or BIOS FlashBack from a USB stick in the FlashBack port (file renamed to `Z2E.CAP`, hold the button for 3 s) |
| Linux does not boot cleanly after an unstable session | `fsck` runs on its own; check `journalctl -b -1 -p err` and the ECC counters |

Unstable memory can corrupt files that are written during the test. Keep the backups current, and do not run the
stress tests while important writes are in progress.

## Benchmarks and monitoring

The scripts are in [`bench/`](bench) and use the `pyproject.toml` of the repository root:

```bash
uv sync
uv run z2e/bench/bench.py run --label pbo-200 --note "PBO Manual 400/280/400, +200 MHz, scalar 1X"
uv run z2e/bench/bench.py run --label quick-test --quick    # ~2 min instead of ~5 min
uv run z2e/bench/bench.py compare --relative                # table of all runs, in % of the first
uv run z2e/bench/monitor.py                                 # live sensors and ECC errors during a stress test
uv run z2e/bench/corecycle.py --minutes 2                   # per-core stability test (PBO boost, per-CCX ratios)
uv run z2e/zentimings/zentimings.py --diff                  # the memory settings of the ZenTimings reports
```

| Script | What it does |
| --- | --- |
| [`bench.py`](bench/bench.py) | memory bandwidth ([`membw.c`](bench/membw.c), STREAM-style) and latency ([`latency.c`](bench/latency.c)), DGEMM (NumPy/OpenBLAS) and AVX2 FMA ([`fma.c`](bench/fma.c)) on 1 and 32 cores, sysbench 1 thread; records the temperatures, voltages, power, clocks and the ECC counters during each test; saves JSON into [`results/`](results) |
| [`monitor.py`](bench/monitor.py) | prints Tctl, Tccd, Vcore, SoC voltage, core/SoC power, VRM, DIMM and water temperatures, clocks and the ECC errors every 2 s; warns about new ECC errors, hot CPU or DIMMs; optional CSV log |
| [`corecycle.py`](bench/corecycle.py) | loads one core at a time (stress-ng with verification, or any command) and reports its clock, the voltage and failures; the Linux counterpart of CoreCycler |
| [`sensors.py`](bench/sensors.py) | the sysfs readers used by the others (no root needed) |
| [`zentimings.py`](zentimings/zentimings.py) | reads the JSON reports of ZenTimings (Windows; CRLF or LF) and prints the clocks, voltages, timings (also in ns), termination and drive strengths, side by side; `--diff` for the differences only |

The C benchmarks are compiled with `gcc -O3 -march=native -fopenmp` into `bench/build/` on the first run.
The `fma_all` test is the FP64 ceiling: 16 FLOP per cycle per core, so its GFLOPS / 512 is the effective all-core
clock in GHz.

## Sources

The main source is Yuri "1usmus" Bubliy's
[Threadripper 3000 overclocking deep dive on the ROG Zenith II Extreme](https://www.techpowerup.com/review/amd-ryzen-threadripper-3000-overclocking-deep-dive-asus-rog-zenith-ii-extreme/)
(TechPowerUp, 2020-02-07). It was done with a 3960X, BIOS 0702 and single-rank Samsung B-die, so its memory results are
an upper bound for this system. The other sources are listed in [`RAM.md`](RAM.md#sources) and
[`CPU.md`](CPU.md#sources), and the BIOS settings of this computer are on
[agx.fi](https://agx.fi/it/hardware.html#bios-settings).
