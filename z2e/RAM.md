# RAM overclocking: 8 x 16 GB Kingston KSM26ED8/16ME on the Zenith II Extreme

Step-by-step instructions for overclocking the memory of agx-z2e. Not applied yet: these are the instructions for
the first try. Read [`README.md`](README.md) first (preparations, recovery, benchmarks), and do the RAM before the
[CPU](CPU.md), with the CPU at its current settings.

## Starting point

| Item | Value |
| --- | --- |
| Modules | 8 x Kingston KSM26ED8/16ME (module PN 9965745-002.A00G): 16 GB DDR4-2666 CL19-19-19, 1.2 V, unbuffered ECC, **dual-rank** (2Rx8, 18 chips of 1Gx8), SPD tRFCmin 350 ns, sensor on the module ([datasheet](https://www.kingston.com/dataSheets/KSM26ED8_16ME.pdf)) |
| DRAM chips | **Micron 8 Gbit E-die** (the datasheet says "MICRON (E-DIE)"). Kingston may use either the 2666 bin (D9VPP) or the 3200 bin (D9WFL/D9WFP) of it ([PCN of the SODIMM sibling](https://media.kingston.com/pcn/PCN_KSM26SED8_16ME_C1.pdf)); the FBGA code is printed on the chips, which are under the water cooling here |
| Layout | 4 channels x 2 DIMMs per channel (2DPC) x 2 ranks = **4 ranks per channel**, the hardest load for the memory controller |
| Cooling | water-cooled (Alphacool D-RAM modules on Aurora Plexi X4 blocks): 40-42 °C on the module sensors (jc42) with 36 °C water |
| Settings now (2026-11-26) | **stock**: DDR4-2666 CL20 (the SPD's CL19 rounded up by GDM), all timings Auto, FCLK 1333 (1:1), SOC 0.885 V read |
| Previous overclock ([agx.fi](https://agx.fi/it/hardware.html#bios-settings)) | **DDR4-3466**, CAS 20, all other timings Auto, FCLK Auto (1733 MHz, 1:1), DRAM AB/CD 1.25 V, SOC 1.05 V, VDDG CCD/IOD 0.95 V |
| Theoretical bandwidth | 4 channels x 8 bytes x 2666 MT/s = 85.3 GB/s (3466: 110.9, 3600: 115.2, 3733: 119.5) |

Measured on 2026-11-26 (`bench.py`, [`results/`](results); 0 new ECC errors in both runs):

| Test | Stock DDR4-2666 | DDR4-3466 CL20 | 3466 vs stock |
| --- | --- | --- | --- |
| Read / triad, 32 threads | 64.1 / 47.6 GB/s | 78.7 / 59.4 GB/s | +23 % / +25 % |
| Read, 8 threads, 1 per CCX (`membw_8t`, as the CPU expert pool of vllm-rtx3090-flash-next) | 66.6 GB/s | 84.8 GB/s | **+27 %** |
| Latency (1 GiB pointer chase) | 107.1 ns | 91.2 ns | **−15 %** |
| SoC power (zenpower, under a load) | 6 W | 22 W | +16 W |

The 3466 overclock therefore gave about as much bandwidth as its +30 % of clock (+27 % with the 8 threads of the
expert pool), and flash-next decoded 7-16 % faster with it
([its README](../../agx-ai/vllm-rtx3090-flash-next/README.md#radeon-vii-in-prefill-and-automatic-re-ranking-2026-11-25):
chat 54.3 → 60.4, generation at 6.4k 67.9 → 72.4, edits 69.8 → 81.0 t/s, 2026-11-24/25). All timings of the 3466
setting except CAS were Auto, i.e. as loose in nanoseconds as at 2666 (see [below](#what-auto-uses-zentimings-2026-11-26)).
What is left on top of 3466:

- **Frequency: +4 % at most** (3600 / FCLK 1800; 3733 / FCLK 1866 is the 1:1 ceiling of Threadripper 3000 and
  depends on the IO die).
- **Timings: the bigger part.** In 1usmus's tests on this board, tuned timings at the same frequency gave most of the
  memory gains (latency 102 → 71 ns, 3DMark CPU +34 %, Battlefield V 170 → 221 FPS, AIDA64 read 67 → 104 GB/s against
  the failsafe settings; [TechPowerUp](https://www.techpowerup.com/review/amd-ryzen-threadripper-3000-overclocking-deep-dive-asus-rog-zenith-ii-extreme/)).
  Those were single-rank Samsung B-die, which tightens much further than dual-rank Micron E-die, so expect less:
  my estimate is +5-10 % read bandwidth and 80-85 ns latency.

## What Auto uses (ZenTimings, 2026-11-26)

ZenTimings reports of both settings, read with `uv run z2e/zentimings/zentimings.py`
([`zentimings/`](zentimings); all 4 channels identical):

| | Stock | 3466 CL20 |
| --- | --- | --- |
| MT/s, MCLK / UCLK / FCLK | 2666, 1333 / 1333 / 1333 | 3466, 1733 / 1733 / 1733 |
| VDDCR SOC / VDDG IOD (read) | 0.885 V / 0.897 V | **1.031 V** / 0.947 V (set: 1.05 V / 0.95 V) |
| CL-RCDRD-RCDWR-RP-RAS-RC | 20-19-19-19-43-62 | 20-24-24-24-56-80 |
| ... in ns | 15.0-14.3-14.3-14.3-32.3-46.5 | **11.5**-13.8-13.8-13.8-32.3-46.2 |
| tRFC | 467 = 350 ns | 606 = 350 ns |
| RRDS / RRDL / FAW | 4 / 7 / 28 | 6 / 9 / 37 |
| WTRS / WTRL / WR / RTP | 4 / 10 / 20 / 10 | 5 / 13 / 26 / 14 |
| RDWR / WRRD | 11 / 1 | 14 / 7 |
| RDRDSCL / WRWRSCL; SD / DD | 4 / 4; 5-5-7-7 | 5 / 5; 5-5-7-7 |
| GDM, Cmd, Power Down | on, 1T, off | on, 1T, off |
| ProcODT; RttNom / Wr / Park | 43.6 Ω; RZQ/6 / RZQ/3 / RZQ/1 | the same |
| CAD bus Clk / AddrCmd / CsOdt / Cke | 24 / 20 / 24 / 24 Ω | the same |

What this means:

- **Auto keeps the SPD's nanoseconds.** At 3466, only CAS (set to 20) is tighter than at 2666; tRCD, tRP, tRAS, tRC
  and tRFC are the same in nanoseconds. All of the 3466 gain came from the transfer rate, the FCLK and CAS. The
  timings are untouched, which is where [Steps 3-5](#step-3-primary-timings) come in.
- **The termination and the CAD bus did not change between 2666 and 3466.** They are already close to 1usmus's
  recommendation, so [Step 1](#step-1-fix-the-termination-and-the-drive-strengths) only pins them.
- **GDM on, 1T and Power Down off** are already the Auto values.
- **The SOC reads ~0.02 V below the setting** (1.031 V for 1.05 V), and 0.885 V at stock. The SOC voltage costs
  power: 22 W instead of 6 W under a load. The DRAM voltage is not in the report (the BIOS table of this board does
  not give it).

## Rules

1. **Change one thing at a time** and run at least the quick test after each change (see [Testing](#testing)).
2. **ECC hides errors.** A memory overclock that is not stable produces *corrected* errors (CE) that the stress test
   never sees. **The criterion is zero new corrected errors**, not "the test passed". `monitor.py` and `bench.py`
   show the EDAC counters. Single-bit errors that keep being corrected also mean that a double-bit error (a crash or
   silent corruption) is only a matter of time.
3. **Set everything that matters manually.** On Auto, the BIOS changes voltages (VDDG, PLL) and secondary timings
   when the frequency changes (1usmus: "VDDG and PLL voltages had a mind of their own" on Auto).
4. **Write down every value** in a table here (see [Log](#log)) and save each stable state in a BIOS profile
   (Tool > ASUS User Profile).
5. **Voltage limits for daily use:**

   | Voltage | Now | Daily maximum | Source |
   | --- | --- | --- | --- |
   | DRAM AB / CD | 1.25 V (at 3466) | **1.40 V** (water-cooled), stay below 50 °C on the modules | E-die is commonly run at 1.35-1.45 V; ComputerBase used 1.41 V for 3800 on single-rank E-die; agx.fi: 1.4 V with good cooling. The DRAM voltage has 0.01 V steps |
   | VDDCR SOC (CPU SOC Voltage) | 1.05 V (at 3466; reads 1.031 V) | **1.10 V** (absolute 1.15 V) | 1usmus ran 8 DIMMs at 3733 with 1.025 V (1.1 V read back); forums: ≤ 1.15-1.2 V for Zen 2 |
   | VDDG CCD / VDDG IOD | 0.95 V (at 3466) | **1.05 V**, and at least 0.05 V below SOC | 1usmus: 0.95 V is enough for FCLK 1800, safe up to 1.1 V; VDDG is derived from SOC, so SOC must be higher |
   | CLDO VDDP | Auto (~0.9 V) | leave at Auto | 1usmus: 0.9 V trains everything from 2133 to 4333 |


## Step 0: preparations

1. Do the [preparations of README.md](README.md#preparations): BIOS profile of the current state, the BitLocker
   recovery key, `uv sync`, stress tools, `rasdaemon`.
2. **Record the timings that Auto actually uses.** Done on 2026-11-26 for stock and for 3466: see
   [What Auto uses](#what-auto-uses-zentimings-2026-11-26). After each step, save a new report from
   [ZenTimings](https://github.com/irusanov/ZenTimings) on Windows (the JSON export, into
   [`zentimings/`](zentimings), named like `2026-11-26_3466MHz_CL20.json`) and compare it with the previous one:
   ```bash
   uv run z2e/zentimings/zentimings.py --diff
   ```
   The report shows what the memory controller actually uses, which can differ from what was entered in the BIOS.
   Linux has no working equivalent for Castle Peak (ZenTimings is Windows-only; ryzen_smu does not read the PM table
   of Castle Peak and TuxTimings targets Zen 5).
3. **Check that ECC errors are reported.** ECC is on (`/sys/devices/system/edac/mc/mc0` exists with 16 ranks, i.e.
   `amd64_edac` drives the memory controller, and dmidecode shows "Multi-bit ECC"). Check that the counters are at 0:
   ```bash
   grep . /sys/devices/system/edac/mc/mc0/{ce,ue}_count
   sudo ras-mc-ctl --summary   # after installing rasdaemon
   ```
   The ECC setting is Advanced > AMD CBS > UMC Common Options > DDR4 Common Options > Common RAS > ECC Configuration >
   **DRAM ECC Enable**: keep it at Auto (= enabled with ECC modules) or set Enabled. The corrected errors seen during
   the overclocking itself (Step 3 or 4 typically produces some) prove that the reporting works; on a Zenith II
   Extreme Alpha with a 3990X, Windows logged them as WHEA event 47
   ([Passmark forum](https://forums.passmark.com/memtest86/53909-ecc-injection-and-3990x?p=53929)).
4. **Restore 3466 and test it** for 1 hour (`stressapptest`, see [Testing](#testing)). The computer is at stock now.
   Load the 3466 profile (or enter the [agx.fi](https://agx.fi/it/hardware.html#bios-settings) values: DDR4-3466,
   CAS 20, DRAM 1.25 V, SOC 1.05 V, VDDG 0.95 / 0.95 V), check with a ZenTimings report that it matches
   `2026-11-26_3466MHz_CL20.json` (`--diff` shows only the date and the temperatures), and run
   `bench.py run --label 3466-2`. The first 3466 run may have had other load (its single-thread results were 4 %
   lower than at stock, which the memory does not explain). The 3466 settings have never been verified with the ECC
   counters. If corrected errors appear already now, raise the DRAM voltage to 1.30 V or go back to 3200 before going
   further.

## Step 1: fix the termination and the drive strengths

Set the values that Auto used at both 2666 and 3466 (ZenTimings, 2026-11-26) manually in the BIOS
(Ai Tweaker > DRAM Timing Control, near the end of the list), so that they stay the same at 3600:

| Setting | Value | Auto used (2666 and 3466) | Why |
| --- | --- | --- | --- |
| ProcODT | **43.6 Ω** | 43.6 Ω | within 1usmus's 36.9-53.3 Ω for dual-rank |
| RttNom / RttWr / RttPark | **RZQ/6 / RZQ/3 / RZQ/1** | the same (40 / 80 / 240 Ω) | 1usmus: RZQ/7 / RZQ/3 / RZQ/1; RttNom RZQ/7 is a fallback in [Step 6](#step-6-if-it-is-not-stable) |
| MemCadBus Clk / AddrCmd / CsOdt / Cke DrvStren | **24 / 20 / 24 / 24 Ω** | the same | 1usmus: 24-20-20-24; CsOdt 20 is a fallback in Step 6 |
| Gear Down Mode | **Enabled** | Enabled | needed for 1T with 4 ranks per channel; rounds odd CAS latencies up to even (the SPD's CL19 runs as CL20) |
| Cmd2T | **1T** | 1T | with GDM enabled |
| Power Down Enable | **Disabled** | Disabled | power-down saves a few watts at idle but adds latency |

Run the quick test and `bench.py run --label 3466-fixed`. Nothing should change; this only stops the BIOS from
picking different values at a different frequency. Then save a ZenTimings report and check with `--diff` that only the
date changed.

1usmus's recommendation for 8 modules (dual-rank or 8 x single-rank) on HEDT
([TechPowerUp, page 6](https://www.techpowerup.com/review/amd-ryzen-threadripper-3000-overclocking-deep-dive-asus-rog-zenith-ii-extreme/6.html)):
ProcODT **36.9-53.3 Ω** for dual-rank; RttNom **RZQ/7** (34 Ω), RttWr **RZQ/3** (80 Ω), RttPark **RZQ/1** (240 Ω);
CAD bus **24-20-20-24** Ω (Clk-AddrCmd-CsOdt-Cke), with ClkDrvStren 30/40/60 helping with 8 modules.

## Step 2: frequency (DDR4-3600, FCLK 1800)

| Setting (Ai Tweaker) | Value |
| --- | --- |
| Ai Overclock Tuner | Manual |
| Memory Frequency | DDR4-3600MHz |
| FCLK Frequency | **1800MHz** (manual: on Auto, the board picks 2:1 above 3600) |
| DRAM AB Voltage / DRAM CD Voltage | 1.30 V |
| CPU SOC Voltage | Manual, VDDSOC Voltage Override 1.075 V |
| VDDG CCD / VDDG IOD Voltage Control | 0.95 V / 0.95 V |
| DRAM CAS# Latency | 20; all other timings still Auto (Auto scales them from the SPD, i.e. loosely) |

Boot. A cold boot or two after changing the FCLK is normal. If it does not POST:

- Q-code **07** right after the change: the FCLK is above what the IO die can do. More VDDG does not help
  (1usmus); go back to 1733.
- Q-codes **50-55** (memory initialization): raise DRAM to 1.35 V, or try ProcODT one step higher.
- The board usually recovers by itself after a few failed memory trainings (Mem Over Clock Fail Count); otherwise use
  the Safe Boot button or Clear CMOS (see [README.md](README.md#recovery)).

Then the quick test, the 1-hour test with zero ECC errors, and `bench.py run --label 3600-cl20`.
Expected: read +3-4 % (the FCLK rises with the memory clock, so the latency also drops a little).

**Optional: DDR4-3733, FCLK 1866.** 1usmus reached it with 8 single-rank modules at SOC 1.025 V and VDDG 0.95 V; his
3960X failed at FCLK 1889, and most IO dies top out at 1866-1900. Try it once with SOC 1.10 V, VDDG 1.00 V and DRAM
1.35 V. If it boots and passes 1 hour without ECC errors, keep it; if not (Q-code 07, or an FCLK that trains but
causes WHEA/MCE errors or USB/PCIe hiccups), stay at 3600. **Do not go above 3733 in 2:1 mode**: the memory gets
faster, but the fabric runs at half speed with much higher latency, which is slower for everything but bandwidth tests.

## Step 3: primary timings

E-die tightens CAS well with voltage, tRCD poorly. Lower one timing at a time, in this order. If a step is unstable,
first give it +0.02-0.03 V DRAM (up to 1.40 V); if that does not help, go back one step.

The "Auto" column is what Auto used at 3466 (ZenTimings, 2026-11-26), with the value that the same nanoseconds give
at 3600 in parentheses. Auto keeps the SPD's nanoseconds: tRCD and tRP are 13.9 ns at 3466 and 14.3 ns at 2666.

| Timing | Auto at 3466 (3600) | Try | Notes |
| --- | --- | --- | --- |
| DRAM CAS# Latency | 20 (set) | 18 → 16 | even values only (GDM). CL16 at 3600 needs ~1.38-1.40 V on E-die; CL18 is the realistic target for 4 ranks per channel |
| Trcdrd | 24 (25) | 22 → 20 → 19 → 18 | the weak timing of E-die; low bins need a high tRCD. The biggest step from Auto |
| Trcdwr | 24 (25) | same as Trcdrd, then try 2-4 lower | write tRCD is not critical but is free to lower |
| DRAM RAS# PRE Time (tRP) | 24 (25) | = Trcdrd | |
| DRAM RAS# ACT Time (tRAS) | 56 (58) | 42 → 38 → 36 | lower values gain nothing measurable |
| Trc | 80 (84) | tRP + tRAS | |

Run the quick test after each change and the 1-hour test at the end. `bench.py run --label 3600-cl18-...`.

## Step 4: tRFC

The refresh cycle time is long on E-die and gives a large part of the latency gain. Auto uses the SPD value
(350 ns): 467 clocks at 2666 and 606 at 3466 (ZenTimings), i.e. ~630 at 3600 (tRFC in clocks = ns x memory clock in
MHz / 1000, memory clock = 1800 at 3600).
E-die has a wall at ~300 ns that more voltage does not move
([ComputerBase](https://www.computerbase.de/2020-01/micron-rev.-e-test-crucial-ballistix-tactical-tracer-rgb-ryzen-3000/)).

| Trfc at 3600 | ns |
| --- | --- |
| 630 (Auto) | 350 |
| 576 | 320 |
| **560** | 311 |
| 540 | 300 (the wall) |

Try 576 → 560 → 540. Trfc2 and Trfc4 are not used in the normal refresh mode; leave them at Auto. A too-low tRFC
typically shows as corrected errors within minutes of `stressapptest`, and it gets worse with temperature:
re-check at the highest module temperature (the long test).

## Step 5: secondary and tertiary timings

Starting values from 1usmus's DDR4-3733 profile for 8 modules, adjusted for dual-rank 2DPC. Set them one group at
a time and test after each group:

| Group | Timings | Auto at 3466 | Value | Notes |
| --- | --- | --- | --- | --- |
| Activate | TrrdS / TrrdL / Tfaw | 6 / 9 / 37 | **4 / 6 / 16** | if unstable: 4 / 8 / 24 |
| Write recovery | Twr / Trtp | 26 / 14 | **12 / 8** | then try Trtp 6 |
| Write to read | TwtrS / TwtrL | 5 / 13 | **4 / 12** | |
| Turnarounds | Trdwr / Twrrd | 14 / 7 | **10 / 4** | 1usmus used 8 / 4 for single-rank; dual-rank 2DPC usually needs Trdwr 9-11 |
| Same/different rank | TrdrdSc / TrdrdScl / TwrwrSc / TwrwrScl | 1 / 5 / 1 / 5 | **1 / 4 / 1 / 4** | |
| Different DIMM | TrdrdSd / TrdrdDd / TwrwrSd / TwrwrDd | 5 / 5 / 7 / 7 | **Auto** (= 5 / 5 / 7 / 7) | these matter with 4 ranks per channel and are a common cause of errors that appear only under mixed load; Auto already uses the usual values |
| Others | Tcke / Trcpage | 0 / 0 | Auto / Auto | Zen 2 has no tREFI setting (Auto: 7.8 µs) |

The write latency (Tcwl) follows the CAS latency on Auto (18 at 3466 with CL20); leave it at Auto.

## Step 6: if it is not stable

In this order, one at a time:

1. DRAM voltage +0.02 V (up to 1.40 V).
2. **ProcODT** one step up (e.g. 36.9 → 40.0 → 43.6 → 48.0 Ω); for dual-rank, 1usmus recommends 36.9-53.3 Ω.
3. **RTT**: RttNom RZQ/7, RttWr RZQ/3 (or RZQ/2), RttPark RZQ/1.
4. **CAD bus** 24-20-20-24, then ClkDrvStren 30 → 40 → 60.
5. **SOC** +0.025 V (≤ 1.10 V) and VDDG IOD +0.025 V (keeping 0.05 V below SOC): helps the memory controller and the
   fabric.
6. **PMU training patterns**: Advanced > AMD CBS > UMC Common Options > DDR4 Common Options > Phy Configuration >
   PMU Training > PMU Pattern Bits Control: Manual, PMU Pattern Bits **10** (1usmus: 6-10, higher trains better but
   boots slower). Helps when the stability varies from boot to boot.
7. Errors only on one rank or channel: `monitor.py` prints the EDAC rank with errors (e.g. `mc0/rank10` =
   `csrow 1 channel 2`, see its `dimm_location`). A module that always fails first can be moved to the other
   DIMM of its channel; if one module is clearly weaker, it limits all.

## Testing

The order: a quick test after each change, the long test at the end of each step, and an overnight test at the end.
Watch `monitor.py` in a second terminal during each test: **any new CE fails the test**, as does a module above 50 °C
(1usmus: B-die modules lost stability above 52 °C; E-die is reported to be temperature sensitive too).

| Test | Linux | Windows | Duration |
| --- | --- | --- | --- |
| Quick | `stressapptest -M 100000 -s 600 -W` | TestMem5 with the 1usmus_v3 config, 3 cycles | 10-15 min |
| Long | `stressapptest -M 110000 -s 3600 -W --cc_test` and y-cruncher stress (VT3, N63, FFTv4) | TestMem5 anta777 "Extreme1" config, 3 cycles; Karhu RAM Test 10 000 % | 1-2 h |
| Final | `stressapptest -M 110000 -s 28800 -W` + `bench.py` + a day of normal use, including vllm-rtx3090-flash-next and a game | OCCT memory + y-cruncher | overnight |

- `stressapptest` ([Google](https://github.com/stressapptest/stressapptest), `sudo apt install stressapptest`):
  `-M` is in MB; leave ~15 GB for the system. Stop vllm-rtx3090-flash-next before the test: its container may use
  up to 71 GiB (`mem_limit`), mostly for the cold experts. `-W` uses CPU-heavy copies, which also loads the fabric;
  `--cc_test` adds cache coherency tests.
- y-cruncher (Linux build, [numberworld.org](http://www.numberworld.org/y-cruncher/)): the Stress Test of its menu,
  with most of the memory and the VT3, N63 and FFTv4 tests selected; it also finds CPU and fabric instability.
- Windows: also check Event Viewer > Windows Logs > System for **WHEA-Logger** events (event 47 = corrected memory
  error, 19 = corrected fabric/CPU error). HWiNFO counts them too.
- After the test: `sudo ras-mc-ctl --errors` and `journalctl -k -b | grep -iE "edac|mce|hardware error"`.

## Log

| Date | Settings | Result |
| --- | --- | --- |
| 2026-11-26 | DDR4-3466 CL20, others Auto, FCLK Auto, DRAM 1.25 V, SOC 1.05 V, VDDG 0.95/0.95 V | baseline: read 78.7 GB/s, triad 59.4 GB/s, 8 threads 84.8 GB/s, 91.2 ns; 0 CE since boot; not stress tested. ZenTimings: `2026-11-26_3466MHz_CL20.json` |
| 2026-11-26 | stock: DDR4-2666 CL20 (Auto), FCLK 1333, SOC Auto (0.885 V) | read 64.1 GB/s, triad 47.6 GB/s, 8 threads 66.6 GB/s, 107.1 ns; 0 CE. ZenTimings: `2026-11-26_stock.json` |

## Sources

- Yuri "1usmus" Bubliy: [AMD Ryzen Threadripper 3rd Gen Overclocking Deep Dive, feat. ASUS ROG Zenith II Extreme](https://www.techpowerup.com/review/amd-ryzen-threadripper-3000-overclocking-deep-dive-asus-rog-zenith-ii-extreme/),
  TechPowerUp, 2020-02-07 (3960X, BIOS 0702, 8 x 8 GB single-rank B-die; DDR4-3733 CL16 1:1 with SOC 1.025 V,
  VDDG 0.95 V; page 6 for ProcODT, RTT, CAD bus, VDDG, FCLK limits and the full timing set)
- [Kingston KSM26ED8/16ME datasheet](https://www.kingston.com/dataSheets/KSM26ED8_16ME.pdf),
  [PCN for the 3200-bin E-die](https://media.kingston.com/pcn/PCN_KSM26SED8_16ME_C1.pdf)
- [ComputerBase: Micron Rev. E on Ryzen 3000](https://www.computerbase.de/2020-01/micron-rev.-e-test-crucial-ballistix-tactical-tracer-rgb-ryzen-3000/)
  (the ~300 ns tRFC wall, DDR4-3800 CL16 at 1.41 V on single-rank)
- [HWBot: 8 Gbit Micron Rev. E thread](https://community.hwbot.org/topic/189330-8gbit-micron-reve-e-die-thread/)
  (FBGA codes, temperature sensitivity)
- [Level1Techs: ECC on Zen 2](https://forum.level1techs.com/t/asrock-rack-has-created-the-first-am4-socket-server-boards-x470d4u-x470d4u2-2t/139490/828)
  (ECC masks marginal overclocks; KSM26ED8/16ME at DDR4-3600 on AM4)
- [ASUS ROG Zenith II Extreme specifications](https://rog.asus.com/motherboards/rog-zenith/rog-zenith-ii-extreme-model/spec/)
  (ECC and non-ECC unbuffered, up to DDR4-4733 O.C.)
- [ZenTimings](https://github.com/irusanov/ZenTimings) and its register decoding in
  [ZenStates-Core](https://github.com/irusanov/ZenStates-Core) (ProcODT and drive strength codes)
- [Linux RAS documentation](https://docs.kernel.org/admin-guide/ras.html) (EDAC counters)
- [agx.fi: hardware and BIOS settings of agx-z2e](https://agx.fi/it/hardware.html)
