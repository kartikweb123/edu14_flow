#!/usr/bin/env python3
"""Validate the counter, CRC-8, and SRAM-bridge LIBRELANE examples."""

import argparse
import json
import shutil
import subprocess
from pathlib import Path

from toml_to_librelane import load_config as load_toml_config


FLOW_ROOT = Path(__file__).resolve().parents[1]
PDK_ROOT = FLOW_ROOT.parent / "edu14"

COUNTER = FLOW_ROOT / "examples/librelane_counter"
CRC8 = FLOW_ROOT / "examples/librelane_crc8"
BRIDGE = FLOW_ROOT / "examples/librelane_sram_bridge"


def resolve_path(value, design_dir):
    if value.startswith("pdk_dir::"):
        return PDK_ROOT / value.removeprefix("pdk_dir::")
    if value.startswith("dir::"):
        return design_dir / value.removeprefix("dir::")
    path = Path(value)
    return path if path.is_absolute() else design_dir / path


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


def validate_configs():
    specs = (
        (COUNTER, "edu14_counter"),
        (CRC8, "edu14_crc8"),
        (BRIDGE, "edu14_sram_bridge"),
    )
    configs = {}

    for design_dir, design_name in specs:
        config = json.loads((design_dir / "config.json").read_text())
        if config != load_toml_config(design_dir / "config.toml"):
            raise RuntimeError(
                f"{design_dir.name}/config.json is stale; regenerate it from TOML"
            )
        if config["meta"]["flow"] != "Edu14":
            raise RuntimeError(f"{design_dir.name} does not select the Edu14 flow")
        if config["DESIGN_NAME"] != design_name:
            raise RuntimeError(
                f"{design_dir.name}: expected design {design_name}, "
                f"got {config['DESIGN_NAME']}"
            )
        configs[design_dir.name] = config

    counter = configs["librelane_counter"]
    if counter.get("EDU14_MBIT_ENABLED", False):
        raise RuntimeError("Counter example should use the default MBIT-off setting")
    if counter.get("FP_SIZING") != "relative":
        raise RuntimeError("Counter example must use relative floorplanning")

    crc8 = configs["librelane_crc8"]
    if not crc8.get("EDU14_MBIT_ENABLED"):
        raise RuntimeError("CRC-8 example must explicitly enable MBIT banking")
    region = crc8.get("EDU14_REGION_CONFIG")
    if not region or not resolve_path(region, CRC8).is_file():
        raise RuntimeError("CRC-8 example lacks its placement-region TOML")
    sdc = crc8.get("PNR_SDC_FILE")
    if not sdc or not resolve_path(sdc, CRC8).is_file():
        raise RuntimeError("CRC-8 example lacks its SDC")

    bridge = configs["librelane_sram_bridge"]
    if bridge.get("CLOCK_PORT") != ["src_clk", "dst_clk"]:
        raise RuntimeError("SRAM bridge must declare src_clk and dst_clk")
    if not bridge.get("EDU14_MBIT_ENABLED"):
        raise RuntimeError("SRAM bridge must explicitly enable MBIT banking")
    if len(bridge.get("PDN_MACRO_CONNECTIONS", [])) != 2:
        raise RuntimeError("SRAM bridge lacks both macro PDN hooks")
    if bridge.get("PDN_HORIZONTAL_HALO") != 0 or bridge.get("PDN_VERTICAL_HALO") != 0:
        raise RuntimeError("SRAM bridge must use zero PDN macro halos")

    expected_instances = {
        "SRAM_256X8": {"u_src"},
        "SRAM_512X8": {"u_dst"},
    }
    for macro, instances in expected_instances.items():
        entry = bridge.get("MACROS", {}).get(macro)
        if not entry or set(entry.get("instances", {})) != instances:
            raise RuntimeError(f"SRAM bridge is missing the {macro} instance")
        for field in ("gds", "lef", "vh"):
            paths = [resolve_path(value, BRIDGE) for value in entry[field]]
            if not paths or any(not path.is_file() for path in paths):
                raise RuntimeError(f"SRAM bridge has invalid {macro}/{field} paths")

    for design_dir, _ in specs:
        print(f"Config       : {design_dir / 'config.json'}")


