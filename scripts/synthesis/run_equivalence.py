import argparse
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PDK = Path.home() / "pdk/edu14_v2"

parser = argparse.ArgumentParser()
parser.add_argument(
    "--experiment",
    choices=["mbff2", "mbff4", "mbff8"],
    default="mbff4",
)
args = parser.parse_args()

models = PDK / "libs.ref/edu14_sc/verilog/edu14_sc.v"

gold = ROOT / "experiments/baseline/synthesis/picorv32_mapped.v"
gate = ROOT / f"experiments/{args.experiment}/synthesis/picorv32_mapped.v"

out = ROOT / f"experiments/{args.experiment}/equivalence"
out.mkdir(parents=True, exist_ok=True)

for path in [models, gold, gate]:
    if not path.is_file():
        raise FileNotFoundError(path)

script = f"""
read_verilog "{models}"
read_verilog "{gold}"
hierarchy -check -top picorv32
proc
flatten
opt_clean
rename picorv32 gold
design -stash gold_design

read_verilog "{models}"
read_verilog "{gate}"
hierarchy -check -top picorv32
proc
flatten
opt_clean
rename picorv32 gate
design -stash gate_design

design -copy-from gold_design gold
design -copy-from gate_design gate

equiv_make gold gate equiv
hierarchy -top equiv

equiv_simple
equiv_induct -seq 4
equiv_status -assert
"""

script_path = out / "equivalence.ys"
script_path.write_text(script)

log_path = out / "equivalence.log"

with log_path.open("w") as log:
    process = subprocess.Popen(
        ["yosys", "-s", str(script_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )

    for line in process.stdout:
        print(line, end="")
        log.write(line)

    if process.wait() != 0:
        raise RuntimeError("Equivalence checking failed")

print("\nEDU14 MBFF EQUIVALENCE PASSED")
