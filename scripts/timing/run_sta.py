#!/usr/bin/env python3

import argparse
import subprocess
import sys

from pathlib import Path


sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1])
)

from config import ROOT, load_config, liberty_path


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--experiment",
        default="baseline",
        choices=["baseline", "mbff2", "mbff4", "mbff8"],
    )

    args = parser.parse_args()

    config = load_config()

    top = config["design"]["top"]

    liberty = liberty_path(config)

    experiment = ROOT / "experiments" / args.experiment

    odb = (
        experiment / "detailed_routing" / f"{top}.odb"
    )

    spef = (
        experiment / "extraction" / f"{top}.spef"
    )

    sdc = ROOT / "constraints" / f"{top}.sdc"

    output = experiment / "sta"

    output.mkdir(parents=True, exist_ok=True)

    for path in (liberty, odb, spef, sdc):
        if not path.is_file():
            raise FileNotFoundError(path)

    script = output / "sta.tcl"

    script.write_text(f"""
# ========================================
# Load physical design and timing models
# ========================================

read_liberty {{{liberty}}}

read_db {{{odb}}}

read_sdc {{{sdc}}}

set_propagated_clock [all_clocks]

# ========================================
# Annotate extracted parasitics
# ========================================

puts "\\n=== SPEF ANNOTATION ==="

read_spef {{{spef}}}

if {{[llength [info commands report_parasitic_annotation]]}} {{
    report_parasitic_annotation -report_unannotated
}} elseif {{[llength [info commands report_parasitics_annotation]]}} {{
    report_parasitics_annotation -report_unannotated
}}

# ========================================
# Design area
# ========================================

puts "\\n=== DESIGN AREA ==="

report_design_area

# ========================================
# Clock properties and latency
# ========================================

puts "\\n=== CLOCK PROPERTIES ==="

report_clock_properties

puts "\\n=== CLOCK LATENCY ==="

report_clock_latency -digits 4

# ========================================
# Setup clock skew
# ========================================

puts "\\n=== SETUP CLOCK SKEW ==="

report_clock_skew -setup -digits 4

# ========================================
# Hold clock skew
# ========================================

puts "\\n=== HOLD CLOCK SKEW ==="

report_clock_skew -hold -digits 4

# ========================================
# Setup timing
# ========================================

puts "\\n=== SETUP TIMING PATH ==="

report_checks \
-path_delay max \
-format full_clock_expanded \
-fields {{capacitance slew input_pin net}} \
-digits 4

# ========================================
# Hold timing
# ========================================

puts "\\n=== HOLD TIMING PATH ==="

report_checks \
-path_delay min \
-format full_clock_expanded \
-fields {{capacitance slew input_pin net}} \
-digits 4

# ========================================
# Overall timing summary
# ========================================

puts "\\n=== TIMING SUMMARY ==="

puts "Setup:"

report_worst_slack -max -digits 4

puts "Hold:"

report_worst_slack -min -digits 4

report_tns -digits 4

puts "\\nEDU14 POST-ROUTE STA COMPLETED"
""".strip() + "\n")

    logfile = output / "sta.log"

    print("=== POST-ROUTE STA ===", flush=True)

    print("Experiment:", args.experiment, flush=True)
    print("Database:", odb, flush=True)
    print("SPEF:", spef, flush=True)
    print("Constraints:", sdc, flush=True)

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
            raise RuntimeError("Post-route STA failed")


if __name__ == "__main__":
    main()
