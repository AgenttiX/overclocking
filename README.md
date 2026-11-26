# overclocking
Overclocking scripts, configs & instructions

- [`nvidia/`](nvidia): the RTX 3090 and its GDDR6X memory (Linux), and the GPU unlock
- [`radeon-vii/`](radeon-vii): the Radeon VII and its HBM2 (Linux, amdgpu OverDrive)
- [`z2e/`](z2e): the CPU (Threadripper 3970X) and the RAM (8 x 16 GB DDR4 ECC) of agx-z2e (ROG Zenith II Extreme)

The scripts use [uv](https://docs.astral.sh/uv/): `uv sync`, then e.g. `uv run z2e/bench/bench.py --help`.
