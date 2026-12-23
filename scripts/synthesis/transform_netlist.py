#!/usr/bin/env python3

import argparse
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

from config import ROOT, load_config, pdk_root


def run_yosys(commands):
    subprocess.run(
        ["yosys", "-Q", "-T", "-p", commands],
        cwd=ROOT,
        check=True,
    )


def discover_pins(ports, prefix, direction, bits):
    # Support vector ports such as D[3:0].
    if prefix in ports:
        port = ports[prefix]

        if (
            port["direction"] == direction
            and len(port["bits"]) == bits
        ):
            return [prefix]

    # Support scalar pins such as D0, D_0, or D[0].
    matched = []

    for name, port in ports.items():
        if port["direction"] != direction:
            continue

        match = re.fullmatch(
            rf"{prefix}(?:_?(\d+)|\[(\d+)\])",
            name,
        )

        if match and len(port["bits"]) == 1:
            index = int(
                match.group(1) or match.group(2)
            )

            matched.append((index, name))

    matched.sort()

    if len(matched) != bits:
        raise RuntimeError(
            f"Cannot discover {prefix} pins: {ports}"
        )

    indices = [index for index, _ in matched]

    if indices != list(
        range(indices[0], indices[0] + bits)
    ):
        raise RuntimeError(
            f"Non-consecutive {prefix} pin indices"
        )

    return [name for _, name in matched]


def discover_interface(modules, bits):
    name = f"DFF{bits}_X1"

    if name not in modules:
        raise RuntimeError(
            f"Missing MBFF library cell: {name}"
        )

    ports = modules[name]["ports"]

    inputs = discover_pins(
        ports, "D", "input", bits
    )

    outputs = discover_pins(
        ports, "Q", "output", bits
    )

    if (
        "CLK" not in ports
        or ports["CLK"]["direction"] != "input"
        or len(ports["CLK"]["bits"]) != 1
    ):
        raise RuntimeError(
            f"Invalid clock interface: {name}"
        )

    extra = set(ports) - set(inputs + outputs + ["CLK"])

    if extra - {"VDD", "VSS"}:
        raise RuntimeError(
            f"Unexpected pins in {name}: {extra}"
        )

    return {
        "name": name,
        "inputs": inputs,
        "outputs": outputs,
    }


