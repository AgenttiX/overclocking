"""Reads ZenTimings JSON snapshots (`zentimings.snapshot` 1.0) and prints the values that matter for tuning.

ZenTimings writes the reports on Windows with CRLF line ends (and maybe a BOM); Git stores them with LF. Both work.

Usage (from the repository root):
    uv run z2e/zentimings/zentimings.py                       # all reports in z2e/zentimings/, side by side
    uv run z2e/zentimings/zentimings.py REPORT.json           # one report
    uv run z2e/zentimings/zentimings.py A.json B.json --diff  # only the rows that differ
    uv run z2e/zentimings/zentimings.py REPORT.json --json    # the extracted values as JSON

The timings are in memory clock cycles; the "ns" rows are computed from them (1 cycle = 2000 / MT/s ns).
The register codes of the termination and drive strengths are translated to ohms as ZenTimings shows them
(ZenStates-Core; RTT codes as in the JEDEC DDR4 mode registers).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent

# ProcODT register code -> ohms (ZenStates-Core, Utils.GetProcODTString).
PROC_ODT = {1: 480.0, 2: 240.0, 3: 160.0, 8: 120.0, 9: 96.0, 10: 80.0, 11: 68.6, 24: 60.0, 25: 53.3, 26: 48.0,
            27: 43.6, 56: 40.0, 57: 36.9, 58: 34.3, 59: 32.0, 62: 30.0, 63: 28.2}
# RTT_NOM and RTT_PARK (DDR4 MR1 / MR5 encoding) and RTT_WR (MR2), RZQ = 240 ohms.
RTT_NOM_PARK = {0: "Disabled", 1: "RZQ/4 (60 Ω)", 2: "RZQ/2 (120 Ω)", 3: "RZQ/6 (40 Ω)", 4: "RZQ/1 (240 Ω)",
                5: "RZQ/5 (48 Ω)", 6: "RZQ/3 (80 Ω)", 7: "RZQ/7 (34 Ω)"}
RTT_WR = {0: "Off", 1: "RZQ/2 (120 Ω)", 2: "RZQ/1 (240 Ω)", 3: "Hi-Z", 4: "RZQ/3 (80 Ω)"}
# Drive strength register code -> ohms (ZenStates-Core, Utils.GetDrvStrString).
DRIVE = {0: 120.0, 1: 60.0, 3: 40.0, 7: 30.0, 15: 24.0, 31: 20.0}

# The rows, in groups: (label, timing name). Timing names are those of config.timings.per_dct[].timings.
GROUPS: dict[str, list[str]] = {
    "Primary": ["CL", "RCDRD", "RCDWR", "RP", "RAS", "RC", "CWL"],
    "Refresh": ["RFC", "RFC2", "RFC4", "REFI", "RefreshMode"],
    "Secondary": ["RRDS", "RRDL", "FAW", "WTRS", "WTRL", "WR", "RTP", "RDRDSCL", "WRWRSCL", "CKE"],
    "Tertiary": ["RDWR", "WRRD", "RDRDSC", "RDRDSD", "RDRDDD", "WRWRSC", "WRWRSD", "WRWRDD", "TRCPAGE"],
    "Other": ["MOD", "MODPDA", "MRD", "MRDPDA", "STAG", "XP", "XS", "PHYRDL", "PHYWRL", "PHYWRD"],
}


def load(path: Path) -> dict[str, Any]:
    """Reads a report; utf-8-sig drops a BOM, and JSON treats CR and LF alike as whitespace."""
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if data.get("schema") != "zentimings.snapshot":
        sys.exit(f"{path}: not a ZenTimings snapshot (schema {data.get('schema')!r})")
    return data


def ns(cycles: float | None, mts: float) -> float | None:
    return round(cycles * 2000 / mts, 2) if cycles is not None and mts else None


def volt(v: float | None) -> str | None:
    return f"{v:.4f} V" if v else None


def extract(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The values for tuning, grouped; a value that differs between channels is shown as 'a / b / ...'."""
    static, config, readings = data["static"], data["config"], data["readings"]
    system, memory = static["system"], static["memory"]
    per_dct = config["timings"]["per_dct"]
    t0 = per_dct[0]["timings"]
    mts = t0["Frequency"]
    pt = readings.get("power_table") or {}
    bc = config.get("ddr4_bios_controller") or {}
    modules = memory["modules"]

    def timing(name: str) -> Any:
        values = [d["timings"].get(name) for d in per_dct]
        distinct = list(dict.fromkeys(values))
        return distinct[0] if len(distinct) == 1 else " / ".join(str(v) for v in values)

    out: dict[str, dict[str, Any]] = {}
    out["System"] = {
        "Snapshot": data.get("generated_at"),
        "ZenTimings": data.get("app", {}).get("version"),
        "OS": system.get("os", {}).get("name"),
        "CPU": system["cpu"]["name"],
        "Board": f"{system['board']['vendor']} {system['board']['name']}",
        "BIOS": f"{system['bios']['version']} ({system['bios']['date']})",
        "AGESA": system["bios"].get("agesa_version"),
        "SMU": system.get("smu", {}).get("version"),
    }
    parts = sorted({m["part_number"] for m in modules})
    ranks = sorted({m["rank"] for m in modules})
    out["Memory"] = {
        "Modules": f"{len(modules)} x {modules[0]['capacity_bytes'] // 2**30} GiB {', '.join(parts)} "
                   f"({', '.join(ranks)}), {memory['total_capacity_bytes'] // 2**30} GiB",
        "Channels (DCT)": f"{len(per_dct)}: " + ", ".join(
            f"{d['dct']} = " + "+".join(m["slot"] for m in modules if m["dct"] == d["dct"]) for d in per_dct),
        "ECC": memory.get("ecc"),
        "MT/s": mts,
        "Ratio": t0.get("Ratio"),
        "MCLK / UCLK / FCLK MHz": f"{pt.get('mclk_mhz')} / {pt.get('uclk_mhz')} / {pt.get('fclk_mhz')}",
        "1:1": pt.get("mclk_mhz") == pt.get("uclk_mhz") == pt.get("fclk_mhz") if pt else None,
        "GDM": timing("GDM"),
        "Cmd2T": timing("Cmd2T"),
        "PowerDown": timing("PowerDown"),
        "BGS / BGSAlt": f"{timing('BGS')} / {timing('BGSAlt')}",
        "Channels differ in": ", ".join(config["timings"].get("dct_mismatch") or []) or "-",
    }
    out["Voltages (read)"] = {
        "VDDCR_SOC": volt(pt.get("vddcr_soc_v")),
        "CLDO_VDDP": volt(pt.get("cldo_vddp_v")),
        "CLDO_VDDG_IOD": volt(pt.get("cldo_vddg_iod_v")),
        "CLDO_VDDG_CCD": volt(pt.get("cldo_vddg_ccd_v")),
        # 0 = not reported by the BIOS table (the case on this board); the DRAM voltage is only in the BIOS.
        "MemVddio / Vtt / Vpp mV": "/".join(str(bc.get(k)) for k in ("MemVddio", "MemVtt", "MemVpp"))
        if any(bc.get(k) for k in ("MemVddio", "MemVtt", "MemVpp")) else None,
    }
    for group, names in GROUPS.items():
        out[group] = {name: timing(name) for name in names}
    rfc_active = {"NORMAL": "RFC"}.get(str(t0.get("RefreshMode")), f"RFC{t0.get('FgrMultiplier')}")
    out["Nanoseconds"] = {
        "CL": ns(t0["CL"], mts),
        "RCDRD": ns(t0["RCDRD"], mts),
        "RP": ns(t0["RP"], mts),
        "RAS": ns(t0["RAS"], mts),
        "RC": ns(t0["RC"], mts),
        f"{rfc_active} (active)": round(t0["RFCns"], 1) if t0.get("RFCns") else None,
        "REFI": round(t0["REFIns"], 1) if t0.get("REFIns") else None,
    }
    out["Termination and drive (BIOS)"] = {
        "ProcODT": f"{PROC_ODT.get(bc['ProcODT'], '?')} Ω (code {bc['ProcODT']})" if "ProcODT" in bc else None,
        "RttNom": f"{RTT_NOM_PARK.get(bc['RttNom'], '?')} (code {bc['RttNom']})" if "RttNom" in bc else None,
        "RttWr": f"{RTT_WR.get(bc['RttWr'], '?')} (code {bc['RttWr']})" if "RttWr" in bc else None,
        "RttPark": f"{RTT_NOM_PARK.get(bc['RttPark'], '?')} (code {bc['RttPark']})" if "RttPark" in bc else None,
        "ClkDrvStren": drive(bc.get("ClkDrvStren")),
        "AddrCmdDrvStren": drive(bc.get("AddrCmdDrvStren")),
        "CsOdtCmdDrvStren": drive(bc.get("CsOdtCmdDrvStren")),
        "CkeDrvStren": drive(bc.get("CkeDrvStren")),
        "AddrCmdSetup / CsOdtSetup / CkeSetup": "/".join(
            str(bc.get(k)) for k in ("AddrCmdSetup", "CsOdtSetup", "CkeSetup")),
    }
    temps = [d["dimm_temp_c"] for d in readings.get("dimm") or [] if d.get("dimm_temp_c") is not None]
    out["DIMM temperature"] = {
        "min / max °C": f"{min(temps)} / {max(temps)}" if temps else None,
    }
    return out