def validate_simulations(iverilog, output):
    iverilog_path = Path(iverilog).expanduser().resolve()
    if not iverilog_path.is_file():
        raise RuntimeError(f"iverilog executable not found: {iverilog_path}")
    vvp_path = iverilog_path.with_name("vvp")
    if not vvp_path.is_file():
        lookup = shutil.which("vvp")
        if lookup is None:
            raise RuntimeError("Could not find vvp alongside iverilog")
        vvp_path = Path(lookup).resolve()

    output.mkdir(parents=True, exist_ok=True)
    simulations = (
        (
            "counter",
            COUNTER,
            [COUNTER / "rtl/edu14_counter.v", COUNTER / "sim/tb_edu14_counter.v"],
            "PASS: counter load, up/down, wrap, and terminal flag",
        ),
        (
            "crc8",
            CRC8,
            [CRC8 / "rtl/edu14_crc8.v", CRC8 / "sim/tb_edu14_crc8.v"],
            "PASS: CRC-8 result f4 over 9 bytes",
        ),
        (
            "sram_bridge",
            BRIDGE,
            [
                BRIDGE / "rtl/edu14_sram_bridge.v",
                BRIDGE / "sim/tb_edu14_sram_bridge.v",
                PDK_ROOT / "libs.ref/edu14_sram/verilog/edu14_sram.v",
            ],
            "PASS: 256-byte dual-clock SRAM bridge transfer",
        ),
    )

    for name, _, sources, expected in simulations:
        executable = output / f"{name}.vvp"
        run(
            [str(iverilog_path), "-g2012", "-Wall", "-s", f"tb_edu14_{name}", "-o", str(executable)]
            + [str(source) for source in sources],
            output,
            f"Icarus Verilog failed to compile the {name} testbench",
        )
        transcript = run(
            [str(vvp_path), str(executable)],
            output,
            f"Icarus Verilog failed while running the {name} testbench",
        )
        if expected not in transcript:
            print(transcript)
            raise RuntimeError(f"{name} simulation did not report success")
        print(f"Simulation   : PASS ({name})")


def run_metrics(run_dir, design_name):
    metrics_path = run_dir / "final/metrics.json"
    def_path = run_dir / "final/def" / f"{design_name}.def"
    netlist_path = run_dir / "final/nl" / f"{design_name}.nl.v"
    for path in (metrics_path, def_path, netlist_path):
        if not path.is_file():
            raise RuntimeError(f"Completed run artifact missing: {path}")
    return json.loads(metrics_path.read_text()), def_path, netlist_path


def mbit_report(run_dir):
    matches = sorted(run_dir.glob("*-edu14-mbitbanking/mbit_report.json"))
    if len(matches) != 1:
        raise RuntimeError(f"Expected one MBIT report under {run_dir}, got {len(matches)}")
    return json.loads(matches[0].read_text())


def require_zero(metrics, keys, label):
    for key in keys:
        if metrics.get(key) != 0:
            raise RuntimeError(f"{label} has nonzero {key}: {metrics.get(key)}")


def validate_counter_run(run_dir):
    run_dir = run_dir.expanduser().resolve()
    metrics, def_path, netlist_path = run_metrics(run_dir, "edu14_counter")
    require_zero(
        metrics,
        (
            "route__drc_errors",
            "design__disconnected_pin__count",
            "design__power_grid_violation__count",
            "timing__setup_vio__count",
            "timing__hold_vio__count",
            "design__max_slew_violation__count",
        ),
        "Counter",
    )
    if metrics.get("mbit__banked_bits") is not None:
        raise RuntimeError("Counter example should leave default MBIT banking disabled")
    netlist = netlist_path.read_text()
    for bank in ("DFF2_X1", "DFF4_X1", "DFF8_X1", "EDFF2_X1", "EDFF4_X1", "EDFF8_X1"):
        if bank in netlist:
            raise RuntimeError(f"Counter netlist unexpectedly contains {bank}")
    print(f"Counter run  : PASS ({def_path})")


