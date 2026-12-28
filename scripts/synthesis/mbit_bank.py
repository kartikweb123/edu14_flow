#!/usr/bin/env python3
"""Bank single-bit flip-flops into available multi-bit Qflow cells."""

import argparse
import copy
import fnmatch
import json
import re
import subprocess
from collections import Counter, defaultdict
from pathlib import Path


def run_yosys(yosys, script, work_dir):
    process = subprocess.run(
        [yosys, "-Q", "-T", "-s", str(script)],
        cwd=work_dir,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )

    if process.returncode:
        print(process.stdout)
        raise RuntimeError(f"Yosys failed while running {script}")

    return process.stdout


def scalar_pins(ports, prefix, direction, bits):
    if prefix in ports:
        port = ports[prefix]
        if port["direction"] == direction and len(port["bits"]) == bits:
            return [prefix]

    matches = []

    for name, port in ports.items():
        if port["direction"] != direction:
            continue

        match = re.fullmatch(
            rf"{prefix}(?:_?(\d+)|\[(\d+)\])",
            name,
        )

        if match and len(port["bits"]) == 1:
            matches.append(
                (int(match.group(1) or match.group(2)), name)
            )

    matches.sort()

    if len(matches) != bits:
        return None

    indices = [index for index, _ in matches]
    if indices != list(range(indices[0], indices[0] + bits)):
        return None

    return [name for _, name in matches]


def discover_interface(modules, cell_type, bits):
    if cell_type not in modules:
        return None

    ports = modules[cell_type]["ports"]
    inputs = scalar_pins(ports, "D", "input", bits)
    outputs = scalar_pins(ports, "Q", "output", bits)

    if inputs is None or outputs is None:
        return None

    clk = ports.get("CLK")
    if (
        clk is None
        or clk["direction"] != "input"
        or len(clk["bits"]) != 1
    ):
        return None

    return {
        "name": cell_type,
        "inputs": inputs,
        "outputs": outputs,
    }


def bank_cell_names(flop_cell, sizes):
    if "_X" not in flop_cell:
        return {}

    base, drive = flop_cell.rsplit("_X", 1)
    return {
        size: f"{base}{size}_X{drive}"
        for size in sizes
    }


def connect_pins(connections, pins, values):
    if len(pins) == 1:
        connections[pins[0]] = list(values)
        return

    for pin, value in zip(pins, values):
        connections[pin] = [value]


def bus_names(module):
    bit_to_bus = defaultdict(list)

    for name, net in module.get("netnames", {}).items():
        bits = net.get("bits", [])
        if len(bits) <= 1 or net.get("hide_name", 0):
            continue

        match = re.match(r"^(.*)\[(\d+)\]$", name)
        base = match.group(1) if match else name

        for position, bit in enumerate(bits):
            if isinstance(bit, int):
                bit_to_bus[bit].append((base, position))

    buses = defaultdict(dict)

    for bit, memberships in bit_to_bus.items():
        for base, position in memberships:
            buses[base][position] = bit

    result = []

    for base, positions in buses.items():
        if len(positions) < 2:
            continue

        bits = [
            positions[index]
            for index in sorted(positions)
        ]
        result.append((base, bits))

    result.sort(key=lambda item: (-len(item[1]), item[0]))
    return result


def make_bank(
    module,
    modules,
    interface,
    members,
    serial,
):
    connections = {
        "CLK": [members[0]["clock"]],
    }

    connect_pins(
        connections,
        interface["inputs"],
        [member["d"] for member in members],
    )
    connect_pins(
        connections,
        interface["outputs"],
        [member["q"] for member in members],
    )

    ports = modules[interface["name"]]["ports"]

    for supply in ("VDD", "VSS"):
        if supply not in ports:
            continue

        values = {
            tuple(member["cell"]["connections"].get(supply, []))
            for member in members
        }

        if len(values) == 1:
            value = next(iter(values))
            if value:
                connections[supply] = list(value)

    for pin, port in ports.items():
        if (
            pin in connections
            or pin in ("D", "Q", "CLK", "VDD", "VSS")
            or port["direction"] != "input"
        ):
            continue

        values = {
            tuple(member["cell"]["connections"].get(pin, []))
            for member in members
        }

        if len(values) == 1:
            value = next(iter(values))
            if value:
                connections[pin] = list(value)

    prefix = interface["name"].split("_", 1)[0]
    instance = f"qflow_mbit_{prefix}_{serial:06d}"

    while instance in module["cells"]:
        serial += 1
        instance = f"qflow_mbit_{prefix}_{serial:06d}"

    module["cells"][instance] = {
        "hide_name": 0,
        "type": interface["name"],
        "parameters": {},
        "attributes": {},
        "port_directions": {
            pin: ports[pin]["direction"]
            for pin in connections
        },
        "connections": connections,
    }

    return serial + 1


