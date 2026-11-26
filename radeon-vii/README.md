# Radeon VII: GPU and HBM2 overclocking

Overclocking guide for the AMD Radeon VII of agx-z2e on Linux (amdgpu's OverDrive in sysfs). The card is cooled by
the custom water loop of the computer. **Not applied yet**: these are the instructions for the first try. The baseline
was measured on 2026-11-26.

- [`bench/rvii.py`](bench/rvii.py): benchmarks, a stability test, live sensors and the OverDrive state. Run it with
  `uv`. The GPU code ([`bench/rvii_bench.hip`](bench/rvii_bench.hip)) is built and run in a ROCm container, so the
  host needs no ROCm.
- [`results/`](results): the benchmark results as JSON, one file per run, committed

## Why, and what to expect

The Radeon VII has three jobs on this computer:

| Workload | What limits it on the Radeon VII | What helps | Expected gain (my estimate) |
| --- | --- | --- | --- |
| [flash-next](../../agx-ai/vllm-rtx3090-flash-next/README.md) **decode** (the cold experts of the `rvii-experts` worker) | nothing: the worker answers within ~8 µs (median) after the CPU has computed its own experts, so it is not on the critical path ([flash-next README](../../agx-ai/vllm-rtx3090-flash-next/README.md#the-radeon-vii)) | - | **none** |
| flash-next **prefill** (`QWEN38_RVII_PREFILL=112`) | its FP16 expert kernels (gate/up ~13 TFLOPS, down ~9.6 TFLOPS: compute-bound), which are balanced against the RTX 3090's copies | core clock, power limit; then retune `QWEN38_RVII_PREFILL` upwards (135 = all experts was slower at the stock clocks) | +1-3 % prompt processing |
| [llama-cpp-radeon-vii](../../agx-ai/llama-cpp-radeon-vii/README.md) (whole models on the card) | generation: HBM2 bandwidth; prompt processing: compute (and probably the 250 W power limit, as in the FMA tests) | HBM2 1000 → 1100-1200 MHz (+10-20 % bandwidth); core clock and power limit | generation +5-12 %, prompts +5-10 % |
| FP64 simulations | FP64 at 1/4 of the FP32 rate: **3.38 TFLOPS measured**, more than the whole CPU (1.95 TFLOPS with AVX2 FMA, [z2e](../z2e/README.md#what-to-expect)) | core clock | +5-10 % |

The core is limited by its **power limit**, not by temperature: in the FP32 test it ran at 1741 MHz (the maximum is
1801 MHz) at 248 W of 250 W, and in the FP16 test at 1680 MHz at the limit. The power limit therefore comes first.
An undervolt then lets the core reach higher clocks within the same power, and the core overclock comes last.

## Current state (2026-11-26)

| Item | Value |
| --- | --- |
| Card | AMD Radeon VII (Vega 20, gfx906, 60 CUs), reference board, PCI `0000:4f:00.0` (`card1`), PCIe 3.0 x16 |
| VBIOS | 113-D3600200-106 (`Vega20 A1 XT MOONSHOT D36002 16GB 1000m`, 2019-02-11) |
| Memory | 16 GB HBM2 (Samsung), 4096-bit, 1000 MHz = 1024 GB/s theoretical. No ECC (`pp_features`: `ECC N`) |
| Cooling | custom loop (asus-ec-sensors `Water_In`: 37 °C at idle on 2026-11-26). The card's own fan header is unused (`fan1_input` 0) |
| Display | none: `amdgpu.modeset=0`, so the desktop (RTX 3090) does not hang with this card |
| Kernel, driver | 7.0.0-44, the kernel's amdgpu; the containers use ROCm for gfx906 (`mixa3607/rocm-gfx906:10.1-complete` for the benchmark) |
| OverDrive | **off**: `amdgpu.ppfeaturemask=0xfff7bfff` (the default; bit 14, 0x4000, is OverDrive). `pp_od_clk_voltage` does not exist |
| Power limit | 250 W (`power1_cap`; default = maximum without OverDrive) |
| Clocks | core (sclk) levels 700-1801 MHz, HBM2 (mclk) 350 / 800 / 1000 MHz; `power_dpm_force_performance_level` `auto` |
| Limits of the firmware | edge 100 °C, junction (hotspot) 110 °C, HBM2 94 °C (`temp*_crit`) |

Baseline: `uv run radeon-vii/bench/rvii.py run --label stock` (2026-11-26, no Docker containers running,
[results/2026-11-26T045809-stock.json](results/2026-11-26T045809-stock.json)):

| Test | Result | Core clock (mean) | Power (max) | Voltage | Junction / edge / HBM2 (max) |
| --- | --- | --- | --- | --- | --- |
| HBM2 read / copy | 858 / 799 GB/s (84 / 78 % of 1024) | | | | |
| FP32 FMA | 13305 GFLOPS (= 1.73 GHz × 7680 FLOP/cycle) | 1741 MHz | 248 W | 1.057 V | 83 / 48 / 41 °C |
| FP64 FMA | 3380 GFLOPS | 1762 MHz | 199 W | 1.062 V | 71 / 46 / 41 °C |
| FP16 FMA (packed) | 25534 GFLOPS | 1680 MHz | 258 W | 1.007 V | 81 / 49 / 43 °C |
| VRAM pattern, 15.2 GiB × 3 | 0 bit errors | | | | |

The junction runs 30-35 °C above the edge at 250 W. The Radeon VII is known for a large hotspot delta, which depends
on the mount and the paste of the block. Here it does not limit the card yet: the firmware lowers the clocks at
110 °C.

## Rules and limits

- **Change one thing at a time**, and test it before the next change. Record every step in the [log](#log).
- **Stop the containers that use the card** before each test (`rvii-experts`, `llama-cpp-radeon-vii`):
  `docker ps`. `rvii.py` refuses to run while they run.
- **The memory has no ECC.** An HBM2 error is silent: it corrupts a weight or a result and does not crash anything.
  So the HBM2 needs the VRAM test (`stress --what vram`), not only "no crashes".
- **The FMA checksums do not depend on the clock**: the same kernel gives the same bits at any clock. A checksum
  mismatch (in a run, or against the stock run in `compare`) means that the core computed wrongly. A hang
  (`amdgpu: ring gfx timeout` in `journalctl -k`) means the same, only worse.
- The settings in sysfs are lost at a reboot, at a GPU reset and maybe at a suspend. That makes the first tries safe:
  a reboot undoes everything. Make them permanent only at the end ([Step 7](#step-7-make-the-settings-permanent)).

| Limit | Daily value | Why |
| --- | --- | --- |
| Power limit | ≤ 300 W (+20 %, the OverDrive maximum; check `power1_cap_max`) | 2 × 8-pin + slot = 375 W. Gamers Nexus went to ~500 W with a PowerPlay table mod, which is not worth it here |
| Core voltage | ≤ 1.10 V (stock: 1.056-1.075 V under load) | GN reached 1.237 V with mods and saw no scaling towards 1.3 V. The gain per voltage is small, and the risk is the card's life |
| Junction | ≤ 95 °C under a sustained load | the firmware throttles at 110 °C |
| HBM2 | ≤ 1200 MHz (the OverDrive maximum), ≤ 85 °C | owners on water report 1100-1200 MHz. Igor's Lab reached 1250 MHz with a chiller, and 1300 was unstable |

## Step 0: Preparations

1. The baseline above is done. If the water or room temperature is very different on the test day, run it again:
   `uv run radeon-vii/bench/rvii.py run --label stock-2 --note "..."`.
2. Write down the commands you will use; they need root:
   ```bash
   D=/sys/bus/pci/devices/0000:4f:00.0      # the Radeon VII (stable, unlike the card number)
   H=$(echo $D/hwmon/hwmon*)
   ```
3. Keep a second terminal open with `uv run radeon-vii/bench/rvii.py monitor`. It shows the clocks, power, voltage,
   temperatures and the water temperature every 2 s.

## Step 1: Enable OverDrive

OverDrive is bit 14 (0x4000) of `amdgpu.ppfeaturemask`. Set the current default plus that bit, `0xfff7ffff`. The
[amdgpu-clocks README](https://github.com/sibradzic/amdgpu-clocks) uses `0xffffffff`, which also turns on GFXOFF
(0x8000) and other features that are off by default. Leave those alone.

```bash
sudo nano /etc/default/grub
# GRUB_CMDLINE_LINUX_DEFAULT="amdgpu.modeset=0 nvidia-drm.modeset=1 gpu_unlock.targets=all amdgpu.ppfeaturemask=0xfff7ffff"
sudo update-grub
```

Reboot, then check:

```bash
uv run radeon-vii/bench/rvii.py state      # overdrive_enabled: True, and the OD table
cat $D/pp_od_clk_voltage
cat $H/power1_cap_max                      # expected 300000000 (300 W)
journalctl -k -b | grep -iE "overdrive|taint"
```

`pp_od_clk_voltage` shows the editable values (Vega 20 format,
[kernel documentation](https://docs.kernel.org/gpu/amdgpu/thermal.html#pp-od-clk-voltage)):

- `OD_SCLK`: `0` = the minimum and `1` = the maximum core clock
- `OD_MCLK`: `1` = the maximum HBM2 clock
- `OD_VDDC_CURVE`: three points `0`, `1`, `2` of (clock, voltage). Point 2 is the top of the curve
- `OD_RANGE`: the allowed ranges of all of them

**Copy the whole output into the [log](#log)**: those are the stock values to return to. Newer kernels may log a
warning about OverDrive or mark the kernel as tainted; that matters only for bug reports. Run the baseline again with
OverDrive on but nothing changed (`--label od-on`); it should equal the stock run.

## Step 2: Power limit

```bash
echo 300000000 | sudo tee $H/power1_cap    # in µW; back: echo 250000000 | sudo tee $H/power1_cap
uv run radeon-vii/bench/rvii.py run --label pl300 --note "power limit 300 W"
uv run radeon-vii/bench/rvii.py compare --relative
```

What to look at: the FP32 and FP16 results and their mean core clocks. Without other changes, the core should now
reach ~1780-1800 MHz in FP32, i.e. about +2-3 %. The junction rises with the power: it should stay ≤ 95 °C. If the
power limit hardly changes anything, the voltage curve is the limit, and Step 3 helps more.

## Step 3: Undervolt at the stock clock

The stock curve gives ~1.06-1.075 V at the top. Most Radeon VIIs run their stock clock at less, and every
millivolt less is power that the power limit gives back as clock. The commands (Vega 20 syntax):

```bash
echo manual | sudo tee $D/power_dpm_force_performance_level   # required for writing the OD table
echo "vc 2 1801 1050" | sudo tee $D/pp_od_clk_voltage          # point 2: 1801 MHz at 1050 mV
echo c | sudo tee $D/pp_od_clk_voltage                         # commit
cat $D/pp_od_clk_voltage                                       # check
```

`echo r | sudo tee $D/pp_od_clk_voltage` and then `c` returns to the defaults. A forum report says that `r` did not
always restore everything on Vega, so a reboot is the safe way back.

Procedure:

1. Start from the stock voltage of point 2 (from Step 1) **minus 25 mV**.
2. Test: `uv run radeon-vii/bench/rvii.py stress --what core --minutes 10`. It passes with 0 checksum mismatches and
   no `amdgpu` errors in `journalctl -k -b`.
3. Repeat in steps of −25 mV until the test fails (a mismatch, a hang or a GPU reset). If the card hangs, reboot:
   the setting is gone then.
4. Take the last passing voltage **+25 mV** as the result. Run `stress --minutes 30` (core and VRAM), then
   `run --label uv-<mV>`.
5. Check that `manual` still lets the clocks drop at idle (`monitor`: ~700-800 MHz and ~20 W). If they stay high,
   write `auto` to `power_dpm_force_performance_level` after the commit, and check that the OD values stay.

Owners report 1800-1900 MHz at ~0.98-1.0 V on water (Overclockers UK owners' thread). GN's undervolt stopped at
~0.94 V. Each card differs.

## Step 4: Core clock

Raise the top of the curve and the maximum core clock together, in steps of +25 MHz, at the voltage of Step 3:

```bash
echo "s 1 1850" | sudo tee $D/pp_od_clk_voltage
echo "vc 2 1850 1050" | sudo tee $D/pp_od_clk_voltage
echo c | sudo tee $D/pp_od_clk_voltage
uv run radeon-vii/bench/rvii.py stress --what core --minutes 10
```

- When a step fails, either go back 25 MHz or add +12-25 mV, up to the daily maximum of 1.10 V.
- **The clock that you set is not the clock that the card runs.** The firmware lowers it with the power limit and
  the temperature. GN set "2030 MHz" and got 1950-2000. What counts is the GFLOPS of `run` (FP32, FP16) and the
  mean clock under a load, not the setting.
- Stop when the GFLOPS no longer rise. At that point the card is power-limited, and a higher clock only costs
  stability.
- Reference points (Windows, 2019): GN reached +15 % in 3DMark with a PowerPlay mod, 1.237 V and HBM2 at 1200 MHz.
  Igor's Lab reached 2050-2064 MHz stable on a chiller. Expect less on this loop and within these limits:
  **~1900-2000 MHz set, ~+5-10 % FP32**.

## Step 5: HBM2 clock

The HBM2 has no voltage setting here. The clock is the only knob. Test each step with the VRAM-only stress test,
because in the full test the HBM2 runs at full clock only ~10 % of the time:

```bash
echo "m 1 1100" | sudo tee $D/pp_od_clk_voltage
echo c | sudo tee $D/pp_od_clk_voltage
uv run radeon-vii/bench/rvii.py stress --what vram --minutes 20
uv run radeon-vii/bench/rvii.py run --label mclk1100 --tests read copy vram
```

- Steps: 1050 → 1100 → 1150 → 1200 MHz.
- Any bit error fails the step: go back one step. If a step gives errors only after a long run, go back two.
- **Check that the bandwidth rises.** `read` should rise roughly with the clock, from 858 GB/s towards ~1030 GB/s at
  1200 MHz. A step that does not raise it brings nothing.
- Keep the HBM2 below ~85 °C (`monitor`). On this loop it will likely stay at 40-50 °C.

## Step 6: The combination and the real workloads

1. All settings together: `stress --minutes 60` (core and VRAM), with 0 errors.
2. `run --label final --note "..."` and `compare --relative`.
3. The workloads, before and after. Use the same tests as their own READMEs:
   - llama.cpp: `llama-bench` in the `llama-cpp-radeon-vii` image (pp2048 / tg128), and the server's chat and depth
     tests ([its README](../../agx-ai/llama-cpp-radeon-vii/README.md)).
   - flash-next: `rvii_experts/bench_prefill.py` (the worker's prefill time per layer), then the server's prompt test
     at 32k tokens. Then retune `QWEN38_RVII_PREFILL` (112 now; try 120 and 135), because a faster Radeon VII moves
     the balance with the RTX 3090's copies
     ([flash-next README](../../agx-ai/vllm-rtx3090-flash-next/README.md#the-radeon-vii-in-prefill)).
4. A few days of normal use: `journalctl -k | grep -iE "amdgpu.*(timeout|reset|fault)"` should stay empty.

## Step 7: Make the settings permanent

A oneshot service that writes the settings at boot. It uses the PCI path, because the card number can change.

`/usr/local/sbin/radeon-vii-oc` (`chmod 755`), with the values found in Steps 2-5:

```bash
#!/bin/sh
# Radeon VII overclock (radeon-vii/README.md of the overclocking repository).
set -e
D=/sys/bus/pci/devices/0000:4f:00.0
H=$(echo $D/hwmon/hwmon*)
echo manual > $D/power_dpm_force_performance_level
echo "s 1 1900" > $D/pp_od_clk_voltage
echo "vc 2 1900 1050" > $D/pp_od_clk_voltage
echo "m 1 1150" > $D/pp_od_clk_voltage
echo c > $D/pp_od_clk_voltage
echo 300000000 > $H/power1_cap
```

`/etc/systemd/system/radeon-vii-oc.service`:

```ini
[Unit]
Description=Radeon VII overclock
After=systemd-modules-load.service

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/radeon-vii-oc

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now radeon-vii-oc
uv run radeon-vii/bench/rvii.py state
```

- **After a suspend**, check `state`. If the values are gone, add a hook in `/usr/lib/systemd/system-sleep/` that
  runs the script on `post`, as [amdgpu-clocks](https://github.com/sibradzic/amdgpu-clocks) does.
- **After a GPU reset** (a hang), the values are gone too. Restart the service.
- **If the settings make the boot hang**, add `systemd.mask=radeon-vii-oc.service` to the kernel command line in GRUB
  (press `e` at the menu).
- [amdgpu-clocks](https://github.com/sibradzic/amdgpu-clocks) does the same from a config file
  (`/etc/default/amdgpu-custom-state.pci:0000:4f:00.0`) and comes with the service and the resume hook. Its README
  does not list Vega 20 explicitly but says that Vega cards work.

## Beyond OverDrive (not recommended)

The OverDrive limits (300 W, 1200 MHz HBM2, the voltage range) come from the PowerPlay table. On Linux, a modified
table can be written to `$D/pp_table`. [UPP](https://github.com/sibradzic/upp) (`uvx upp`) reads and edits it and
supports the Radeon VII. For example, `cp $D/pp_table /tmp/pp_table && uvx upp -p /tmp/pp_table dump` lists the
table of a copy, including the OverDrive limits, without changing anything. GN's +15 % needed such a mod, ~500 W and 1.237 V. For compute, the gain over Step 6 is small,
and the risk to the card is not. Not part of this guide.

## Troubleshooting

| Symptom | Likely cause | What to do |
| --- | --- | --- |
| FMA checksum mismatch, or `amdgpu: ring gfx timeout` / a GPU reset in `journalctl -k` | the core: too little voltage for the clock | +12-25 mV, or −25 MHz |
| VRAM bit errors, or `read` bandwidth falls | the HBM2 clock | one step lower |
| The clock is far below the setting under a load | power limit (power at the cap) or temperature | `monitor`: power and junction. Lower the voltage rather than raising the clock |
| Junction > 95 °C, or > 40 °C above the edge | the block's contact with the die | the mount and the paste of the block (the HBM2 stacks and the die are at slightly different heights) |
| `pp_od_clk_voltage` missing after a reboot | the kernel parameter is not set | `cat /proc/cmdline`, `update-grub` |
| `echo` to `pp_od_clk_voltage` gives "Invalid argument" | a value outside `OD_RANGE`, or the level is not `manual` | check `OD_RANGE` |

## Log

| Date | Setting | Result | Notes |
| --- | --- | --- | --- |
| 2026-11-26 | stock (OverDrive off, 250 W) | FP32 13305 GFLOPS at 1741 MHz, read 858 GB/s, 0 errors | [results/2026-11-26T045809-stock.json](results/2026-11-26T045809-stock.json) |
| | OverDrive on: `pp_od_clk_voltage` defaults (copy here) | | |

## Sources

- Linux kernel documentation, [amdgpu: GPU Power/Thermal Controls and Monitoring](https://docs.kernel.org/gpu/amdgpu/thermal.html):
  `pp_od_clk_voltage` (Vega 20 format), `power1_cap`, `pp_table`, `gpu_metrics`
- [sibradzic/amdgpu-clocks](https://github.com/sibradzic/amdgpu-clocks): the OverDrive bit of `ppfeaturemask`, and a
  service that applies the settings at boot and after a resume
- [sibradzic/upp](https://github.com/sibradzic/upp): Uplift Power Play, the PowerPlay table editor
- Gamers Nexus, [AMD Radeon VII PowerPlay overclocking results, liquid cooling mod](https://www.gamersnexus.net/guides/3450-amd-radeon-vii-powerplay-overclocking-results-liquid-cooling-mod)
  (2019-03-03, Windows): +8 % within the stock limits, +15 % with a PowerPlay mod. Set vs. actual clocks, junction
  temperatures
- Igor's Lab, [The Wall: stable overclocking of the Radeon VII with a water block and a chiller](https://www.igorslab.de/en/the-wall-stable-overclocking-of-amd-radeon-vii-with-waterblock-and-chiller-igorslab/)
  (2019-03-17, Windows): 2050-2064 MHz, HBM2 1250 MHz
- Overclockers UK, [the Radeon VII owners' thread](https://forums.overclockers.co.uk/threads/the-radeon-vii-owners-thread.18845346/):
  owners' results on water (e.g. 1900 MHz at 1.0 V with HBM2 1140 MHz)
- [TechPowerUp's Radeon VII review](https://techpowerup.com/review/amd-radeon-vii/33.html): the stock clocks and
  voltages
- The workloads: [flash-next](../../agx-ai/vllm-rtx3090-flash-next/README.md) and its
  [`rvii_experts`](../../agx-ai/vllm-rtx3090-flash-next/rvii_experts/README.md), and
  [llama-cpp-radeon-vii](../../agx-ai/llama-cpp-radeon-vii/README.md)
