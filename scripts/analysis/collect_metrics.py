#!/usr/bin/env python3

import json
import os
import re
import sys

from pathlib import Path
from collections import Counter

import odb


sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1])
)

from config import ROOT, load_config, pdk_root


EXPERIMENT = os.environ.get(
    "EDU14_EXPERIMENT", "baseline"
)


def parse_float(pattern, text):
    match = re.search(pattern, text, re.MULTILINE)

    return float(match.group(1)) if match else None


def main():
    config = load_config()

    top = config["design"]["top"]
    pdk = pdk_root(config)

    experiment = ROOT / "experiments" / EXPERIMENT

    odb_path = (
        experiment / "detailed_routing" / f"{top}.odb"
    )

    rc_path = (
        pdk / "build"
        / f"{top}_{EXPERIMENT}_rc.json"
    )

    sta_path = experiment / "sta/sta.log"

    for path in (odb_path, rc_path, sta_path):
        if not path.is_file():
            raise FileNotFoundError(path)

    # ========================================
    # Read physical database
    # ========================================

    db = odb.dbDatabase.create()

    odb.read_db(db, str(odb_path))

    block = db.getChip().getBlock()

    dbu = block.getDbUnitsPerMicron()

    clock_nets = {
        net.getName()

        for net in block.getNets()

        if str(net.getSigType()) == "CLOCK"
    }

    distribution = Counter()

    flop_distribution = Counter()
    buffer_distribution = Counter()

    register_bits = 0
    clock_sinks = 0

    cell_area = 0.0
    sequential_area = 0.0
    clock_buffer_area = 0.0

    # ========================================
    # Collect physical cell statistics
    # ========================================

    for inst in block.getInsts():
        master = inst.getMaster()

        name = master.getName()

        distribution[name] += 1

        area = (
            master.getWidth()
            * master.getHeight()
            / (dbu * dbu)
        )

        cell_area += area

        flop = re.fullmatch(
            r"S?DFF(2|4|8)?_X\d+",
            name,
        )

        if flop:
            bits = int(flop.group(1) or 1)

            register_bits += bits
            sequential_area += area

            flop_distribution[name] += 1

            for iterm in inst.getITerms():
                if iterm.getMTerm().getName() != "CLK":
                    continue

                net = iterm.getNet()

                if net is not None:
                    clock_sinks += 1

        if re.fullmatch(r"(BUF|INV)_X\d+", name):
            for iterm in inst.getITerms():
                net = iterm.getNet()

                if net is None:
                    continue

                direction = str(
                    iterm.getMTerm().getIoType()
                )

                if (
                    direction == "OUTPUT"
                    and net.getName() in clock_nets
                ):
                    buffer_distribution[name] += 1
                    clock_buffer_area += area
                    break

    # ========================================
    # Extract clock-network RC metrics
    # ========================================

    rc = json.loads(rc_path.read_text())

    clock_rc = [
        net for net in rc["nets"]
        if net["name"] in clock_nets
    ]

    extracted_clock_names = {
        net["name"] for net in clock_rc
    }

    clock_wire_length = sum(
        net["statistics"]["wire_length_um"]
        for net in clock_rc
    )

    clock_capacitance = sum(
        net["statistics"]["total_capacitance_pf"]
        for net in clock_rc
    )

    clock_resistance = sum(
        net["statistics"]["wire_resistance_sum_ohm"]
        for net in clock_rc
    )

    # ========================================
    # Read timing reports
    # ========================================

    sta = sta_path.read_text()

    slacks = re.findall(
        r"worst slack(?:\s+(?:max|min))?\s+([-+]?\d+(?:\.\d+)?)",
        sta,
    )

    metrics = {
        "experiment": EXPERIMENT,

        "total_cells": sum(distribution.values()),
        "cell_area_um2": cell_area,

        "register_bits": register_bits,
        "sequential_cells": sum(flop_distribution.values()),
        "sequential_area_um2": sequential_area,

        "clock_sinks": clock_sinks,
        "clock_nets": len(clock_nets),

        "clock_buffers": sum(buffer_distribution.values()),
        "clock_buffer_area_um2": clock_buffer_area,

        "clock_wire_length_um": clock_wire_length,
        "clock_capacitance_pf": clock_capacitance,
        "clock_wire_resistance_sum_ohm": clock_resistance,

        "clock_nets_missing_rc": sorted(
            clock_nets - extracted_clock_names
        ),

        "setup_slack_ns": (
            float(slacks[-2])
            if len(slacks) >= 2 else None
        ),

        "hold_slack_ns": (
            float(slacks[-1])
            if len(slacks) >= 2 else None
        ),

        "setup_skew_ns": parse_float(
            r"^\s*([-+]?\d+(?:\.\d+)?)\s+setup skew",
            sta,
        ),

        "hold_skew_ns": parse_float(
            r"^\s*([-+]?\d+(?:\.\d+)?)\s+hold skew",
            sta,
        ),

        "tns_ns": parse_float(
            r"^tns\s+(?:max\s+)?([-+]?\d+(?:\.\d+)?)",
            sta,
        ),

        "unannotated_drivers": parse_float(
            r"Found (\d+) unannotated drivers",
            sta,
        ),

        "partially_unannotated_drivers": parse_float(
            r"Found (\d+) partially unannotated drivers",
            sta,
        ),

        "flop_distribution": dict(
            sorted(flop_distribution.items())
        ),

        "clock_buffer_distribution": dict(
            sorted(buffer_distribution.items())
        ),
    }

    output = experiment / "metrics.json"

    output.write_text(
        json.dumps(metrics, indent=4) + "\n"
    )

    print("\n=== EXPERIMENT METRICS ===")

    for key, value in metrics.items():
        print(f"{key:36s}: {value}")

    if metrics["clock_nets_missing_rc"]:
        print("WARNING: Some clock nets lack extracted RC")

    print("\nOutput:", output)

    print("EDU14 METRICS COLLECTION COMPLETED")


if __name__ == "__main__":
    main()