def drive(code: int | None) -> str | None:
    if code is None:
        return None
    return f"{DRIVE.get(code, '?')} Ω (code {code})"


def show(reports: list[tuple[str, dict[str, dict[str, Any]]]], diff: bool) -> None:
    names = [name for name, _ in reports]
    label_width = 38
    widths = [max([len(n), 12] + [len(str(v)) for group in r.values() for v in group.values()]) for n, r in reports]
    for group in reports[0][1]:
        rows = []
        for key in dict.fromkeys(k for _, r in reports for k in r.get(group, {})):
            values = ["-" if (v := r.get(group, {}).get(key)) is None else str(v) for _, r in reports]
            if diff and len(set(values)) == 1:
                continue
            rows.append((key, values))
        if not rows:
            continue
        print(f"\n{group}")
        if len(reports) > 1:
            print("  " + "".ljust(label_width) + "  ".join(n.ljust(w) for n, w in zip(names, widths)).rstrip())
        for key, values in rows:
            print("  " + key.ljust(label_width) + "  ".join(v.ljust(w) for v, w in zip(values, widths)).rstrip())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("reports", nargs="*", type=Path, help="ZenTimings JSON files (default: all in this directory)")
    parser.add_argument("--diff", action="store_true", help="only the rows that differ between the reports")
    parser.add_argument("--json", action="store_true", help="print the extracted values as JSON")
    args = parser.parse_args()
    paths = args.reports or sorted(HERE.glob("*.json"))
    if not paths:
        sys.exit(f"no reports given or found in {HERE}")
    reports = [(p.stem, extract(load(p))) for p in paths]
    if args.json:
        print(json.dumps(dict(reports), indent=2, ensure_ascii=False))
    else:
        show(reports, args.diff)


if __name__ == "__main__":
    main()
