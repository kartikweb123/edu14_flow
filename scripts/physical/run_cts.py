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

    input_db = experiment / "pdn" / f"{top}.odb"

    output = experiment / "cts"

    output.mkdir(parents=True, exist_ok=True)

    sdc = ROOT / "constraints" / f"{top}.sdc"

    rc = pdk / "libs.tech/openroad/rc.tcl"

    cts = config["cts"]
    routing = config["routing"]

    root_buffer = cts["root_buffer"]

    buffers = " ".join(cts["buffers"])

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

    script = output / "cts.tcl"

    script.write_text(f"""
# ========================================
# Load powered design
# ========================================

read_liberty {{{liberty}}}

read_db {{{input_db}}}

read_sdc {{{sdc}}}

source {{{rc}}}

set_routing_layers \
-signal {signal_layers} \
-clock {clock_layers}

# ========================================
# Pre-CTS timing
# ========================================

estimate_parasitics -placement

puts "\\n=== PRE-CTS SETUP ==="

report_worst_slack -max

puts "\\n=== PRE-CTS HOLD ==="

report_worst_slack -min

# ========================================
# Clock tree synthesis
# ========================================

puts "\\n=== CLOCK TREE SYNTHESIS ==="

clock_tree_synthesis \
-root_buf {root_buffer} \
-buf_list {{{buffers}}} \
-sink_clustering_enable

puts "\\n=== CTS STATISTICS ==="

report_cts

# ========================================
# Legalize newly inserted buffers
# ========================================

detailed_placement

check_placement

# Connect newly inserted CTS cells to PDN.

global_connect

# ========================================
# Post-CTS estimated timing
# ========================================

set_propagated_clock [all_clocks]

estimate_parasitics -placement

# ========================================
# Save post-CTS design
# ========================================

write_db {{{output / f"{top}.odb"}}}

write_def {{{output / f"{top}.def"}}}

write_verilog {{{output / f"{top}.v"}}}

# ========================================
# Clock and timing reports
# ========================================

puts "\\n=== SETUP CLOCK SKEW ==="

report_clock_skew -setup

puts "\\n=== HOLD CLOCK SKEW ==="

report_clock_skew -hold

puts "\\n=== POST-CTS SETUP ==="

report_worst_slack -max

puts "\\n=== POST-CTS HOLD ==="

report_worst_slack -min

report_tns

puts "\\n=== POWER CONNECTIVITY ==="

check_power_grid -net VDD

check_power_grid -net VSS

puts "\\nEDU14 CTS COMPLETED"
""".strip() + "\n")

    logfile = output / "cts.log"

    print("=== BASELINE CLOCK TREE SYNTHESIS ===", flush=True)

    print("Root buffer:", root_buffer, flush=True)
    print("Buffers:", buffers, flush=True)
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
            raise RuntimeError("CTS failed")


if __name__ == "__main__":
    main()
