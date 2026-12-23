#!/usr/bin/env python3

import json
import math
import re
import subprocess
import sys

from pathlib import Path


sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1])
)

from config import ROOT, load_config, pdk_root, liberty_path


def read_macro_areas(lef):
    areas = {}
    macro = None

    for line in lef.read_text().splitlines():
        line = line.strip()

        if line.startswith("MACRO "):
            macro = line.split()[1]

        elif macro and line.startswith("SIZE "):
            fields = line.split()

            width = float(fields[1])
            height = float(fields[3])

            areas[macro] = width * height

        elif macro and line == f"END {macro}":
            macro = None

    return areas


def read_site_size(lef, site):
    match = re.search(
        rf"(?ms)^SITE\s+{re.escape(site)}\s*$"
        rf"(.*?)^END\s+{re.escape(site)}\s*$",
        lef.read_text(),
    )

    if match is None:
        raise RuntimeError(
            f"Missing placement site: {site}"
        )

    size = re.search(
        r"SIZE\s+([\d.]+)\s+BY\s+([\d.]+)",
        match.group(1),
    )

    if size is None:
        raise RuntimeError("Missing site dimensions")

    return float(size[1]), float(size[2])


def snap_up(value, grid):
    return math.ceil(value / grid) * grid


def generate_sdc(config):
    clock = config["clock"]
    timing = config["timing"]

    sdc = (
        ROOT / "constraints"
        / f"{config['design']['top']}.sdc"
    )

    sdc.parent.mkdir(parents=True, exist_ok=True)

    sdc.write_text(f"""
create_clock -name CLK \
-period {clock["period"]} \
[get_ports {clock["port"]}]

set_clock_uncertainty -setup \
{clock["setup_uncertainty"]} [get_clocks CLK]

set_clock_uncertainty -hold \
{clock["hold_uncertainty"]} [get_clocks CLK]

set_clock_transition \
{clock["transition"]} [get_clocks CLK]

set data_inputs [all_inputs -no_clocks]

set_input_delay -clock CLK \
{timing["input_delay"]} $data_inputs

set_input_transition \
{clock["transition"]} $data_inputs

set_output_delay -clock CLK \
{timing["output_delay"]} [all_outputs]

set_load \
{timing["output_load"]} [all_outputs]
""".strip() + "\n")

    return sdc


def main():
    config = load_config()

    top = config["design"]["top"]
    pdk = pdk_root(config)
    library = config["pdk"]["library"]

    floorplan = config["floorplan"]

    tech_lef = (
        pdk / "libs.tech/openroad/edu14_tech.lef"
    )

    cell_lef = (
        pdk / "libs.ref" / library / "lef"
        / f"{library}.lef"
    )

    liberty = liberty_path(config)

    experiment = ROOT / "experiments/baseline"

    synthesis = experiment / "synthesis"

    netlist = synthesis / f"{top}_mapped.v"

    stats_file = synthesis / "stats.json"

    output = experiment / "floorplan"

    output.mkdir(parents=True, exist_ok=True)

    for path in (
        tech_lef,
        cell_lef,
        liberty,
        netlist,
        stats_file,
    ):
        if not path.is_file():
            raise FileNotFoundError(path)

    stats = json.loads(stats_file.read_text())

    macro_areas = read_macro_areas(cell_lef)

    counts = stats["cell_distribution"]

    missing = sorted(
        name for name in counts
        if name not in macro_areas
    )

    if missing:
        raise RuntimeError(
            f"Missing physical cells: {missing}"
        )

    total_area = sum(
        macro_areas[name] * count
        for name, count in counts.items()
    )

    site_width, site_height = read_site_size(
        tech_lef,
        floorplan["site"],
    )

    utilization = floorplan["utilization"] / 100.0
    aspect_ratio = floorplan["aspect_ratio"]
    margin = floorplan["margin"]

    core_area = total_area / utilization

    # Aspect ratio = height / width.
    core_width = snap_up(
        math.sqrt(core_area / aspect_ratio),
        site_width,
    )

    core_height = snap_up(
        math.sqrt(core_area * aspect_ratio),
        site_height,
    )

    core_x = snap_up(margin, site_width)
    core_y = snap_up(margin, site_height)

    core_xmax = core_x + core_width
    core_ymax = core_y + core_height

    die_width = core_xmax + core_x
    die_height = core_ymax + core_y

    core = [
        core_x,
        core_y,
        core_xmax,
        core_ymax,
    ]

    die = [
        0.0,
        0.0,
        die_width,
        die_height,
    ]

    actual_utilization = (
        total_area / (core_width * core_height)
    ) * 100.0

    dimensions = {
        "cell_area_um2": total_area,
        "site_width_um": site_width,
        "site_height_um": site_height,
        "core_width_um": core_width,
        "core_height_um": core_height,
        "die_area": die,
        "core_area": core,
        "utilization_percent": actual_utilization,
    }

    (output / "dimensions.json").write_text(
        json.dumps(dimensions, indent=4) + "\n"
    )

    sdc = generate_sdc(config)

    die_area = " ".join(f"{x:.6f}" for x in die)
    core_area = " ".join(f"{x:.6f}" for x in core)

    script = output / "floorplan.tcl"

    script.write_text(f"""
read_lef {{{tech_lef}}}
read_lef {{{cell_lef}}}

read_liberty {{{liberty}}}

read_verilog {{{netlist}}}

link_design {top}

read_sdc {{{sdc}}}

initialize_floorplan \
-site {floorplan["site"]} \
-die_area {{{die_area}}} \
-core_area {{{core_area}}}

make_tracks

write_db {{{output / f"{top}.odb"}}}

write_def {{{output / f"{top}.def"}}}

report_design_area

puts "EDU14 FLOORPLAN COMPLETED"
""".strip() + "\n")

    print("\n=== FLOORPLAN DIMENSIONS ===", flush=True)

    print(f"Cell area:    {total_area:.4f} um2")
    print(f"Site width:   {site_width:.3f} um")
    print(f"Site height:  {site_height:.3f} um")

    print(f"Core width:   {core_width:.3f} um")
    print(f"Core height:  {core_height:.3f} um")

    print(f"Die width:    {die_width:.3f} um")
    print(f"Die height:   {die_height:.3f} um")

    print(
        f"Utilization:  {actual_utilization:.2f}%",
        flush=True,
    )

    subprocess.run(
        ["openroad", "-exit", str(script)],
        cwd=ROOT,
        check=True,
    )


if __name__ == "__main__":
    main()
