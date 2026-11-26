# Agent instructions

## Repository

Overclocking instructions, scripts and measurements for the computers of the owner, mainly agx-z2e
(ASUS ROG Zenith II Extreme, Threadripper 3970X, 8 x 16 GB DDR4 ECC UDIMM, RTX 3090, Radeon VII; custom water loop;
Kubuntu, Windows occasionally).
The BIOS settings of agx-z2e are documented at https://agx.fi/it/hardware.html#bios-settings.

- `nvidia/`: GPU and VRAM overclocking, GPU unlock
- `radeon-vii/`: Radeon VII core and HBM2 overclocking (amdgpu OverDrive), scripts in `radeon-vii/bench/`, results in
  `radeon-vii/results/`
- `z2e/`: CPU and RAM overclocking guides (`README.md`, `CPU.md`, `RAM.md`), scripts in `z2e/bench/`,
  benchmark results as JSON in `z2e/results/` (committed: they are the history of the settings). ZenTimings reports
  (JSON exports from Windows, CRLF or LF) of each memory setting are in `z2e/zentimings/`; read them with
  `uv run z2e/zentimings/zentimings.py [--diff]` rather than the raw JSON

## Conventions

- Guides are Markdown: short sentences, tables for settings and measurements, a date on every measurement, links to
  the sources. Say clearly what was measured on this computer, what comes from a source, and what is an estimate.
  A guide that has not been tried yet says so at the top ("Not applied yet").
- BIOS setting names are written as the BIOS of the board shows them (e.g. Ai Tweaker > Precision Boost Overdrive).
- Scripts live in the repository and run with `uv` (`pyproject.toml` at the root, Python 3.14 per `.python-version`).
  C benchmarks are built by the Python scripts into `z2e/bench/build/` (ignored by git). The Radeon VII's HIP benchmark
  is built and run in a ROCm container for gfx906 (`radeon-vii/bench/build/`, ignored); the host has no hipcc.
- `.editorconfig`: LF, final newline, 4 spaces for C and Python.
- Benchmarks: stop the vLLM containers (the LLM workload is `../agx-ai/vllm-rtx3090-flash-next`, which computes MoE
  experts on the CPU) and other heavy work first, and record the conditions in `--note`
  (`docker ps` shows whether the vLLM container is running; do not assume). The Radeon VII is used by the
  `rvii-experts` (flash-next) and `llama-cpp-radeon-vii` containers; `radeon-vii/bench/rvii.py` refuses to run while
  GPU containers run.

## Safety

- Never change BIOS settings, voltages or power limits on behalf of the user; the guides tell the user what to do.
  This includes the GPUs' sysfs and driver settings (`pp_od_clk_voltage`, `power1_cap`, `nvidia-smi -pl`, ...) and
  the PowerPlay table (`pp_table`); the scripts only read them.
- The memory has ECC: a stability test passes only with zero new corrected errors (EDAC `ce_count`), not just a
  test without errors. The Radeon VII's HBM2 has no ECC: its test passes only with zero bit errors in the VRAM test
  and identical FMA checksums.