def bank_module(module, modules, flop_cell, interfaces):
    sizes = sorted(interfaces, reverse=True)
    if not sizes:
        return [], 0

    cells = module["cells"]
    flops = {}

    for name, cell in cells.items():
        if cell["type"] != flop_cell:
            continue

        connections = cell["connections"]
        if any(
            len(connections.get(pin, [])) != 1
            for pin in ("D", "Q", "CLK")
        ):
            raise RuntimeError(
                f"Unsupported {flop_cell} interface: {name}"
            )

        q = connections["Q"][0]
        if not isinstance(q, int):
            raise RuntimeError(f"Non-signal Q connection: {name}")

        if q in flops:
            raise RuntimeError(f"Multiple flop drivers: {name}")

        flops[q] = {
            "name": name,
            "cell": cell,
            "d": connections["D"][0],
            "q": q,
            "clock": connections["CLK"][0],
        }

    original_bits = len(flops)
    used = set()
    banks = []
    serial = 1

    def add_members(bus, members):
        nonlocal serial

        size = len(members)
        interface = interfaces[size]
        instance_serial = serial
        serial = make_bank(
            module,
            modules,
            interface,
            members,
            serial,
        )

        for member in members:
            del cells[member["name"]]
            used.add(member["q"])

        banks.append({
            "instance": (
                f"qflow_mbit_"
                f"{interface['name'].split('_', 1)[0]}_"
                f"{instance_serial:06d}"
            ),
            "type": interface["name"],
            "bus": bus,
            "members": [member["name"] for member in members],
            "width": size,
        })

    for bus, bits in bus_names(module):
        position = 0

        while position < len(bits):
            created = False

            for size in sizes:
                chunk = bits[position:position + size]

                if len(chunk) != size:
                    continue

                if any(
                    bit not in flops or bit in used
                    for bit in chunk
                ):
                    continue

                members = [flops[bit] for bit in chunk]
                if len({member["clock"] for member in members}) != 1:
                    continue

                add_members(bus, members)
                position += size
                created = True
                break

            if not created:
                position += 1

    remaining = defaultdict(list)

    for bit, member in flops.items():
        if bit not in used:
            remaining[member["clock"]].append(member)

    for clock, members in sorted(
        remaining.items(),
        key=lambda item: str(item[0]),
    ):
        members.sort(key=lambda member: member["name"])
        position = 0

        while position < len(members):
            selected = None

            for size in sizes:
                chunk = members[position:position + size]
                if len(chunk) == size:
                    selected = chunk
                    break

            if selected is None:
                break

            add_members(str(clock), selected)
            position += len(selected)

    return banks, original_bits


def split_patterns(values):
    result = []

    for value in values:
        result.extend(
            part
            for part in re.split(r"[\s,]+", value.strip())
            if part
        )

    return result


