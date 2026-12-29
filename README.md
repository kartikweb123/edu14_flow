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

The older Python stage wrappers remain an educational harness. They do not
provide GDS, LVS, antenna, IR-drop, and EM signoff.

## LibreLane

The full-time implementation flow targets LibreLane 3.1.x. It is exposed to
LibreLane as the `Edu14` flow with the `Edu14.MbitBanking` and
`Edu14.PlacementRegions` steps in the `librelane_plugin_edu14` package. Put this
repository on `PYTHONPATH` so LibreLane discovers the plugin:

```sh
cd ~/pdk/edu14_flow
PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}" \
  librelane --manual-pdk --pdk-root "$HOME/pdk" -p edu14 -s edu14_sc \
  examples/librelane_smoke/config.json
```

The `Edu14` flow uses the EDU14 PDK's full Liberty files with no cell
exclusions. It includes DFF2/4/8, EDFF2/4/8, SDFF2/4/8, MUX8, clock cells,
and the physical-only families. It runs MBIT banking immediately after Yosys
synthesis and removes Magic, KLayout, Netgen, OpenRCX, and GDS signoff steps
because EDU14 has no corresponding manufacturing views or rule decks.

Validate the full-Liberty and MBIT path with Yosys 0.72:

```sh
python3 scripts/check_librelane_mbit.py --yosys "$(command -v yosys)"
```

An SRAM hard-macro example is provided in
`examples/librelane_sram/config.json`. It instantiates and places one
`SRAM_256X8` macro through LibreLane's `MACROS` configuration. The PDK
provides LEF, timing, Verilog, and abstract GDS views for `SRAM_256X8`,
`SRAM_512X8`, `SRAM_1024X8`, and `SRAM_1024X32` under
`edu14/libs.ref/edu14_sram`. The example connects the macro through
`PDN_MACRO_CONNECTIONS` and uses zero PDN halos so the core power stripes reach
the SRAM's met4/met5 power straps.

Validate the SRAM configuration, macro preservation through synthesis, and
OpenSTA linking after the PDK build:

```sh
python3 scripts/check_librelane_sram.py \
  --yosys "$(command -v yosys)" --opensta "$(command -v sta)"
```

### Placement regions

LibreLane does not natively load TOML files or import DEF `REGIONS` constraints
for placement. The EDU14 plugin adds `Edu14.PlacementRegions`, which reads a
TOML file and creates the corresponding OpenROAD `dbRegion` and placement
`dbGroup` objects before the first global-placement pass. The resulting DEF
contains both standard `REGIONS` and `GROUPS` sections.

Set the region file in the LibreLane JSON configuration:

```json
"EDU14_REGION_CONFIG": "dir::placement_regions.toml"
```

The TOML file uses die coordinates in microns, matching DEF region bounds:

```toml
[[regions]]
name = "sequentials_east"
type = "FENCE"
bounds = [40.0, 35.0, 65.0, 60.0]
cell_patterns = ["DFF*", "EDFF*", "SDFF*"]
```

`bounds` accepts either one `[x1, y1, x2, y2]` box or a list of boxes for a
non-rectangular region. `cell_patterns` matches cell master names and
`instance_patterns` matches instance names using shell-style wildcards. When
both selectors are present, an instance must match both. A region that matches
no instances is an error, and two regions may not claim the same instance.

`type = "FENCE"` is the default and emits `+ TYPE FENCE`; it keeps the selected
instances inside the bounds and excludes unassigned movable cells from them.
`type = "GUIDE"` emits `+ TYPE GUIDE`. OpenROAD 26.4's GPL still models region
groups as placement-constrained subregions, so use `FENCE` when containment
must be guaranteed.

The bounds can also be placed inside a project TOML under
`[[placement.regions]]`; either top-level `[[regions]]` or
`[[placement.regions]]` is accepted. The SRAM example includes
`examples/librelane_sram/placement_regions.toml` and keeps all EDU14 sequential
families inside its bounds.

### Asynchronous FIFO

`examples/librelane_async_fifo` is a complete two-clock design with an 8 ns
`wclk` write domain and an independent 13 ns `rclk` read domain. Because EDU14
SRAMs are single-port, single-clock macros, the FIFO gives each domain its own
`SRAM_256X8` (`u_wmem` and `u_rmem`) and transfers completed entries in order
with a two-phase request/acknowledge handshake. The handshake data and toggle
are protected with two-flop synchronizers, and full detection uses Gray-coded
pointers. Throughput is intentionally below one word per cycle because each
single-port SRAM transfer completes one word per handshake.

The flow produces two clock trees, one per domain, and applies these timing
bounds in `constraints/async_fifo.sdc`:

- `set_clock_groups -asynchronous` between `wclk` and `rclk`.
- Domain-specific input and output delays for write and read interfaces.
- Explicit 7.0 ns write-domain and 11.5 ns read-domain path bounds.
- Maximum transition, capacitance, and fanout limits.
- Three-corner STA guardbands in `constraints/corner_bounds.tcl`.
- One-micron placement/tap halos around the SRAMs; the power-grid halos remain
  zero so the macro power straps connect directly to the core grid.

The existing MBIT step banks all 80 single-bit pointer, synchronizer, and
handshake registers into 12 EDU14 MBIT macros. Simulate the RTL with Icarus
Verilog:

```sh
python3 scripts/check_librelane_async_fifo.py \
  --iverilog "$(command -v iverilog)"
```

Run the full two-clock implementation flow:

```sh
PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}" \
  librelane --manual-pdk --pdk-root "$HOME/pdk" -p edu14 -s edu14_sc \
  examples/librelane_async_fifo/config.json
```

Validate the simulation and a completed routed run together:

```sh
python3 scripts/check_librelane_async_fifo.py \
  --iverilog "$(command -v iverilog)" \
  --run-dir examples/librelane_async_fifo/runs/async_fifo_full
```
