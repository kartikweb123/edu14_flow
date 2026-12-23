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

    input_db = experiment / "cts" / f"{top}.odb"

    output = experiment / "global_routing"

    output.mkdir(parents=True, exist_ok=True)

    sdc = ROOT / "constraints" / f"{top}.sdc"

    rc = pdk / "libs.tech/openroad/rc.tcl"

    routing = config["routing"]

    signal_layers = (
        f"{routing['signal_min_layer']}-"
        f"{routing['signal_max_layer']}"
    )

    clock_layers = (
        f"{routing['clock_min_layer']}-"
        f"{routing['clock_max_layer']}"
    )

    for path in (input_db, liberty, sdc, rc):
        if not path.is_file():
            raise FileNotFoundError(path)

    script = output / "global_routing.tcl"

    script.write_text(f"""
# ========================================
# Load post-CTS design
# ========================================

read_liberty {{{liberty}}}

read_db {{{input_db}}}

read_sdc {{{sdc}}}

source {{{rc}}}

set_propagated_clock [all_clocks]

# ========================================
# Routing layer configuration
# ========================================

set_routing_layers \
-signal {signal_layers} \
-clock {clock_layers}

# Reserve some lower-layer routing resources.

set_global_routing_layer_adjustment met3 0.25

set_global_routing_layer_adjustment met4 0.15

set_global_routing_layer_adjustment met5 0.10

# ========================================
# Generate global routing guides
# ========================================

puts "\\n=== GLOBAL ROUTING ==="

global_route \
-guide_file {{{output / f"{top}.guide"}}} \
-congestion_iterations 50 \
-congestion_report_file {{{output / "congestion.rpt"}}} \
-verbose

# ========================================
# Save routed guides and database
# ========================================

write_db {{{output / f"{top}.odb"}}}

write_def {{{output / f"{top}.def"}}}

# ========================================
# Global-route parasitic estimation
# ========================================

estimate_parasitics -global_routing

puts "\\n=== SETUP TIMING ==="

report_worst_slack -max

puts "\\n=== HOLD TIMING ==="

report_worst_slack -min

report_tns

puts "\\n=== SETUP CLOCK SKEW ==="

report_clock_skew -setup

puts "\\n=== HOLD CLOCK SKEW ==="

report_clock_skew -hold

puts "\\nEDU14 GLOBAL ROUTING COMPLETED"
""".strip() + "\n")

    logfile = output / "global_routing.log"

    print("=== BASELINE GLOBAL ROUTING ===", flush=True)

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
            raise RuntimeError("Global routing failed")


if __name__ == "__main__":
    main()