def validate_crc8_run(run_dir):
    run_dir = run_dir.expanduser().resolve()
    metrics, def_path, _ = run_metrics(run_dir, "edu14_crc8")
    require_zero(
        metrics,
        (
            "route__drc_errors",
            "design__disconnected_pin__count",
            "design__power_grid_violation__count",
            "timing__setup_vio__count",
            "timing__hold_vio__count",
            "design__max_slew_violation__count",
            "design__max_cap_violation__count",
        ),
        "CRC-8",
    )
    if metrics.get("edu14__region__count") != 1:
        raise RuntimeError("CRC-8 run did not create the placement region")
    if metrics.get("edu14__region__instance__count") != 5:
        raise RuntimeError("CRC-8 region did not contain all five sequential cells")
    report = mbit_report(run_dir)
    if report.get("banked_bits") != 24 or report.get("banks_created") != 3:
        raise RuntimeError("CRC-8 MBIT banking did not bank 24 bits into 3 cells")
    def_text = def_path.read_text()
    if "REGION crc_sequentials" not in def_text or " DFF8_X1 " not in def_text:
        raise RuntimeError("CRC-8 DEF lacks its region or banked cells")
    print(f"CRC-8 run    : PASS ({def_path})")


def validate_bridge_run(run_dir):
    run_dir = run_dir.expanduser().resolve()
    metrics, def_path, _ = run_metrics(run_dir, "edu14_sram_bridge")
    require_zero(
        metrics,
        (
            "route__drc_errors",
            "design__disconnected_pin__count",
            "design__power_grid_violation__count",
            "timing__setup_vio__count",
            "timing__hold_vio__count",
            "design__max_slew_violation__count",
            "design__max_cap_violation__count",
        ),
        "SRAM bridge",
    )
    if metrics.get("design__instance__count__macros") != 2:
        raise RuntimeError("SRAM bridge did not preserve both macros")
    if metrics.get("edu14__region__count") != 1:
        raise RuntimeError("SRAM bridge run did not create the placement region")
    if metrics.get("edu14__region__instance__count") != 24:
        raise RuntimeError("SRAM bridge region did not contain all sequential cells")
    report = mbit_report(run_dir)
    if report.get("banked_bits") != 68 or report.get("banks_created") != 9:
        raise RuntimeError("SRAM bridge MBIT banking did not bank 68 bits into 9 cells")
    def_text = def_path.read_text()
    for required in (
        "u_src SRAM_256X8",
        "u_dst SRAM_512X8",
        "REGION bridge_control",
        " DFF8_X1 ",
        " DFF4_X1 ",
    ):
        if required not in def_text:
            raise RuntimeError(f"SRAM bridge DEF is missing {required.strip()!r}")
    print(f"Bridge run   : PASS ({def_path})")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iverilog", help="iverilog executable")
    parser.add_argument("--counter-run-dir", type=Path)
    parser.add_argument("--crc8-run-dir", type=Path)
    parser.add_argument("--sram-bridge-run-dir", type=Path)
    parser.add_argument(
        "--output",
        type=Path,
        default=FLOW_ROOT / "build/librelane_examples",
    )
    args = parser.parse_args()

    validate_configs()
    if args.iverilog:
        validate_simulations(args.iverilog, args.output.expanduser().resolve())
    if args.counter_run_dir:
        validate_counter_run(args.counter_run_dir)
    if args.crc8_run_dir:
        validate_crc8_run(args.crc8_run_dir)
    if args.sram_bridge_run_dir:
        validate_bridge_run(args.sram_bridge_run_dir)

    print("EDU14 LIBRELANE EXAMPLE PROGRESSION CHECK PASS")


if __name__ == "__main__":
    main()
