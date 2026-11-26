# CPU overclocking: Threadripper 3970X on the ROG Zenith II Extreme

Step-by-step instructions for overclocking the CPU of agx-z2e. Not applied yet: these are the instructions for the
first try. Read [`README.md`](README.md) first (preparations, recovery, benchmarks), and do the [RAM](RAM.md) first:
a memory overclock that is not stable makes every CPU test unreliable.

## Starting point

| Item | Value |
| --- | --- |
| CPU | Threadripper 3970X (Zen 2 "Castle Peak"): 32 cores in 4 CCDs of 2 CCXs (4 cores and 16 MB L3 each), base 3.7 GHz, boost 4.5 GHz, TDP/PPT 280 W |
| Cooling | custom water loop: EK-Quantum Momentum ROG Zenith II Extreme block (CPU and VRM), 2 x 480 + 2 x 360 mm radiators, 2 D5 pumps; 36 °C water at idle |
| VRM | 16 phases (Infineon TDA21472, 70 A each), ~560 A realistic for the CPU (1usmus); water-cooled here |
| PSU | Corsair AX1600i |
| Settings now | PBO Auto, Core Performance Boost Auto, CPU Core Ratio Auto, CPU Core Voltage Auto, CPU Load-line Calibration Auto, Performance Enhancer Auto ([agx.fi](https://agx.fi/it/hardware.html#bios-settings)); BIOS 2601 |
| Linux | `amd-pstate-epp` (supported on TRX40 since Linux 6.9), governor `powersave`, EPP `balance_performance`; preferred cores (`prefcore`) enabled |

Measured on 2026-11-26 ([`results/`](results), `bench.py`), with the RAM at DDR4-3466 (at stock RAM, `fma_all`
reached 3.86 GHz, 1978 GFLOPS: see below):

| Load | Clock | Power, temperature | Throughput |
| --- | --- | --- | --- |
| 1 thread | up to 4.44 GHz (4.09-4.19 GHz effective with AVX2 FMA) | Vcore up to 1.40 V | DGEMM 53-55 GFLOPS, FMA 66 GFLOPS |
| 32 threads, AVX2 FMA (`fma_all`) | **3.81 GHz** effective | **126 W** core (+21 W SoC), Tctl 66-68 °C | **1952 GFLOPS** = 95 % of 16 FLOP/cycle x 32 cores x 3.81 GHz |
| 32 threads, DGEMM (OpenBLAS) | ~3.8 GHz | ~130 W core, Tctl 74-76 °C | 964-1017 GFLOPS (OpenBLAS reaches only half of the peak) |

**The all-core clock is not limited by the power or the temperature** at stock: the full AVX2 load stops at 3.81 GHz
with 126 W of the 280 W PPT, at 66 °C. What limits it is the boost algorithm's voltage/frequency limit (the
reliability model, "FIT"), i.e. the CPU does not *want* more voltage with all cores loaded. Raising only the PBO power
limits will therefore change little for FP64 (as 1usmus found: "an unreasonable increase in TDP with a mediocre
increase in CPU frequencies"); what can help is **PBO Scalar** (it relaxes the FIT limit) and above all a **manual
per-CCX overclock** (it sets the voltage directly).

**The memory overclock costs a little all-core clock under PBO.** With the RAM at stock (SOC 0.885 V, 6 W SoC power)
`fma_all` ran at 3.86 GHz with Vcore 1.172 V; at DDR4-3466 (SOC 1.03 V, 22 W) at 3.81 GHz with 1.147 V (2026-11-26).
So keep the SOC voltage no higher than the memory needs ([RAM.md](RAM.md)). The manual per-CCX overclock of Step 3
does not depend on this.

## The knobs of Zen 2

- **No Curve Optimizer**: it is Zen 3 and newer only. The PBO settings of Zen 2 are PPT/TDC/EDC, PBO Scalar (1X-10X)
  and Max CPU Boost Clock Override (+0 to +200 MHz in 25 MHz steps)
  ([SkatterBencher, 3990X on this board](https://skatterbencher.com/2022/02/18/skatterbencher-36-amd-ryzen-threadripper-3990x-overclocked-to-4500-mhz/)).
- **Manual overclock**: CPU Core Ratio (all cores) or **CPU Core Ratio (Per CCX)** plus a fixed CPU Core Voltage.
  It disables the boost: the light-load single-thread boost to 4.45 GHz is lost.
- **No hybrid mode on Linux**: ClockTuner for Ryzen (CTR 2.x supports the 3970X) has a "Hybrid OC" that switches between
  a per-CCX overclock and the stock boost, but it is a Windows program that applies the settings at runtime. ASUS's
  Dynamic OC Switcher does not exist on TRX40.

Because of the last two points, there is no single best setting for all three goals. The plan is **two BIOS profiles**
(Tool > ASUS User Profile, 8 slots):

| Profile | For | Settings | Expected (my estimate) |
| --- | --- | --- | --- |
| **daily** | games, desktop, vllm-rtx3090-flash-next, short simulations | PBO with +200 MHz and modest limits/scalar ([Step 2](#step-2-pbo-the-daily-profile)) | 1T +0-3 %, all-core +0-5 % |
| **fp64** | long FP64 simulation runs | per-CCX manual overclock ([Step 3](#step-3-per-ccx-manual-overclock-the-fp64-profile)) | all-core +8-12 % (4.1-4.25 GHz), 1T -3-6 % |

Switching takes a reboot into the BIOS. If the difference turns out small, keep only the daily profile.

## Voltage and temperature limits

Measured by 1usmus for Zen 2 ([TechPowerUp, page 3](https://www.techpowerup.com/review/amd-ryzen-threadripper-3000-overclocking-deep-dive-asus-rog-zenith-ii-extreme/3.html)),
as the **effective voltage under load** (after the load-line), not the set value:

| Load | Daily maximum | Absolute (FIT) maximum, with degradation risk |
| --- | --- | --- |
| all cores loaded | **1.325 V** | 1.380 V |
| one core loaded | 1.419 V (the stock boost does this by itself) | 1.487 V |

- Read the effective voltage as **`SVI2_Core`** of zenpower (`monitor.py`: `Vcore`), the same as
  "CPU Core Voltage (SVI2 TFN)" in HWiNFO on Windows. For a manual all-core overclock, stay at **≤ 1.30 V under
  full AVX2 load** with some margin, as the fp64 profile will run for hours.
- Temperature: Tctl/Tdie max 95 °C (throttling). Aim for **≤ 85 °C** in the worst case (FMA/Prime95 small FFT);
  1usmus: −5 MHz per +1 °C of the boost clock, so cooling is also performance.
- VRM (`monitor.py`: `VRM`): stays cool on the water block (1usmus: 55 °C at 400 W on the stock heatsink with fans).
- **Warranty**: PBO and manual overclocking are outside AMD's specifications and not covered.

## Step 0: preparations

1. The RAM is done and stable ([RAM.md](RAM.md)).
2. Do the [preparations of README.md](README.md#preparations).
3. On Windows (optional but useful): run HWiNFO64 and note the stock **PPT, TDC and EDC limits** of the CPU (the
   "CPU PPT/TDC/EDC Limit" sensors). I could not find confirmed stock TDC/EDC values for the 3970X.
4. Run `uv run z2e/bench/corecycle.py --minutes 1` once at stock: it shows the single-core clock of each core, which
   is the real core quality ranking (see [Core ranking](#core-ranking)).

## Step 1: the free gains in Linux

Before touching the BIOS, check what the OS settings give. `amd-pstate-epp` with `powersave` + `balance_performance`
lets cores ramp up a bit later than `performance` does, which can matter for frame times.

```bash
cat /sys/devices/system/cpu/cpufreq/policy0/energy_performance_preference   # balance_performance
powerprofilesctl set performance   # the KDE power profile "Performance": EPP performance on all cores
uv run z2e/bench/bench.py run --label epp-performance --note "powerprofilesctl performance"
powerprofilesctl set balanced      # back
```

Compare with `bench.py compare --relative`. Throughput tests barely change (the cap is the boost algorithm, not EPP);
the difference shows in games (frame time) and in short bursts. Gamemode (`gamemoderun %command%` in Steam) switches
to `performance` for the game's duration only.

The same applies to the CPU expert pool of
[`vllm-rtx3090-flash-next`](../../agx-ai/vllm-rtx3090-flash-next/README.md): its 8 threads alternate between spinning
and ~0.2 ms bursts of work, and each layer waits for the slowest thread, so a core that ramps up late costs time in
every layer (the flash-next README lists EPP `performance` as an idea for this reason). Measure its decode speed with
both settings; if `performance` helps, it can be set only for the pool's CPUs (1, 5, ..., 29 and the loaders 2, 6, ...,
30) instead of the whole system, e.g. in a systemd unit that starts with the container:

```bash
for c in 1 2 5 6 9 10 13 14 17 18 21 22 25 26 29 30; do
    echo performance | sudo tee /sys/devices/system/cpu/cpu$c/cpufreq/energy_performance_preference
done
```

**Pinning a game to one CCD** (experiment): Threadripper's latency between CCDs (~80-120 ns) is higher than within a
CCX. Games that do not scale beyond 8 cores can gain from staying inside one CCD and its 2 x 16 MB L3. The best-ranked
CCX is CCX 5 (cores 20-23, see [Core ranking](#core-ranking)), on the CCD of cores 16-23. Steam launch option:
`taskset -c 16-23,48-55 %command%` (the logical CPUs 48-55 are the SMT siblings of cores 16-23). Measure the FPS with
and without (MangoHud). This is the Linux equivalent of Ryzen Master's Game Mode, which disables 3 of the 4 CCDs;
reviews found that Game Mode helps only a few games on TR 3000.

## Step 2: PBO (the daily profile)

Ai Tweaker > Precision Boost Overdrive (use only this menu; the same settings in Advanced > AMD Overclocking and in
AMD CBS > NBIO > XFR Enhancement stay at Auto):

### 2a: boost clock override

| Setting | Value |
| --- | --- |
| Precision Boost Overdrive | Manual |
| PPT / TDC / EDC Limit | **400 W / 280 A / 400 A** (as a start; ~1.4 x stock, well within the water-cooled VRM) |
| Precision Boost Overdrive Scalar | 1X |
| Max CPU Boost Clock Override | **+200MHz** |
| Platform Thermal Throttle Limit | Auto (95 °C) |
| Core Performance Boost | Auto (enabled) |
| Global C-state Control (AMD CBS > CPU Common Options) | Auto (enabled): idle cores must sleep for the active ones to boost |
| Performance Enhancer | Auto (its levels set a high Vcore and the CPU throttled almost immediately in Tom's Hardware's test) |

Test (see [Testing](#testing)): `bench.py run --label pbo-200`, `corecycle.py` over all cores (2 min each, ~1 h), the
quick all-core test. The +200 MHz only raises the clock ceiling of light loads, so the single-core test matters most:
KitGuru saw 4.49-4.52 GHz instead of 4.47-4.5 GHz on a 3970X, so the gain may be small. If a core fails in
`corecycle.py`, try +150, +100 MHz.

### 2b: PBO Scalar

Raise the scalar step by step: **1X → 4X → 7X → 10X**, and for each run `bench.py run --label pbo-200-s4` etc.
Watch `fma_all` (effective MHz), `fma_1t` and the voltages: the scalar lets the CPU use more voltage for longer at a
given load. Keep the **lowest scalar that gives a measurable gain**, and none if the gain is within noise (~2 %): a
higher scalar means more voltage over the years for little clock (SkatterBencher: +85-165 MHz in Prime95 with scalar
10X and unlimited power on a 3990X, at 95 °C).

### 2c: power limits

Only if `fma_all` or Prime95 small FFT shows the CPU *at* the PPT, TDC or EDC limit after 2b (HWiNFO on Windows shows the
percentage of each limit; on Linux, compare `monitor.py`'s core + SoC power with the PPT), raise that limit further.
1usmus's unlimited run on a 3960X used 377 W PPT, 259 A TDC and 286 A EDC for ~4.06 GHz all-core in Prime95 at 85 °C.

Save as BIOS profile **"daily"**.

## Step 3: per-CCX manual overclock (the fp64 profile)

The method of 1usmus ("intelligent overclocking"): every CCX gets its own maximum stable ratio at one common voltage.
His 3960X gained +7.5 % in Cinebench R20 nT over stock at 1.35 V; his voltage/frequency curve for AVX2
(3960X, LinX) is a good guide for the 3970X:

| All-core GHz (AVX2) | 3.80 | 3.90 | 4.00 | 4.05 | 4.10 | 4.15 | 4.20 | 4.25 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Minimum Vcore (V) | 1.05 | 1.08 | 1.12 | 1.14 | 1.19 | 1.22 | 1.28 | 1.32 |

Above ~4.05 GHz the voltage rises steeply; 4.1-4.2 GHz is the realistic window below 1.30 V
(3970X reviews: KitGuru 4.1 GHz at 1.25 V under load, Wccftech 4.2 GHz at 1.31 V, AnandTech up to 4.3 GHz).

### 3a: all-core baseline

| Setting (Ai Tweaker) | Value |
| --- | --- |
| Precision Boost Overdrive | Disabled |
| CPU Core Ratio | **40.00** (4.0 GHz) |
| CPU Core Voltage | Manual, **1.200 V** |
| External Digi+ Power Control > CPU Load-line Calibration | **Level 3** (see below) |
| CPU Power Phase Control | Extreme (all 16 phases; 1usmus) |
| CPU Current Capability | Auto (raise to 120 % only if the VRM trips under load) |
| Performance Bias | Auto |

**Load-line**: compare the set voltage, idle `Vcore` and the full-load `Vcore` (`fma_all`) in `monitor.py`. A
droop of 0.03-0.06 V under full load is healthy; raise the LLC level if it droops more, lower it if the load voltage
overshoots the set value. Sources disagree on the level (KitGuru used Level 7, SkatterBencher Level 1, 1usmus Auto),
so measure. The voltage limit applies to the **load** voltage.

Test with `bench.py run --label oc-40-1200 --tests fma_all,dgemm_all` and the quick all-core test. Then raise the
ratio by 0.25 (25 MHz) steps, or lower the voltage by 0.0125 V steps, to find the minimum stable voltage for
4.0, 4.1 and 4.2 GHz. Stop at a load voltage of 1.30 V or a Tctl of 85 °C in Prime95 small FFT.

### 3b: per CCX

1. Ai Tweaker > **CPU Core Ratio (Per CCX)**. Keep the voltage of the all-core result of 3a (e.g. the voltage of
   4.1 GHz).
2. Raise one CCX at a time by 25 MHz and test it alone with `corecycle.py --cores <its cores>` plus the all-core
   test. Start with the best-ranked CCX (CCX 5, then 2, 3 and 0; see [Core ranking](#core-ranking)).
   1usmus's per-CCX result on a 3960X at 1.35 V was 4325-4475 MHz, i.e. a spread of 150 MHz between the CCXs.
3. **Verify the numbering**: the BIOS may count the CCXs 1-8 or 0-7, by CCD or otherwise. Set one CCX 200 MHz
   lower than the others and run `corecycle.py --minutes 0.2`: the cores of that CCX show the lower clock.
4. Run the long and the final tests (see [Testing](#testing)), including the real simulation code with a result
   that can be checked.
5. Save as BIOS profile **"fp64"**.

**Side effects**: the 1T clock is the highest per-CCX ratio (e.g. 4.3 GHz instead of 4.45 GHz: games −3-6 %). The
idle power rises with a fixed voltage; check `monitor.py`'s idle core power. The full-load power rises a lot: 1usmus
measured 337 W package for the per-CCX overclock at 1.35 V; the 2 x 480 + 2 x 360 mm loop is sized for it, but watch
the water temperature in long runs.

## Core ranking

The factory ranking of this CPU (ACPI CPPC `highest_perf`, read 2026-11-26; Linux logical CPUs 0-31 are the physical
cores and 32-63 their SMT siblings; CCX = L3 cache id):

| CCX | Cores (CPUs) | CPPC highest_perf |
| --- | --- | --- |
| 0 | 0-3 | 186 / 181 / 176 / 171 |
| 1 | 4-7 | 166 (unranked) |
| 2 | 8-11 | 226 / 221 / 216 / 211 |
| 3 | 12-15 | 206 / 201 / 196 / 191 |
| 4 | 16-19 | 166 (unranked) |
| **5** | **20-23** | **241 / 241 / 236 / 231** (the best cores) |
| 6 | 24-27 | 166 (unranked) |
| 7 | 28-31 | 166 (unranked) |

```bash
for c in $(seq 0 31); do echo "cpu$c CCX $(cat /sys/devices/system/cpu/cpu$c/cache/index3/id) $(cat /sys/devices/system/cpu/cpu$c/acpi_cppc/highest_perf)"; done
```

Linux uses this ranking for scheduling (prefcore), so single-threaded loads already run on CCX 5. The ranking is a
hint only: 1usmus found that the factory labels did not match the minimum voltages he measured per core. The
single-core clocks from `corecycle.py` at stock are the better measure.

## Testing

| Test | Linux | Windows | What it finds |
| --- | --- | --- | --- |
| Quick (10-15 min) | `bench.py run --quick`; `stress-ng --vecfp 32 --verify --timeout 10m` | Cinebench R23/2024 nT 10 min | gross instability, temperatures |
| Single core | `corecycle.py --minutes 2` (stress-ng with verification on one core at a time, ~1 h) | [CoreCycler](https://github.com/sp00n/corecycler) with Prime95 SSE/AVX2 | PBO +MHz instability on individual cores |
| Heat | mprime (Prime95) torture test, **small FFTs**, 30 min | Prime95 small FFT | the worst-case power and temperature |
| Long (1-2 h) | y-cruncher stress test (all components); [OCCT Linux](https://ocbase.com/news/occt-linux-official-release) CPU Linpack AVX2; mprime Blend | y-cruncher, OCCT | computational errors under realistic AVX2 loads |
| Final (overnight) | y-cruncher stress + the simulation code with a known result | | rare errors |

- Watch `monitor.py` in a second terminal: Tctl, `Vcore` (effective), core power, VRM, and ECC.
- **Machine check errors** are the CPU's equivalent of corrected ECC errors: any of them means not stable.
  `sudo ras-mc-ctl --errors`, `journalctl -k -b | grep -iE "mce|hardware error"`. On Windows: Event Viewer >
  System, WHEA-Logger events 18/19.
- A Level1Techs thread reports Prime95 AVX2 small-FFT errors on *stock* 3960X/3970X systems, traced to VRM voltage
  dips and fixed with LLC and VRM settings
  ([thread](https://forum.level1techs.com/t/amd-threadripper-3970x-under-heavy-avx2-load-defective-design-no-but-there-is-an-issue/153883)).
  If that happens here at stock, set the LLC to a higher level before any overclocking.

## Log

| Date | Settings | Result |
| --- | --- | --- |
| 2026-11-26 | stock (PBO Auto), RAM as on agx.fi (DDR4-3466 CL20) | baseline: 1T 4.44 GHz, `fma_1t` 66 GFLOPS (4.10 GHz), `fma_all` 1952 GFLOPS at 3.81 GHz, 126 W core, Tctl 68 °C; DGEMM 1017 GFLOPS |
| 2026-11-26 | stock (PBO Auto), RAM at stock (DDR4-2666) | `fma_all` 1978 GFLOPS at 3.86 GHz, 134 W core + 6 W SoC; 1T the same; DGEMM 999-1038 GFLOPS |

## Sources

- Yuri "1usmus" Bubliy: [AMD Ryzen Threadripper 3rd Gen Overclocking Deep Dive, feat. ASUS ROG Zenith II Extreme](https://www.techpowerup.com/review/amd-ryzen-threadripper-3000-overclocking-deep-dive-asus-rog-zenith-ii-extreme/),
  TechPowerUp, 2020-02-07 (3960X, BIOS 0702; voltage limits and V/F curve on page 3, VRM on page 4, BIOS and PBO on
  page 5)
- [SkatterBencher #36: Threadripper 3990X on the ROG Zenith II Extreme](https://skatterbencher.com/2022/02/18/skatterbencher-36-amd-ryzen-threadripper-3990x-overclocked-to-4500-mhz/)
  (PBO knobs and limits of Zen 2, per-CCX overclocking)
- [KitGuru: Threadripper 3960X and 3970X review](https://kitguru.net/components/cpu/luke-hill/amd-ryzen-threadripper-3960x-3970x-cpu-review/3)
  (3970X on the Zenith II Extreme: stock, PBO +200 MHz, 4.1 GHz manual)
- [ComputerBase: Threadripper 3960X and 3970X review](https://www.computerbase.de/2019-11/amd-ryzen-threadripper-3960x-3970x-test/4/)
  (4.175 GHz, power and cooling)
- [AMD: Curve Optimizer FAQ](https://www.amd.com/content/dam/amd/en/documents/products/software-tools/faq-curve-optimizer.pdf)
  (Ryzen 5000 and newer only)
- [WikiChip: Zen 2 core](https://fuse.wikichip.org/news/2458/a-look-at-the-amd-zen-2-core/2) (2 x 256-bit FMA)
- [Linux amd-pstate documentation](https://kernel.org/doc/html/latest/admin-guide/pm/amd-pstate.html),
  [Phoronix: amd-pstate on TRX40 in Linux 6.9](https://www.phoronix.com/news/AMD-P-State-TRX40-Linux-6.9)
- [Tom's Hardware: ROG Zenith II Extreme review](https://www.tomshardware.com/reviews/asus-rog-zenith-ii-extreme-trx40/2)
  (Performance Enhancer)
- [ASUS ROG Zenith II Extreme user manual E23176](https://dlcdnets.asus.com/pub/ASUS/mb/SocketTRX4/ROG_ZENITH_II_EXTREME/E23176_ROG_ZENITH_II_EXTREME_UM_V3_draft1.pdf)
- [agx.fi: hardware and BIOS settings of agx-z2e](https://agx.fi/it/hardware.html)
