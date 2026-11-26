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
| Current settings ([agx.fi](https://agx.fi/it/hardware.html#bios-settings)) | **DDR4-3466**, CAS 20, all other timings Auto, FCLK Auto (1733 MHz, 1:1), DRAM AB/CD 1.25 V, SOC 1.05 V, VDDG CCD/IOD 0.95 V |
| Measured (2026-11-26, [`results/`](results)) | read 78.7 GB/s, triad 59.4 GB/s (`bench.py`, 32 threads); read 84.8 GB/s with 8 threads, 1 per CCX (`membw_8t`, as the CPU expert pool of vllm-rtx3090-flash-next); latency 91.2 ns (1 GiB pointer chase); 0 ECC errors since boot |
| Theoretical bandwidth | 4 channels x 8 bytes x 3466 MT/s = 110.9 GB/s (3600: 115.2, 3733: 119.5) |

The memory is therefore already overclocked by 30 % from 2666, with loose Auto timings. What is left:

- **Frequency: +4 % at most** (3600 / FCLK 1800; 3733 / FCLK 1866 is the 1:1 ceiling of Threadripper 3000 and
  depends on the IO die).
- **Timings: the bigger part.** In 1usmus's tests on this board, tuned timings at the same frequency gave most of the
  memory gains (latency 102 → 71 ns, 3DMark CPU +34 %, Battlefield V 170 → 221 FPS, AIDA64 read 67 → 104 GB/s against
  the failsafe settings; [TechPowerUp](https://www.techpowerup.com/review/amd-ryzen-threadripper-3000-overclocking-deep-dive-asus-rog-zenith-ii-extreme/)).
  Those were single-rank Samsung B-die, which tightens much further than dual-rank Micron E-die, so expect less:
  my estimate is +5-10 % read bandwidth and 80-85 ns latency.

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
   | DRAM AB / CD | 1.25 V | **1.40 V** (water-cooled), stay below 50 °C on the modules | E-die is commonly run at 1.35-1.45 V; ComputerBase used 1.41 V for 3800 on single-rank E-die; agx.fi: 1.4 V with good cooling. The DRAM voltage has 0.01 V steps |
   | VDDCR SOC (CPU SOC Voltage) | 1.05 V | **1.10 V** (absolute 1.15 V) | 1usmus ran 8 DIMMs at 3733 with 1.025 V (1.1 V read back); forums: ≤ 1.15-1.2 V for Zen 2 |
   | VDDG CCD / VDDG IOD | 0.95 V | **1.05 V**, and at least 0.05 V below SOC | 1usmus: 0.95 V is enough for FCLK 1800, safe up to 1.1 V; VDDG is derived from SOC, so SOC must be higher |
   | CLDO VDDP | Auto (~0.9 V) | leave at Auto | 1usmus: 0.9 V trains everything from 2133 to 4333 |


## Step 0: preparations

1. Do the [preparations of README.md](README.md#preparations): BIOS profile of the current state, the BitLocker
   recovery key, `uv sync`, stress tools, `rasdaemon`.
2. **Record the timings that Auto actually uses at 3466.** The BIOS shows only "Auto". On Windows, run
   [ZenTimings](https://github.com/irusanov/ZenTimings) (supports Castle Peak) and save a screenshot into this
   directory (e.g. `zentimings-3466-auto.png`). It shows all timings, ProcODT, RTT_NOM/WR/PARK, the CAD bus drive
   strengths, GDM, Cmd2T, Power Down and the FCLK/UCLK/MCLK. These are the fallbacks for every later step.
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
4. **Test the current state** for 1 hour (`stressapptest`, see [Testing](#testing)). The current 3466 settings have
   never been verified with the ECC counters. If corrected errors appear already now, raise the DRAM voltage
   to 1.30 V or go back to 3200 before going further.

## Step 1: fix the termination and the drive strengths

At 3466, copy from ZenTimings into the BIOS (Ai Tweaker > DRAM Timing Control, near the end of the list):
**ProcODT, RttNom, RttWr, RttPark, MemCadBusClkDrvStren, MemCadBusAddrCmdDrvStren, MemCadBusCsOdtDrvStren,
MemCadBusCkeDrvStren**, and set:

| Setting | Value | Why |
| --- | --- | --- |
| Gear Down Mode | **Enabled** | needed for 1T with 4 ranks per channel; rounds odd CAS latencies up to even |
| Cmd2T | **1T** | with GDM enabled |
| Power Down Enable | **Disabled** | power-down saves a few watts at idle but adds latency |

Run the quick test and `bench.py run --label 3466-fixed`. Nothing should change; this only stops the BIOS from
picking different values at a different frequency. If ZenTimings shows values different from the 1usmus recommendation
for 8 dual-rank modules below, keep the Auto values for now: they are what trains on this board.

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

| Timing | Start | Try | Notes |
| --- | --- | --- | --- |
| DRAM CAS# Latency | 20 | 18 → 16 | even values only (GDM). CL16 at 3600 needs ~1.38-1.40 V on E-die; CL18 is the realistic target for 4 ranks per channel |
| Trcdrd | Auto (~21-22) | 20 → 19 → 18 | the weak timing of E-die; low bins need a high tRCD |
| Trcdwr | Auto | same as Trcdrd, then try 2-4 lower | write tRCD is not critical but is free to lower |
| DRAM RAS# PRE Time (tRP) | Auto | = Trcdrd | |
| DRAM RAS# ACT Time (tRAS) | Auto (~42) | 38 → 36 | lower values gain nothing measurable |
| Trc | Auto (~64) | tRP + tRAS | |

Run the quick test after each change and the 1-hour test at the end. `bench.py run --label 3600-cl18-...`.

## Step 4: tRFC

The refresh cycle time is long on E-die and gives a large part of the latency gain. Auto uses the SPD value
(350 ns), i.e. ~630 clocks at 3600 (tRFC in clocks = ns x memory clock in MHz / 1000, memory clock = 1800 at 3600).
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

| Group | Timings | Value | Notes |
| --- | --- | --- | --- |
| Activate | TrrdS / TrrdL / Tfaw | **4 / 6 / 16** | if unstable: 4 / 8 / 24 |
| Write recovery | Twr / Trtp | **12 / 8** | then try Trtp 6 |
| Write to read | TwtrS / TwtrL | **4 / 12** | |
| Turnarounds | Trdwr / Twrrd | **10 / 4** | 1usmus used 8 / 4 for single-rank; dual-rank 2DPC usually needs Trdwr 9-11 |
| Same/different rank | TrdrdSc / TrdrdScl / TwrwrSc / TwrwrScl | **1 / 4 / 1 / 4** | |
| Different DIMM | TrdrdSd / TrdrdDd / TwrwrSd / TwrwrDd | **Auto** first; then try 5 / 5 / 7 / 7 | these matter with 4 ranks per channel and are a common cause of errors that appear only under mixed load |
| Others | Tcke / Trcpage | 1 / Auto | Zen 2 has no tREFI setting; leave Trcpage at Auto |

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
| 2026-11-26 | DDR4-3466 CL20, others Auto, FCLK Auto, DRAM 1.25 V, SOC 1.05 V, VDDG 0.95/0.95 V | baseline: read 78.7 GB/s, triad 59.4 GB/s, 8 threads 84.8 GB/s, 91.2 ns; 0 CE since boot; not stress tested |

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
- [Linux RAS documentation](https://docs.kernel.org/admin-guide/ras.html) (EDAC counters)
- [agx.fi: hardware and BIOS settings of agx-z2e](https://agx.fi/it/hardware.html)
