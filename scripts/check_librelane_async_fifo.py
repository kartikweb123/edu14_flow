#!/usr/bin/env python3
"""Validate the two-clock EDU14 asynchronous FIFO example."""

import argparse
import json
import shutil
import subprocess
from pathlib import Path

from toml_to_librelane import load_config as load_toml_config


FLOW_ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = FLOW_ROOT / "examples/librelane_async_fifo"


def resolve_path(value, design_dir):
    if value.startswith("pdk_dir::"):
        return FLOW_ROOT.parent / "edu14" / value.removeprefix("pdk_dir::")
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


def validate_config():
    config = json.loads((EXAMPLE / "config.json").read_text())
    if config != load_toml_config(EXAMPLE / "config.toml"):
        raise RuntimeError(
            "Async FIFO config.json is stale; regenerate it from config.toml"
        )
    if config["meta"]["flow"] != "Edu14":
        raise RuntimeError("Async FIFO does not select the Edu14 flow")
    if config["DESIGN_NAME"] != "async_fifo":
        raise RuntimeError("Unexpected async FIFO top module")
    if config.get("CLOCK_PORT") != ["wclk", "rclk"]:
        raise RuntimeError("Async FIFO must declare both wclk and rclk")

    macro_instances = config.get("MACROS", {}).get("SRAM_256X8", {}).get(
        "instances", {}
    )
    if set(macro_instances) != {"u_wmem", "u_rmem"}:
        raise RuntimeError("Async FIFO must instantiate u_wmem and u_rmem")
    if config.get("PDN_HORIZONTAL_HALO") != 0 or config.get("PDN_VERTICAL_HALO") != 0:
        raise RuntimeError("Async FIFO must use zero PDN macro halos")
    if (
        config.get("FP_MACRO_HORIZONTAL_HALO") != 1.0
        or config.get("FP_MACRO_VERTICAL_HALO") != 1.0
    ):
        raise RuntimeError("Async FIFO must use 1 um placement/tap macro halos")
    if len(config.get("PDN_MACRO_CONNECTIONS", [])) != 2:
        raise RuntimeError("Async FIFO lacks both macro PDN connections")

    sdc_path = resolve_path(config["PNR_SDC_FILE"], EXAMPLE)
    sdc = sdc_path.read_text()
    for required in (
        "create_clock -name wclk",
        "create_clock -name rclk",
        "set_clock_groups -asynchronous",
        "set_max_delay",
        "set_max_transition",
        "set_max_capacitance",
        "set_max_fanout",
    ):
        if required not in sdc:
            raise RuntimeError(f"Async FIFO SDC is missing {required!r}")

    corner_path = resolve_path(config["STA_EXTRA_CORNER_TCL_FILE"], EXAMPLE)
    corner_bounds = corner_path.read_text()
    for corner in (
        "tt_025C_0v80",
        "ss_125C_0v72",
        "ff_m40C_0v88",
    ):
        if corner not in corner_bounds:
            raise RuntimeError(f"Per-corner bounds omit {corner}")

    print(f"Config       : {EXAMPLE / 'config.json'}")
    print(f"SDC          : {sdc_path}")
    print(f"Corner bounds: {corner_path}")


def validate_simulation(iverilog, output):
    iverilog_path = Path(iverilog).expanduser().resolve()
    if not iverilog_path.is_file():
        raise RuntimeError(f"iverilog executable not found: {iverilog_path}")
    vvp_path = iverilog_path.with_name("vvp")
    if not vvp_path.is_file():
        vvp_lookup = shutil.which("vvp")
        if vvp_lookup is None:
            raise RuntimeError("Could not find vvp alongside iverilog")
        vvp_path = Path(vvp_lookup).resolve()

    output.mkdir(parents=True, exist_ok=True)
    simulation = output / "async_fifo_tb"
    run(
        [
            str(iverilog_path),
            "-g2012",
            "-Wall",
            "-o",
            str(simulation),
            str(EXAMPLE / "rtl/async_fifo.v"),
            str(EXAMPLE / "sim/tb_async_fifo.v"),
            str(
                FLOW_ROOT.parent
                / "edu14/libs.ref/edu14_sram/verilog/edu14_sram.v"
            ),
        ],
        output,
        "Icarus Verilog failed to compile the asynchronous FIFO testbench",
    )
    transcript = run(
        [str(vvp_path), str(simulation)],
        output,
        "Icarus Verilog simulation failed",
    )
    if "PASS: 320 asynchronous FIFO words transferred" not in transcript:
        print(transcript)
        raise RuntimeError("Asynchronous FIFO simulation did not pass")
    print("Simulation   : PASS (320 words)")


def validate_run(run_dir):
    run_dir = run_dir.expanduser().resolve()
    metrics_path = run_dir / "final/metrics.json"
    def_path = run_dir / "final/def/async_fifo.def"
    mbit_path = run_dir / "06-edu14-mbitbanking/mbit_report.json"
    for path in (metrics_path, def_path, mbit_path):
        if not path.is_file():
            raise RuntimeError(f"Completed run artifact missing: {path}")

    metrics = json.loads(metrics_path.read_text())
    expected_zero = (
        "route__drc_errors",
        "design__disconnected_pin__count",
        "design__power_grid_violation__count",
        "timing__setup_vio__count",
        "timing__hold_vio__count",
        "design__max_slew_violation__count",
        "design__max_cap_violation__count",
    )
    for metric in expected_zero:
        if metrics.get(metric) != 0:
            raise RuntimeError(f"Run has nonzero {metric}: {metrics.get(metric)}")
    if metrics.get("design__instance__count__macros") != 2:
        raise RuntimeError("Completed run did not preserve both SRAM macros")

    for corner in ("tt_025C_0v80", "ss_125C_0v72", "ff_m40C_0v88"):
        setup = metrics.get(f"timing__setup__ws__corner:{corner}")
        hold = metrics.get(f"timing__hold__ws__corner:{corner}")
        if setup is not None and setup < 0:
            raise RuntimeError(f"Negative setup slack at {corner}: {setup}")
        if hold is not None and hold < 0:
            raise RuntimeError(f"Negative hold slack at {corner}: {hold}")

    mbit = json.loads(mbit_path.read_text())
    if mbit.get("banked_bits") != 64 or mbit.get("banks_created") != 10:
        raise RuntimeError(
            "Expected 64 named-bus bits banked into 10 banks, got "
            f"{mbit.get('banked_bits')} bits in {mbit.get('banks_created')} banks"
        )

    def_text = def_path.read_text()
    for required in (
        "- u_wmem SRAM_256X8",
        "- u_rmem SRAM_256X8",
        " DFF8_X1 ",
        " DFF4_X1 ",
        " DFF2_X1 ",
    ):
        if required not in def_text:
            raise RuntimeError(f"Final DEF is missing {required.strip()!r}")

    print("LibreLane    : PASS (2 SRAMs, MBIT banks, 0 DRC/timing/power errors)")
    print(f"Final DEF    : {def_path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iverilog", help="iverilog executable")
    parser.add_argument(
        "--run-dir",
        type=Path,
        help="Completed LibreLane run directory to validate",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=FLOW_ROOT / "build/librelane_async_fifo",
    )
    args = parser.parse_args()

    output = args.output.expanduser().resolve()
    validate_config()
    if args.iverilog:
        validate_simulation(args.iverilog, output)
    if args.run_dir:
        validate_run(args.run_dir)

    print("EDU14 LIBRELANE ASYNC FIFO CHECK PASS")


if __name__ == "__main__":
    main()
