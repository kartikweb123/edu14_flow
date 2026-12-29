#!/usr/bin/env python3
"""Verify full-Liberty synthesis and EDU14 MBIT banking."""

import argparse
import importlib.util
import json
import subprocess
from collections import Counter
from pathlib import Path


FLOW_ROOT = Path(__file__).resolve().parents[1]
MbitBanking = FLOW_ROOT / "scripts/synthesis/mbit_bank.py"
SmokeRTL = FLOW_ROOT / "examples/librelane_smoke/src/edu14_smoke.v"


def run(command, work_dir):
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
        raise RuntimeError(
            f"Command failed ({process.returncode}): {' '.join(map(str, command))}"
        )
    return process.stdout


def check_bus_detection():
    spec = importlib.util.spec_from_file_location(
        "edu14_mbit_bank", MbitBanking
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("Could not load the MBIT banking engine")

    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    synthetic = {
        "netnames": {
            "lane[1]": {"bits": [12], "hide_name": 0},
            "lane[0]": {"bits": [11], "hide_name": 0},
            "packed": {
                "bits": [31, 32, 33],
                "hide_name": 0,
                "offset": 4,
            },
            "scalar_a": {"bits": [21], "hide_name": 0},
            "scalar_b": {"bits": [22], "hide_name": 0},
            "hidden[0]": {"bits": [40], "hide_name": 1},
        }
    }
    detected = module.bus_names(synthetic)
    expected = [
        ("packed", [31, 32, 33]),
        ("lane", [11, 12]),
    ]
    if detected != expected:
        raise RuntimeError(
            f"Unexpected named-bus detection: {detected!r}"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--yosys", default="yosys")
    parser.add_argument(
        "--pdk-root",
        type=Path,
        default=FLOW_ROOT.parent / "edu14",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=FLOW_ROOT / "build/librelane_mbit",
    )
    args = parser.parse_args()

    pdk_root = args.pdk_root.expanduser().resolve()
    output = args.output.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)

    liberty = (
        pdk_root
        / "libs.ref/edu14_sc/lib/edu14_sc__tt_025C_0v80.lib"
    )
    mapped = output / "mapped.v"
    synth_script = output / "synthesize.ys"
    synth_script.write_text(
        f'''read_verilog "{SmokeRTL}"
hierarchy -check -top edu14_smoke
synth -top edu14_smoke -flatten -noabc
dfflibmap -liberty "{liberty}"
abc -liberty "{liberty}"
read_liberty -lib "{liberty}"
hierarchy -check -top edu14_smoke
write_verilog -noattr -noexpr -nodec "{mapped}"
write_json "{output / 'mapped.json'}"
'''
    )
    run([args.yosys, "-Q", "-s", str(synth_script)], output)

    widths = {}
    for width in (2, 4, 8):
        banked = output / f"mapped.mbit{width}.v"
        report = output / f"mbit_report{width}.json"
        run(
            [
                "python3",
                str(MbitBanking),
                "--input-verilog",
                str(mapped),
                "--output-verilog",
                str(banked),
                "--liberty",
                str(liberty),
                "--top",
                "edu14_smoke",
                "--flop-cells",
                "DFF_X1,EDFF_X1",
                "--max-width",
                str(width),
                "--yosys",
                args.yosys,
                "--work-dir",
                str(output / f"mbit_work{width}"),
                "--report",
                str(report),
            ],
            output,
        )

        report_data = json.loads(report.read_text())
        distribution = Counter(report_data["cell_distribution"])
        expected_banks = 16 // width
        assert report_data["original_single_bit_flops"] == 16
        assert report_data["banked_bits"] == 16
        assert report_data["banks"] == expected_banks
        assert distribution[f"DFF{width}_X1"] == 8 // width
        assert distribution[f"EDFF{width}_X1"] == 8 // width
        widths[width] = report_data

    banked = output / "mapped.mbit8.v"

    check_script = output / "check_banked.ys"
    check_script.write_text(
        f'''read_liberty -lib "{liberty}"
read_verilog "{banked}"
hierarchy -check -top edu14_smoke
proc
opt
check -assert
'''
    )
    run([args.yosys, "-Q", "-s", str(check_script)], output)

    for width in (2, 4, 8):
        data = widths[width]
        print(
            f"Width {width}: {data['banks']} banks "
            f"({data['banked_bits']} bits)"
        )

    mixed_rtl = output / "mixed_bus_scalar.v"
    mixed_mapped = output / "mixed_bus_scalar.mapped.v"
    mixed_json = output / "mixed_bus_scalar.mapped.json"
    mixed_script = output / "mixed_bus_scalar.ys"
    mixed_rtl.write_text(
        '''module mixed_bus_scalar (
    input  wire       clk,
    input  wire [7:0] data_in,
    output reg  [7:0] bus_q,
    output reg        scalar_a,
    output reg        scalar_b,
    output reg        scalar_c
);
    always @(posedge clk) begin
        bus_q    <= data_in;
        scalar_a <= ~data_in[0];
        scalar_b <= data_in[0] ^ data_in[1];
        scalar_c <= data_in[1] & data_in[2];
    end
endmodule
'''
    )
    mixed_script.write_text(
        f'''read_verilog "{mixed_rtl}"
hierarchy -check -top mixed_bus_scalar
synth -top mixed_bus_scalar -flatten -noabc
dfflibmap -liberty "{liberty}"
abc -liberty "{liberty}"
read_liberty -lib "{liberty}"
hierarchy -check -top mixed_bus_scalar
write_verilog -noattr -noexpr -nodec "{mixed_mapped}"
write_json "{mixed_json}"
'''
    )
    run([args.yosys, "-Q", "-s", str(mixed_script)], output)

    mixed_banked = output / "mixed_bus_scalar.mbit.v"
    mixed_report = output / "mixed_bus_scalar.mbit.json"
    run(
        [
            "python3",
            str(MbitBanking),
            "--input-verilog",
            str(mixed_mapped),
            "--output-verilog",
            str(mixed_banked),
            "--liberty",
            str(liberty),
            "--top",
            "mixed_bus_scalar",
            "--flop-cells",
            "DFF_X1,EDFF_X1",
            "--max-width",
            "8",
            "--yosys",
            args.yosys,
            "--work-dir",
            str(output / "mixed_bus_scalar_work"),
            "--report",
            str(mixed_report),
        ],
        output,
    )
    mixed_data = json.loads(mixed_report.read_text())
    mixed_distribution = Counter(mixed_data["cell_distribution"])
    if (
        mixed_data["original_single_bit_flops"] != 11
        or mixed_data["banked_bits"] != 8
        or mixed_data["banks"] != 1
        or mixed_distribution["DFF8_X1"] != 1
        or mixed_distribution["DFF_X1"] != 3
    ):
        raise RuntimeError(
            f"Scalar flops were incorrectly banked: {mixed_data}"
        )

    check_bus_detection()
    print("Bus grouping: only named bus flops banked; scalar flops retained")
    print("EDU14 LIBRELANE MBIT CHECK PASS")


if __name__ == "__main__":
    main()