def connect_pins(connections, pins, values):
    if len(pins) == 1:
        connections[pins[0]] = list(values)

    else:
        for pin, value in zip(pins, values):
            connections[pin] = [value]


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--mbff",
        type=int,
        choices=[2, 4, 8],
        required=True,
    )

    args = parser.parse_args()

    config = load_config()

    top = config["design"]["top"]

    pdk = pdk_root(config)
    library = config["pdk"]["library"]

    blackbox = (
        pdk / "libs.ref" / library / "verilog"
        / f"{library}__blackbox.v"
    )

    baseline = (
        ROOT / "experiments/baseline/synthesis"
        / f"{top}_mapped.json"
    )

    experiment = f"mbff{args.mbff}"

    output = (
        ROOT / "experiments" / experiment / "synthesis"
    )

    output.mkdir(parents=True, exist_ok=True)

    for path in (baseline, blackbox):
        if not path.is_file():
            raise FileNotFoundError(path)

    # ========================================
    # Discover standard-cell interfaces
    # ========================================

    library_json = output / "library.json"

    run_yosys(
        f'read_verilog -lib "{blackbox}"; '
        f'write_json "{library_json}"'
    )

    modules = json.loads(
        library_json.read_text()
    )["modules"]

    sizes = [
        size for size in (8, 4, 2)
        if size <= args.mbff
    ]

    interfaces = {
        size: discover_interface(modules, size)
        for size in sizes
    }

    print("\n=== MBFF INTERFACES ===")

    for interface in interfaces.values():
        print(interface)

    # ========================================
    # Index the original flip-flops
    # ========================================

    data = json.loads(baseline.read_text())

    module = data["modules"][top]

    cells = module["cells"]

    flops = {}

    for name, cell in cells.items():
        if cell["type"] != "DFF_X1":
            continue

        pins = cell["connections"]

        if any(
            len(pins.get(pin, [])) != 1
            for pin in ("D", "Q", "CLK")
        ):
            raise RuntimeError(
                f"Invalid flop interface: {name}"
            )

        q = pins["Q"][0]

        if not isinstance(q, int):
            raise RuntimeError(
                f"Invalid Q connection: {name}"
            )

        if q in flops:
            raise RuntimeError(
                f"Multiple flop drivers: {q}"
            )

        flops[q] = {
            "name": name,
            "d": pins["D"][0],
            "q": q,
            "clock": pins["CLK"][0],
        }

    original_bits = len(flops)

    # ========================================
    # Find named buses
    # ========================================

    buses = [
        (name, net["bits"])

        for name, net in module["netnames"].items()

        if len(net["bits"]) > 1
        and not net.get("hide_name", 0)
    ]

    buses.sort(
        key=lambda item: (
            not item[0].startswith("cpuregs"),
            -len(item[1]),
            item[0],
        )
    )

    used = set()
    banks = []

    # ========================================
    # Bank consecutive register bits
    # ========================================

    for bus_name, bits in buses:
        position = 0

        while position < len(bits):
            created = False

            for size in sizes:
                chunk = bits[position:position + size]

                if len(chunk) != size:
                    continue

                if len(set(chunk)) != size:
                    continue

                if any(
                    bit not in flops or bit in used
                    for bit in chunk
                ):
                    continue

                members = [
                    flops[bit] for bit in chunk
                ]

                clocks = {
                    member["clock"]
                    for member in members
                }

                if len(clocks) != 1:
                    continue

                interface = interfaces[size]

                connections = {
                    "CLK": [members[0]["clock"]]
                }

                connect_pins(
                    connections,
                    interface["inputs"],
                    [m["d"] for m in members],
                )

                connect_pins(
                    connections,
                    interface["outputs"],
                    [m["q"] for m in members],
                )

                instance = (
                    f"edu14_mbff{size}_{len(banks):06d}"
                )

                if instance in cells:
                    raise RuntimeError(
                        f"Duplicate instance: {instance}"
                    )

                cell_type = interface["name"]

                ports = modules[cell_type]["ports"]

                cells[instance] = {
                    "hide_name": 0,
                    "type": cell_type,
                    "parameters": {},
                    "attributes": {},
                    "port_directions": {
                        pin: ports[pin]["direction"]
                        for pin in connections
                    },
                    "connections": connections,
                }

                for member in members:
                    del cells[member["name"]]

                    used.add(member["q"])

                banks.append({
                    "instance": instance,
                    "type": cell_type,
                    "bus": bus_name,
                    "position": position,
                    "members": [
                        m["name"] for m in members
                    ],
                    "connections": connections,
                })

                position += size
                created = True

                break

            if not created:
                position += 1

    # ========================================
    # Validate sequential inventory
    # ========================================

    counts = Counter(
        cell["type"] for cell in cells.values()
    )

    banked_bits = sum(
        len(bank["members"])
        for bank in banks
    )

    remaining_flops = counts["DFF_X1"]

    register_bits = banked_bits + remaining_flops

    if register_bits != original_bits:
        raise RuntimeError(
            "Register bit count changed during banking"
        )

    sequential_cells = len(banks) + remaining_flops

    stats = {
        "design": top,
        "experiment": experiment,
        "total_cells": sum(counts.values()),
        "register_bits": register_bits,
        "sequential_cells": sequential_cells,
        "clock_sinks": sequential_cells,
        "banked_bits": banked_bits,
        "banks": len(banks),
        "cell_distribution": dict(sorted(counts.items())),
    }

    # Keep the flattened top module.
    # Yosys will reload the blackbox library.
    data["modules"] = {top: module}

    banked_json = output / f"{top}_banked.json"

    banked_json.write_text(
        json.dumps(data, indent=2) + "\n"
    )

    mapped_json = output / f"{top}_mapped.json"
    mapped_verilog = output / f"{top}_mapped.v"

    # ========================================
    # Validate and export the mapped netlist
    # ========================================

    run_yosys(
        f'read_json "{banked_json}"; '
        f'read_verilog -lib "{blackbox}"; '
        f'hierarchy -check -top {top}; '
        'check -assert; '
        'stat; '
        f'write_json "{mapped_json}"; '
        f'write_verilog -noattr -noexpr -nodec '
        f'"{mapped_verilog}"'
    )

    (output / "banking.json").write_text(
        json.dumps(banks, indent=2) + "\n"
    )

    (output / "stats.json").write_text(
        json.dumps(stats, indent=4) + "\n"
    )

    print("\n=== MBFF BANKING SUMMARY ===")

    for key, value in stats.items():
        print(f"{key:20s}: {value}")

    if original_bits:
        reduction = (
            1 - sequential_cells / original_bits
        ) * 100

        print(f"Clock sink reduction: {reduction:.2f}%")

    print("\nEDU14 MBFF BANKING COMPLETED")


if __name__ == "__main__":
    main()
