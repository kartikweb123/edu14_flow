#!/usr/bin/env python3
"""Verify full-Liberty synthesis and EDU14 MBIT banking."""

import argparse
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
    print("EDU14 LIBRELANE MBIT CHECK PASS")


if __name__ == "__main__":
    main()
