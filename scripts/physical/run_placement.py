#!/usr/bin/env python3

import subprocess
import sys

from pathlib import Path


sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1])
)

from config import ROOT, load_config, pdk_root, liberty_path, experiment_dir


def main():
    config = load_config()

    top = config["design"]["top"]

    pdk = pdk_root(config)
    liberty = liberty_path(config)

    experiment = experiment_dir()

    input_db = (
        experiment / "floorplan" / f"{top}.odb"
    )

    output = experiment / "placement"

    output.mkdir(parents=True, exist_ok=True)

    sdc = ROOT / "constraints" / f"{top}.sdc"

    rc = pdk / "libs.tech/openroad/rc.tcl"

    density = config["placement"]["target_density"]
    placement = config["placement"]

    refinement_commands = []

    if placement.get("refine", False):
        seed = int(placement.get("refine_seed", 42))

        refinement_commands.append(
            f"improve_placement -random_seed {seed}"
        )

    if placement.get("optimize_mirroring", False):
        refinement_commands.append("optimize_mirroring")

    refinement_tcl = "\n".join(refinement_commands)

    sizing_tcl = ""

    if placement.get("repair_design", False):
        max_util = float(
            placement.get("max_utilization", 50.0)
        )

        if not 0 < max_util <= 100:
            raise ValueError("Invalid maximum utilization")

        sizing_tcl = f"""
puts "\\n=== ELECTRICAL OPTIMIZATION ==="

estimate_parasitics -placement

repair_design -max_utilization {max_util} -verbose
"""


    for path in (input_db, liberty, sdc, rc):
        if not path.is_file():
            raise FileNotFoundError(path)

    script = output / "placement.tcl"

    script.write_text(f"""
# ========================================
# Load design
# ========================================

read_liberty {{{liberty}}}

read_db {{{input_db}}}

read_sdc {{{sdc}}}

source {{{rc}}}

# ========================================
# Preliminary global placement
# ========================================

puts "\\n=== PRELIMINARY GLOBAL PLACEMENT ==="

global_placement -skip_io -density {density}

write_db {{{output / "preliminary.odb"}}}

# ========================================
# I/O pin placement
# ========================================

puts "\\n=== I/O PIN PLACEMENT ==="

place_pins -hor_layers met3 -ver_layers met4

write_db {{{output / "io_placed.odb"}}}

# ========================================
# Global placement
# ========================================

puts "\\n=== GLOBAL PLACEMENT ==="

global_placement -density {density}

write_db {{{output / "global_placement.odb"}}}

# ========================================
# Detailed placement
# ========================================

puts "\\n=== DETAILED PLACEMENT ==="

{sizing_tcl}

detailed_placement

{refinement_tcl}

check_placement -verbose

write_db {{{output / f"{top}.odb"}}}

write_def {{{output / f"{top}.def"}}}

write_verilog {{{output / f"{top}.v"}}}

# ========================================
# Placement-based timing
# ========================================

estimate_parasitics -placement

puts "\\n=== DESIGN AREA ==="

report_design_area

puts "\\n=== PRE-CTS SETUP ==="

report_worst_slack -max

puts "\\n=== PRE-CTS HOLD ==="

report_worst_slack -min

report_tns

puts "\\nEDU14 PLACEMENT COMPLETED"
""".strip() + "\n")

    logfile = output / "placement.log"

    print("=== BASELINE PLACEMENT ===", flush=True)

    print("Input DB:", input_db, flush=True)
    print("Target density:", density, flush=True)
    print("Output:", output, flush=True)

    with logfile.open("w") as log:
        process = subprocess.Popen(
            [
                "openroad",
                "-threads", "4",
                "-exit",
                str(script),
            ],
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

        for line in process.stdout:
            print(line, end="")
            log.write(line)

        if process.wait() != 0:
            raise RuntimeError("Placement failed")


if __name__ == "__main__":
    main()
