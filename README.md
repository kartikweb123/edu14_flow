# EDU14 implementation flow

This repository contains configurable Python stage wrappers for a synthetic
EDU14 digital implementation flow using Yosys and OpenROAD. The reference
project is PicoRV32.

The flow expects these sibling repositories:

```text
~/pdk/edu14
~/pdk/edu14_flow
```

## Project selection

Each project supplies `config/project.toml`. The project root defaults to
the current directory; it can be set explicitly:

```sh
export EDU14_PROJECT_ROOT=$HOME/pdk/edu14_flow/examples/picorv32_clock
export EDU14_EXPERIMENT=baseline
cd "$EDU14_PROJECT_ROOT"
```

The PDK root, standard-cell library, Liberty corner, and wire RC corner are
selected from `[pdk]` in `project.toml`. Available corners are
`tt_025C_0v80`, `ss_125C_0v72`, and `ff_m40C_0v88`.

## Stage order

Run the stages from the project root:

```sh
python3 ../../scripts/synthesis/run_synthesis.py
python3 ../../scripts/physical/run_floorplan.py
python3 ../../scripts/physical/run_placement.py
python3 ../../scripts/physical/run_pdn.py
python3 ../../scripts/physical/run_cts.py
python3 ../../scripts/physical/run_global_routing.py
python3 ../../scripts/physical/run_detailed_routing.py
python3 ../../scripts/physical/run_extraction.py
python3 ../../scripts/timing/run_sta.py
openroad -python ../../scripts/analysis/collect_metrics.py
```

Each stage reads the previous stage under
`experiments/$EDU14_EXPERIMENT/` and writes a log and interchange files.

For non-baseline experiments, set `EDU14_EXPERIMENT` before every physical
stage. Extraction and STA also accept `--experiment`; metrics accepts the
same option when run through OpenROAD Python.

## Multi-bit banking

After baseline synthesis:

```sh
python3 ../../scripts/synthesis/transform_netlist.py --mbff 4
python3 ../../scripts/synthesis/run_equivalence.py \
  --experiment mbff4 \
  --baseline-experiment baseline
```

The generic Yosys-to-MBIT banking engine is
`scripts/synthesis/mbit_bank.py`. It accepts Yosys JSON and writes the
power-aware and power-free structural netlists after banking.

The banking engine also accepts `--debank-types`, `--debank-buses`, and
`--debank-instances` wildcard patterns.

## Current limits

The flow remains an educational implementation harness. It does not insert
the PDK's TAP, ENDCAP, FILL, and DECAP cells, perform timing repair after
placement/CTS, or provide GDS, LVS, antenna, IR-drop, and EM signoff.
