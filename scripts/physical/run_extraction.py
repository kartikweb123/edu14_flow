#!/usr/bin/env python3

import argparse
import subprocess
import sys

from pathlib import Path


sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1])
)

from config import ROOT, load_config, pdk_root


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--experiment",
        default="baseline",
        choices=[
            "baseline",
            "mbff2",
            "mbff4",
            "mbff8",
        ],
    )

    args = parser.parse_args()

    config = load_config()

    top = config["design"]["top"]

    pdk = pdk_root(config)

    experiment = ROOT / "experiments" / args.experiment

    input_db = (
        experiment / "detailed_routing" / f"{top}.odb"
    )

    output = experiment / "extraction"

    output.mkdir(parents=True, exist_ok=True)

    spef = output / f"{top}.spef"

    extractor = pdk / "scripts/run_extraction.py"

    design = f"{top}_{args.experiment}"

    for path in (input_db, extractor):
        if not path.is_file():
            raise FileNotFoundError(path)

    command = [
        sys.executable,
        "-u",
        str(extractor),
        "--design", design,
        "--odb", str(input_db),
        "--output", str(spef),
    ]

    logfile = output / "extraction.log"

    print("=== EDU14 PARASITIC EXTRACTION ===", flush=True)

    print("Experiment:", args.experiment, flush=True)
    print("Input ODB:", input_db, flush=True)
    print("Output SPEF:", spef, flush=True)

    with logfile.open("w") as log:
        process = subprocess.Popen(
            command,
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

        for line in process.stdout:
            print(line, end="")
            log.write(line)

        if process.wait() != 0:
            raise RuntimeError("RC extraction failed")

    print("\nEDU14 PROJECT EXTRACTION COMPLETED")


if __name__ == "__main__":
    main()
