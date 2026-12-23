#!/usr/bin/env python3

import subprocess
import sys

from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1])
)

from config import (
    ROOT,
    load_config,
    experiment_dir,
    stage_dir,
    liberty_path,
    pdk_root,
)


def main():
    config = load_config()
    top = config["design"]["top"]

    placed_db = (
        experiment_dir() / "placement" / f"{top}.odb"
    )

    sdc = ROOT / "constraints" / f"{top}.sdc"
    liberty = liberty_path(config)

    rc = pdk_root(config) / "libs.tech/openroad/rc.tcl"

    output = stage_dir("sizing_probe")

    for path in [placed_db, sdc, liberty, rc]:
        if not path.is_file():
            raise FileNotFoundError(path)

    script = output / "sizing.tcl"

    script.write_text(f"""
read_db {{{placed_db}}}
read_liberty {{{liberty}}}
read_sdc {{{sdc}}}
source {{{rc}}}

set out {{{output}}}
""" + r"""
proc report_flop_distribution {label} {

    puts "\n========== $label =========="

    set counts [dict create]

    set block [ord::get_db_block]

    foreach inst [$block getInsts] {
        set master [$inst getMaster]
        set name [$master getName]

        if {[regexp {^DFF(2|4|8)?_X[0-9]+$} $name]} {
            dict incr counts $name
        }
    }

    foreach name [lsort [dict keys $counts]] {
        puts [format "%-20s %8d" \
            $name [dict get $counts $name]]
    }
}

# Before optimization

estimate_parasitics -placement

report_flop_distribution BEFORE_SIZING

puts "\n=== BEFORE: AREA ==="
report_design_area

puts "\n=== BEFORE: TIMING ==="
report_worst_slack -max
report_worst_slack -min
report_tns

# Electrical optimization

puts "\n=== REPAIR DESIGN ==="

repair_design \
    -max_utilization 50 \
    -verbose

# Legalize resized cells and inserted buffers

detailed_placement
improve_placement
optimize_mirroring
check_placement -verbose

estimate_parasitics -placement

# After optimization

report_flop_distribution AFTER_SIZING

puts "\n=== AFTER: AREA ==="
report_design_area

puts "\n=== AFTER: TIMING ==="
report_worst_slack -max
report_worst_slack -min
report_tns

write_db [file join $out sized.odb]
write_def [file join $out sized.def]
write_verilog [file join $out sized.v]

puts "\nEDU14 SIZING PROBE COMPLETED"
""")

    logfile = output / "sizing.log"

    with logfile.open("w") as log:
        process = subprocess.Popen(
            ["openroad", "-exit", str(script)],
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

        for line in process.stdout:
            print(line, end="")
            log.write(line)

        if process.wait() != 0:
            raise RuntimeError("Sizing probe failed")


if __name__ == "__main__":
    main()
