#!/usr/bin/env python3

import json
import re
import subprocess
import sys

from pathlib import Path
from collections import Counter


sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1])
)

from config import ROOT, load_config, pdk_root, liberty_path


def main():
    config = load_config()

    top = config["design"]["top"]

    rtl = ROOT / config["design"]["rtl"]

    pdk = pdk_root(config)
    liberty = liberty_path(config)

    library = config["pdk"]["library"]

    blackbox = (
        pdk
        / "libs.ref"
        / library
        / "verilog"
        / f"{library}__blackbox.v"
    )

    output = ROOT / "experiments/baseline/synthesis"

    output.mkdir(parents=True, exist_ok=True)

    mapped_verilog = output / f"{top}_mapped.v"
    mapped_json = output / f"{top}_mapped.json"

    yosys_script = output / "synthesis.ys"
    logfile = output / "synthesis.log"

    for path in (rtl, liberty, blackbox):
        if not path.is_file():
            raise FileNotFoundError(path)

    yosys_script.write_text(f"""
read_verilog "{rtl}"

hierarchy -check -top {top}

synth -top {top} -flatten -noabc

dfflibmap -liberty "{liberty}"

abc -liberty "{liberty}"

setundef -zero

hilomap -singleton -hicell TIEHI_X1 Y -locell TIELO_X1 Y

clean

read_verilog -lib "{blackbox}"

hierarchy -check -top {top}

check -assert

stat -liberty "{liberty}"

write_verilog -noattr -noexpr -nodec "{mapped_verilog}"

write_json "{mapped_json}"
""".strip() + "\n")

    print("=== EDU14 BASELINE SYNTHESIS ===", flush=True)

    print("RTL:", rtl, flush=True)
    print("Liberty:", liberty, flush=True)
    print("Output:", output, flush=True)

    with logfile.open("w") as log:
        process = subprocess.Popen(
            ["yosys", "-s", str(yosys_script)],
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

        for line in process.stdout:
            print(line, end="")
            log.write(line)

        if process.wait() != 0:
            raise RuntimeError("Yosys synthesis failed")

    # ----------------------------------------
    # Collect baseline statistics
    # ----------------------------------------

    data = json.loads(mapped_json.read_text())

    module = data["modules"][top]

    counts = Counter(
        cell["type"]
        for cell in module["cells"].values()
    )

    sequential = sum(
        count

        for name, count in counts.items()

        if re.fullmatch(r"DFF_X\d+", name)
    )

    stats = {
        "design": top,
        "experiment": "baseline",
        "total_cells": sum(counts.values()),
        "register_bits": sequential,
        "sequential_cells": sequential,
        "clock_sinks": sequential,
        "cell_distribution": dict(sorted(counts.items())),
    }

    (output / "stats.json").write_text(
        json.dumps(stats, indent=4) + "\n"
    )

    print("\n=== CELL DISTRIBUTION ===")

    for name, count in sorted(counts.items()):
        print(f"{name:20s} {count:8d}")

    print("\n=== SYNTHESIS SUMMARY ===")

    print("Total cells:      ", stats["total_cells"])
    print("Register bits:    ", sequential)
    print("Sequential cells: ", sequential)
    print("Clock sinks:      ", sequential)

    print("\nMapped Verilog:", mapped_verilog)
    print("Mapped JSON:", mapped_json)

    print("\nEDU14 BASELINE SYNTHESIS COMPLETED")


if __name__ == "__main__":
    main()