def apply_debank(module, banks, original_cells, rules):
    active = []
    removed = []

    for bank in banks:
        matches = (
            any(
                fnmatch.fnmatchcase(bank["type"], pattern)
                for pattern in rules["types"]
            )
            or any(
                fnmatch.fnmatchcase(bank["bus"], pattern)
                for pattern in rules["buses"]
            )
            or any(
                fnmatch.fnmatchcase(bank["instance"], pattern)
                for pattern in rules["instances"]
            )
        )

        if not matches:
            active.append(bank)
            continue

        del module["cells"][bank["instance"]]

        for name in bank["members"]:
            module["cells"][name] = copy.deepcopy(
                original_cells[name]
            )

        removed.append(bank)

    return active, removed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-verilog", type=Path, required=True)
    parser.add_argument("--output-verilog", type=Path, required=True)
    parser.add_argument(
        "--liberty",
        type=Path,
        action="append",
        required=True,
        help="Liberty file; may be repeated for macro libraries",
    )
    parser.add_argument("--top", required=True)
    parser.add_argument(
        "--flop-cell",
        action="append",
        dest="flop_cells",
        help="Single-bit flop type; may be repeated",
    )
    parser.add_argument(
        "--flop-cells",
        dest="flop_cells_csv",
        help="Comma- or space-separated single-bit flop types",
    )
    parser.add_argument(
        "--debank-types",
        action="append",
        default=[],
        help="Bank cell type patterns to expand back to single-bit cells",
    )
    parser.add_argument(
        "--debank-buses",
        action="append",
        default=[],
        help="Source bus patterns to debank",
    )
    parser.add_argument(
        "--debank-instances",
        action="append",
        default=[],
        help="Generated bank instance patterns to debank",
    )
    parser.add_argument("--max-width", type=int, default=4)
    parser.add_argument("--yosys", default="yosys")
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()

    if args.max_width not in (2, 4, 8):
        raise RuntimeError("MBIT width must be 2, 4, or 8")

    work = args.work_dir.expanduser().resolve()
    work.mkdir(parents=True, exist_ok=True)

    raw_json = work / "mbit_raw.json"
    banked_json = work / "mbit_banked.json"
    read_script = work / "mbit_read.ys"
    write_script = work / "mbit_write.ys"

    liberty_reads = "".join(
        f'read_liberty -lib "{liberty}"\n'
        for liberty in args.liberty
    )
    read_script.write_text(
        liberty_reads
        + f'read_verilog "{args.input_verilog}"\n'
        f"hierarchy -check -top {args.top}\n"
        f'write_json "{raw_json}"\n'
    )
    run_yosys(args.yosys, read_script, work)

    data = json.loads(raw_json.read_text())
    modules = data["modules"]

    if args.top not in modules:
        raise RuntimeError(f"Top module not found: {args.top}")

    sizes = [
        size
        for size in (8, 4, 2)
        if size <= args.max_width
    ]
    module = modules[args.top]
    original_cells = {
        name: copy.deepcopy(cell)
        for name, cell in module["cells"].items()
    }
    flop_cells = list(args.flop_cells or [])
    if args.flop_cells_csv:
        flop_cells.extend(
            cell
            for cell in re.split(
                r"[\s,]+",
                args.flop_cells_csv.strip(),
            )
            if cell
        )
    flop_cells = list(dict.fromkeys(
        flop_cells or ["DFF_X1"]
    ))
    banks = []
    original_bits = 0
    available_banks = {}

    for flop_cell in flop_cells:
        candidates = bank_cell_names(flop_cell, sizes)
        interfaces = {}

        for size, cell_type in candidates.items():
            interface = discover_interface(
                modules,
                cell_type,
                size,
            )
            if interface:
                interfaces[size] = interface

        family_banks, family_bits = bank_module(
            module,
            modules,
            flop_cell,
            interfaces,
        )
        banks.extend(family_banks)
        original_bits += family_bits
        available_banks[flop_cell] = {
            str(size): interface["name"]
            for size, interface in sorted(interfaces.items())
        }

    debank_rules = {
        "types": split_patterns(args.debank_types),
        "buses": split_patterns(args.debank_buses),
        "instances": split_patterns(args.debank_instances),
    }
    original_bank_count = len(banks)
    banks, debanked = apply_debank(
        module,
        banks,
        original_cells,
        debank_rules,
    )

    banked_bits = sum(bank["width"] for bank in banks)
    counts = Counter(
        cell["type"] for cell in module["cells"].values()
    )
    sequential_cells = (
        original_bits - banked_bits + len(banks)
    )
    reduction = (
        100.0 * (1.0 - sequential_cells / original_bits)
        if original_bits else 0.0
    )

    report = {
        "top": args.top,
        "flop_cells": flop_cells,
        "available_banks": available_banks,
        "original_single_bit_flops": original_bits,
        "banked_bits": banked_bits,
        "banks_created": original_bank_count,
        "banks": len(banks),
        "banks_detail": banks,
        "banks_debanked": len(debanked),
        "banks_debanked_detail": debanked,
        "debank_rules": debank_rules,
        "clock_sink_reduction_percent": reduction,
        "cell_distribution": dict(sorted(counts.items())),
    }
    args.report.write_text(json.dumps(report, indent=2) + "\n")

    print(f"Top module: {args.top}")
    print(f"Single-bit flops: {original_bits}")
    print(f"Banked bits: {banked_bits}")
    print(f"Banks created: {len(banks)}")
    print(f"Banks debanked: {len(debanked)}")
    print(f"Clock sink reduction: {reduction:.2f}%")

    if not banks:
        print("No eligible flip-flops were banked; netlist unchanged.")
        return

    data["modules"] = {args.top: module}
    banked_json.write_text(json.dumps(data, indent=2) + "\n")

    write_script.write_text(
        f'read_json "{banked_json}"\n'
        f'{liberty_reads}'
        f"hierarchy -check -top {args.top}\n"
        "write_verilog -noattr -noexpr -nodec "
        f'"{args.output_verilog}"\n'
    )
    run_yosys(args.yosys, write_script, work)

    if not args.output_verilog.is_file():
        raise RuntimeError("Yosys did not create the banked netlist")


if __name__ == "__main__":
    main()
