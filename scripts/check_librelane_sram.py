#!/usr/bin/env python3
"""Validate the LibreLane SRAM example and macro integration."""

import argparse
import json
import subprocess
import tomllib
from pathlib import Path

from toml_to_librelane import load_config as load_toml_config


FLOW_ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = FLOW_ROOT / "examples/librelane_sram"


def resolve_path(value, pdk_root):
    if value.startswith("pdk_dir::"):
        return pdk_root / value.removeprefix("pdk_dir::")
    if value.startswith("dir::"):
        return EXAMPLE / value.removeprefix("dir::")
    path = Path(value)
    return path if path.is_absolute() else EXAMPLE / path


def run(command, work_dir, error_message):
    process = subprocess.run(
        command,
        cwd=work_dir,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    if process.returncode:
        print(process.stdout)
        raise RuntimeError(error_message)
    return process.stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--yosys", help="Yosys executable")
    parser.add_argument("--opensta", help="OpenSTA executable")
    parser.add_argument(
        "--pdk-root",
        type=Path,
        default=FLOW_ROOT.parent / "edu14",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=FLOW_ROOT / "build/librelane_sram",
    )
    args = parser.parse_args()

    pdk_root = args.pdk_root.expanduser().resolve()
    output = args.output.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)

    config_path = EXAMPLE / "config.json"
    config = json.loads(config_path.read_text())
    if config != load_toml_config(EXAMPLE / "config.toml"):
        raise RuntimeError(
            "SRAM config.json is stale; regenerate it from config.toml"
        )
    if config["meta"]["flow"] != "Edu14":
        raise RuntimeError("SRAM example does not select the Edu14 flow")
    if config["DESIGN_NAME"] != "edu14_sram_demo":
        raise RuntimeError("Unexpected SRAM example top module")
    if config["MACROS"]["SRAM_256X8"]["instances"].get("u_sram") is None:
        raise RuntimeError("SRAM example does not place u_sram")
    hooks = config.get("PDN_MACRO_CONNECTIONS") or []
    if "u_sram VDD VSS VDD VSS" not in hooks:
        raise RuntimeError("SRAM example lacks the macro PDN connection hook")
    if config.get("PDN_HORIZONTAL_HALO") != 0 or config.get("PDN_VERTICAL_HALO") != 0:
        raise RuntimeError("SRAM example must use zero PDN macro halos")
    if (
        config.get("FP_MACRO_HORIZONTAL_HALO") != 1.0
        or config.get("FP_MACRO_VERTICAL_HALO") != 1.0
    ):
        raise RuntimeError("SRAM example must use 1 um placement/tap macro halos")

    region_ref = config.get("EDU14_REGION_CONFIG")
    if not region_ref:
        raise RuntimeError("SRAM example does not configure placement regions")
    region_path = resolve_path(region_ref, pdk_root)
    if not region_path.is_file():
        raise RuntimeError(f"SRAM region config missing: {region_path}")
    with region_path.open("rb") as region_file:
        region_data = tomllib.load(region_file)
    regions = region_data.get("regions")
    if regions is None:
        placement = region_data.get("placement")
        regions = (
            placement.get("regions")
            if isinstance(placement, dict)
            else None
        )
    if not isinstance(regions, list) or not regions:
        raise RuntimeError("SRAM region config has no [[regions]] entries")
    for region in regions:
        if not region.get("bounds") or not (
            region.get("cell_patterns") or region.get("instance_patterns")
        ):
            raise RuntimeError("SRAM region entry lacks bounds or selectors")
        if region.get("type", "FENCE") not in {"FENCE", "GUIDE"}:
            raise RuntimeError("SRAM region entry has an invalid type")

    for macro_name, macro in config["MACROS"].items():
        for field in ("gds", "lef", "vh"):
            paths = [resolve_path(value, pdk_root) for value in macro[field]]
            if not paths or any(not path.is_file() for path in paths):
                raise RuntimeError(f"{macro_name}: invalid {field} paths")
        for corner, values in macro["lib"].items():
            paths = [resolve_path(value, pdk_root) for value in values]
            if not paths or any(not path.is_file() for path in paths):
                raise RuntimeError(f"{macro_name}/{corner}: invalid Liberty paths")

    rtl = resolve_path(config["VERILOG_FILES"], pdk_root)
    if not rtl.is_file():
        raise RuntimeError(f"SRAM example RTL missing: {rtl}")

    if args.yosys:
        std_lib = (
            pdk_root
            / "libs.ref/edu14_sc/lib/edu14_sc__tt_025C_0v80.lib"
        )
        sram_lib = resolve_path(
            config["MACROS"]["SRAM_256X8"]["lib"]["tt_025C_0v80"][0],
            pdk_root,
        )
        mapped = output / "edu14_sram_demo.mapped.v"
        mapped_json = output / "edu14_sram_demo.mapped.json"
        script = output / "synthesize.ys"
        script.write_text(
            f'''read_liberty -lib -ignore_miss_dir -setattr blackbox "{std_lib}"
read_liberty -lib -ignore_miss_dir -setattr blackbox "{sram_lib}"
read_verilog -sv "{rtl}"
hierarchy -check -top edu14_sram_demo
synth -top edu14_sram_demo -flatten -noabc
dfflibmap -liberty "{std_lib}"
abc -liberty "{std_lib}"
read_liberty -lib "{std_lib}"
hierarchy -check -top edu14_sram_demo
write_verilog -noattr -noexpr -nodec "{mapped}"
write_json "{mapped_json}"
'''
        )
        run(
            [args.yosys, "-Q", "-s", str(script)],
            output,
            "Yosys failed to synthesize the SRAM macro example",
        )
        modules = json.loads(mapped_json.read_text())["modules"]
        cells = modules["edu14_sram_demo"]["cells"]
        sram_cells = {
            name: cell
            for name, cell in cells.items()
            if cell["type"] == "SRAM_256X8"
        }
        if set(sram_cells) != {"u_sram"}:
            raise RuntimeError("Synthesized netlist lost the SRAM instance")
        ports = sram_cells["u_sram"]["connections"]
        expected_bits = {"CLK": 1, "CE": 1, "WE": 1, "A": 8, "D": 8, "Q": 8}
        for port, width in expected_bits.items():
            if len(ports.get(port, [])) != width:
                raise RuntimeError(
                    f"u_sram/{port}: expected {width} connection bits"
                )

        banked = output / "edu14_sram_demo.mbit.v"
        mbit_report = output / "edu14_sram_demo.mbit.json"
        mbit_script = FLOW_ROOT / "scripts/synthesis/mbit_bank.py"
        run(
            [
                "python3",
                str(mbit_script),
                "--input-verilog",
                str(mapped),
                "--output-verilog",
                str(banked),
                "--liberty",
                str(std_lib),
                "--liberty",
                str(sram_lib),
                "--top",
                "edu14_sram_demo",
                "--flop-cells",
                "DFF_X1,EDFF_X1",
                "--max-width",
                "8",
                "--yosys",
                args.yosys,
                "--work-dir",
                str(output / "mbit_work"),
                "--report",
                str(mbit_report),
            ],
            output,
            "MBIT banking failed on the SRAM macro netlist",
        )
        report_data = json.loads(mbit_report.read_text())
        if report_data["cell_distribution"].get("DFF8_X1") != 1:
            raise RuntimeError("SRAM example register was not banked to DFF8_X1")
        banked_text = banked.read_text()
        if "SRAM_256X8 u_sram" not in banked_text:
            raise RuntimeError("MBIT banking dropped the SRAM instance")

    if args.opensta:
        if not args.yosys:
            raise RuntimeError("--opensta validation requires --yosys")
        std_lib = (
            pdk_root
            / "libs.ref/edu14_sc/lib/edu14_sc__tt_025C_0v80.lib"
        )
        sram_lib = resolve_path(
            config["MACROS"]["SRAM_256X8"]["lib"]["tt_025C_0v80"][0],
            pdk_root,
        )
        banked = output / "edu14_sram_demo.mbit.v"
        sta_script = (
            f"read_liberty {std_lib}\n"
            f"read_liberty {sram_lib}\n"
            f"read_verilog {banked}\n"
            "link_design edu14_sram_demo\n"
        )
        process = subprocess.run(
            [args.opensta, "-no_splash", "-exit"],
            cwd=output,
            input=sta_script,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
        )
        if process.returncode:
            print(process.stdout)
            raise RuntimeError("OpenSTA failed to link the SRAM macro netlist")

    print("SRAM example   : edu14_sram_demo")
    print("Macro          : SRAM_256X8 (placed as u_sram)")
    print(f"Region config  : {region_path}")
    print(f"Yosys check    : {'passed' if args.yosys else 'skipped'}")
    print(f"OpenSTA check  : {'passed' if args.opensta else 'skipped'}")
    print("EDU14 LIBRELANE SRAM CHECK PASS")


if __name__ == "__main__":
    main()
