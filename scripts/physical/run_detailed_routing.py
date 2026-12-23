#!/usr/bin/env python3

import subprocess
import sys

from pathlib import Path


sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1])
)

from config import ROOT, load_config, liberty_path, experiment_dir


def main():
    config = load_config()

    top = config["design"]["top"]

    liberty = liberty_path(config)

    experiment = experiment_dir()

    input_db = (
        experiment / "global_routing" / f"{top}.odb"
    )

    output = experiment / "detailed_routing"

    output.mkdir(parents=True, exist_ok=True)

    routing = config["routing"]

    iterations = routing["detailed_route_iterations"]

    signal_layers = (
        f"{routing['signal_min_layer']}-"
        f"{routing['signal_max_layer']}"
    )

    clock_layers = (
        f"{routing['clock_min_layer']}-"
        f"{routing['clock_max_layer']}"
    )

    for path in (input_db, liberty):
        if not path.is_file():
            raise FileNotFoundError(path)

    if not 1 <= iterations <= 64:
        raise RuntimeError(
            "Detailed route iterations must be 1–64"
        )

    script = output / "detailed_routing.tcl"

    script.write_text(f"""
# ========================================
# Load globally routed design
# ========================================

read_liberty {{{liberty}}}

read_db {{{input_db}}}

# Routing guides are stored in the database.

set_routing_layers \
-signal {signal_layers} \
-clock {clock_layers}

# ========================================
# Detailed routing
# ========================================

puts "\\n=== DETAILED ROUTING ==="

detailed_route \
-droute_end_iter {iterations} \
-output_drc {{{output / "drc.rpt"}}} \
-output_guide_coverage {{{output / "guide_coverage.csv"}}}

# ========================================
# Save final routed design
# ========================================

write_db {{{output / f"{top}.odb"}}}

write_def {{{output / f"{top}.def"}}}

write_verilog {{{output / f"{top}.v"}}}

# ========================================
# Validate power connectivity
# ========================================

puts "\\n=== POWER CONNECTIVITY ==="

check_power_grid -net VDD

check_power_grid -net VSS

# ========================================
# Final routing validation
# ========================================

if {{[llength [info commands detailed_route_num_drvs]]}} {{
    set violations [detailed_route_num_drvs]

    puts "Final routing violations: $violations"

    if {{$violations != 0}} {{
        error "Detailed routing has remaining violations"
    }}
}}

if {{[llength [info commands design_is_routed]]}} {{
    if {{![design_is_routed]}} {{
        error "Design contains unrouted nets"
    }}
}}

puts "\\nEDU14 DETAILED ROUTING COMPLETED"
""".strip() + "\n")

    logfile = output / "detailed_routing.log"

    print("=== BASELINE DETAILED ROUTING ===", flush=True)

    print("Input database:", input_db, flush=True)
    print("Maximum iterations:", iterations, flush=True)

    print("Signal layers:", signal_layers, flush=True)
    print("Clock layers:", clock_layers, flush=True)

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
            raise RuntimeError("Detailed routing failed")


if __name__ == "__main__":
    main()
