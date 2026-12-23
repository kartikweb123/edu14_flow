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

    profile = config["pdn"]["profile"]

    experiment = experiment_dir()

    input_db = (
        experiment / "placement" / f"{top}.odb"
    )

    output = experiment / "pdn"

    output.mkdir(parents=True, exist_ok=True)

    pdn_script = (
        pdk / "libs.tech/openroad"
        / f"pdn_{profile}.tcl"
    )

    sdc = ROOT / "constraints" / f"{top}.sdc"

    for path in (
        input_db,
        liberty,
        pdn_script,
        sdc,
    ):
        if not path.is_file():
            raise FileNotFoundError(path)

    script = output / "pdn.tcl"

    script.write_text(f"""
# ========================================
# Load placed design
# ========================================

read_liberty {{{liberty}}}

read_db {{{input_db}}}

read_sdc {{{sdc}}}

# ========================================
# Generate power distribution network
# ========================================

puts "\\n=== PDN GENERATION ==="

source {{{pdn_script}}}

# ========================================
# Save powered design
# ========================================

write_db {{{output / f"{top}.odb"}}}

write_def {{{output / f"{top}.def"}}}

puts "\\nEDU14 PDN GENERATION COMPLETED"
""".strip() + "\n")

    logfile = output / "pdn.log"

    print("=== BASELINE POWER GRID ===", flush=True)

    print("Profile:", profile, flush=True)
    print("Input DB:", input_db, flush=True)
    print("PDN script:", pdn_script, flush=True)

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
            raise RuntimeError("PDN generation failed")


if __name__ == "__main__":
    main()
