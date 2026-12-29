# EDU14 implementation flow

This repository contains the implementation flow for the synthetic EDU14
teaching PDK. The primary flow is LibreLane (`Edu14`), with:

- Yosys synthesis over the full EDU14 Liberty views.
- `Edu14.MbitBanking` for DFF2/4/8 and EDFF2/4/8 banking.
- `Edu14.PlacementRegions` for TOML-defined DEF-style placement regions.
- Floorplanning, macro placement, PDN, placement, CTS, routing, and checks.
- Routed DEF/ODB output with estimated-RC timing.

The older Python stage wrappers remain available as an educational harness.
They use `config/project.toml` and OpenROAD Tcl stages. They do not provide
GDS, LVS, antenna, IR-drop, or manufacturing signoff.

The flow expects these sibling repositories:

```text
~/pdk/edu14
~/pdk/edu14_flow
~/pdk/librelane
```

## Contents

- [Dependencies and environment](#dependencies-and-environment)
- [TOML to JSON translation](#toml-to-json-translation)
- [LibreLane commands](#librelane-commands)
- [LibreLane CLI options](#librelane-cli-options)
- [Active EDU14 flow steps](#active-edu14-flow-steps)
- [LibreLane configuration reference](#librelane-configuration-reference)
- [Placement region TOML reference](#placement-region-toml-reference)
- [Bundled examples](#bundled-examples)
- [LibreLane outputs](#librelane-outputs)
- [Validation commands](#validation-commands)
- [EDU14 PDK commands and defaults](#edu14-pdk-commands-and-defaults)
- [Legacy Python stage flow](#legacy-python-stage-flow)
- [Discovering additional settings](#discovering-additional-settings)

## Dependencies and environment

The supported LibreLane environment is the LibreLane 3.1.x Nix development
shell. EDU14 is currently validated with LibreLane `3.1.1` (commit
`cacba4a2c0b0c5a4319753752f88ea6276c0a79f`). The shell supplies LibreLane,
OpenROAD, OpenSTA, and Yosys together. Yosys 0.72 or newer is required because
older ABC builds cannot read the full EDU14 Liberties containing `MUX8`.

Other requirements:

- Python 3.11 or newer (`tomllib` is used by the TOML tools).
- Nix with flakes support.
- Icarus Verilog (`iverilog` and `vvp`) for the asynchronous FIFO simulation.
- Verilator if `RUN_LINTER` is enabled.
- KLayout Python (`pya`) only for the PDK KLayout checks.

Enable the Nix daemon socket. Socket activation starts `nix-daemon.service` on
demand, so enabling the socket is sufficient:

```sh
sudo systemctl enable --now nix-daemon.socket
systemctl status nix-daemon.socket
```

Clone and enter the pinned LibreLane development shell:

```sh
mkdir -p "$HOME/pdk"
if [ ! -d "$HOME/pdk/librelane/.git" ]; then
  git clone --branch 3.1.1 --depth 1 \
    https://github.com/librelane/librelane.git \
    "$HOME/pdk/librelane"
fi

git -C "$HOME/pdk/librelane" describe --tags --always
# Expected output: 3.1.1

nix --extra-experimental-features "nix-command flakes" \
  develop "$HOME/pdk/librelane" --command bash
```

The LibreLane installation is intentionally a Nix development shell rather than
a Python `pip install`: EDU14 check scripts call `yosys`, `openroad`, and `sta`
directly, so those tools must share the same environment as `librelane`. The
LibreLane flake pins compatible versions of all three.

For faster Nix builds, add the LibreLane binary cache to `/etc/nix/nix.conf` if
those entries are not already present:

```ini
extra-substituters = https://nix-cache.fossi-foundation.org
extra-trusted-public-keys = nix-cache.fossi-foundation.org:3+K59iFwXqKsL7BNu6Guy0v+uTlwsxYQxjspXzqLYQs=
extra-experimental-features = nix-command flakes
```

The classic `nix-shell` entry point is also supported:

```sh
cd "$HOME/pdk/librelane"
nix-shell shell.nix
```

Run `librelane --smoke-test` once inside the environment to verify the
installation.

### Windows Subsystem for Linux (WSL)

This project works on **WSL2**, which LibreLane requires. WSL1 is not
supported. Ubuntu 22.04 or newer is the recommended distribution.

From Windows PowerShell, verify the distribution is WSL version 2:

```powershell
wsl --list --verbose
```

The `VERSION` column for Ubuntu must be `2`. If systemd is not enabled in
WSL, set the following in `/etc/wsl.conf`:

```ini
[boot]
systemd=true
```

Then restart WSL from PowerShell:

```powershell
wsl --shutdown
```

Install Nix inside Ubuntu with the official Nix installer and the LibreLane
binary cache. Do not install Nix from `apt`:

```sh
curl --proto '=https' --tlsv1.2 -fsSL https://artifacts.nixos.org/nix-installer | \
  sh -s -- install --no-confirm --extra-conf "
    extra-substituters = https://nix-cache.fossi-foundation.org
    extra-trusted-public-keys = nix-cache.fossi-foundation.org:3+K59iFwXqKsL7BNu6Guy0v+uTlwsxYQxjspXzqLYQs=
    extra-experimental-features = nix-command flakes
"
```

Close and reopen the WSL terminal after Nix is installed, then enable the Nix
daemon socket:

```sh
sudo systemctl enable --now nix-daemon.socket
```

Keep all repositories on the Linux filesystem, for example under `~/pdk`, and
do not work from `/mnt/c` or another Windows-mounted path. Paths under `/mnt/c`
are much slower, do not preserve all POSIX behavior expected by Nix and shell
scripts, and can cause symlink, permission, and line-ending problems.

Clone the EDU14 repositories and pinned LibreLane release inside WSL:

```sh
mkdir -p "$HOME/pdk"
git clone https://github.com/kartikweb123/edu14.git "$HOME/pdk/edu14"
git clone https://github.com/kartikweb123/edu14_flow.git "$HOME/pdk/edu14_flow"
git clone --branch 3.1.1 --depth 1 \
  https://github.com/librelane/librelane.git "$HOME/pdk/librelane"

cd "$HOME/pdk/librelane"
nix --extra-experimental-features "nix-command flakes" \
  develop --command bash
```

If any repository was checked out on Windows, use LF line endings:

```sh
git config --global core.autocrlf input
```

Run the flow headlessly inside WSL. A WSL kernel is a real Linux kernel, so
Yosys, OpenROAD, OpenSTA, Icarus Verilog, and the EDU14 scripts execute
natively. KLayout GUI use requires WSLg, but the implementation flow itself is
headless.

Set up the project in that shell:

```sh
cd ~/pdk/edu14_flow
export PDK_ROOT="$HOME/pdk"
export EDU14_FLOW_ROOT="$PWD"
export PYTHONPATH="$EDU14_FLOW_ROOT${PYTHONPATH:+:$PYTHONPATH}"
```

Verify the tools:

```sh
librelane --version
command -v yosys openroad sta
yosys -V
```

Environment variables used by this project:

| Variable | Used by | Purpose |
| --- | --- | --- |
| `PDK_ROOT` | LibreLane, PDK scripts | Parent directory containing `edu14/` |
| `EDU14_FLOW_ROOT` | `librelane_plugin_edu14` | Root holding `scripts/` and `librelane_plugin_edu14/`; defaults to the package parent |
| `PYTHONPATH` | LibreLane | Must include `~/pdk/edu14_flow` so the plugin is discovered |
| `EDU14_PROJECT_ROOT` | Legacy wrappers | Project directory containing `config/project.toml`; defaults to the current directory |
| `EDU14_EXPERIMENT` | Legacy wrappers | Experiment subdirectory under `experiments/`; defaults to `baseline` |
| `EDU14_CORNER` | PDK extraction helper | Corner used when `--corner` is omitted; defaults to `tt_025C_0v80` |
| `LIBRELANE_ROOT` | `edu14/scripts/run_side_synthesis.sh` | LibreLane checkout used by `nix develop`; defaults to `$HOME/pdk/librelane` |

Build and validate the PDK before a clean LibreLane run:

```sh
cd ~/pdk/edu14
python3 scripts/build_pdk.py
python3 scripts/check_librelane.py --yosys "$(command -v yosys)"
```

`build_pdk.py` has no command-line options. It regenerates layers, vias,
dielectrics, RC models, technology/cell/sRAM LEFs and Liberties, Verilog
models, PDN scripts, KLayout data, and LibreLane PDK configuration, then runs
the built-in geometry, pin-access, RC, and LibreLane checks.

## TOML to JSON translation

LibreLane natively reads JSON, YAML, and Tcl configuration files, not TOML.
Use `scripts/toml_to_librelane.py` to keep human-readable TOML as the source
and generate the JSON that LibreLane consumes:

```sh
python3 scripts/toml_to_librelane.py examples/librelane_smoke/config.toml
python3 scripts/toml_to_librelane.py examples/librelane_sram/config.toml
python3 scripts/toml_to_librelane.py examples/librelane_async_fifo/config.toml
python3 scripts/toml_to_librelane.py examples/librelane_counter/config.toml
python3 scripts/toml_to_librelane.py examples/librelane_crc8/config.toml
python3 scripts/toml_to_librelane.py examples/librelane_sram_bridge/config.toml
```

Each command writes `config.json` next to the input TOML. Verify that checked-in
JSON files are synchronized with their TOML sources:

```sh
python3 scripts/toml_to_librelane.py --check \
  examples/librelane_smoke/config.toml \
  examples/librelane_sram/config.toml \
  examples/librelane_async_fifo/config.toml \
  examples/librelane_counter/config.toml \
  examples/librelane_crc8/config.toml \
  examples/librelane_sram_bridge/config.toml
```

Translator CLI options:

| Option | Description |
| --- | --- |
| `INPUT...` | One or more TOML files; the default output is `<stem>.json` beside each input |
| `-o`, `--output FILE` | Explicit output path; valid only when there is one input |
| `--check` | Do not write; fail if the generated JSON is missing or stale |

TOML mapping rules:

- `[meta]` is copied unchanged to the JSON `meta` object.
- `[librelane]` is flattened into the top-level LibreLane namespace. Immediate
  keys are uppercased, so `clock_period` and `CLOCK_PERIOD` both become
  `CLOCK_PERIOD`.
- A top-level `[macros.*]` table becomes LibreLane's top-level `MACROS` object.
  Macro names and nested names such as `instances`, `lib`, and `tt_025C_0v80`
  are preserved exactly.
- Other top-level keys are preserved unchanged. This allows direct raw
  LibreLane variables when desired.
- Duplicate keys created by translation are rejected.

`dir::` paths are resolved relative to the configuration file's directory, or
to `--design-dir` when passed to LibreLane. `pdk_dir::` paths are resolved
relative to `$PDK_ROOT/$PDK`. Keep generated JSON beside its TOML source when
using `dir::`, or pass `--design-dir` explicitly.

Example TOML skeleton:

```toml
[meta]
version = 2
flow = "Edu14"

[librelane]
pdk = "edu14"
std_cell_library = "edu14_sc"
design_name = "my_design"
verilog_files = ["dir::rtl/my_design.v"]
clock_port = "clk"
clock_period = 10.0
vdd_nets = ["VDD"]
gnd_nets = ["VSS"]
fp_sizing = "relative"
fp_core_util = 35.0

[macros.SRAM_256X8.instances.u_sram]
location = [20.0, 20.0]
orientation = "N"
```

The bundled examples use the complete nested `MACROS` structure in their
`config.toml` files.

## LibreLane commands

Run a complete flow by selecting the `Edu14` flow through the configuration's
`meta.flow`, or explicitly with `--flow edu14`:

```sh
librelane \
  --manual-pdk --pdk-root "$PDK_ROOT" --pdk edu14 --scl edu14_sc \
  --run-tag smoke_full --overwrite --hide-progress-bar \
  examples/librelane_smoke/config.json
```

Run the SRAM example:

```sh
librelane \
  --manual-pdk --pdk-root "$PDK_ROOT" --pdk edu14 --scl edu14_sc \
  --run-tag sram_full --overwrite --hide-progress-bar \
  examples/librelane_sram/config.json
```

Run the two-clock asynchronous FIFO:

```sh
librelane \
  --manual-pdk --pdk-root "$PDK_ROOT" --pdk edu14 --scl edu14_sc \
  --run-tag async_fifo_full --overwrite --hide-progress-bar \
  examples/librelane_async_fifo/config.json
```

Run the simple counter example:

```sh
librelane \
  --manual-pdk --pdk-root "$PDK_ROOT" --pdk edu14 --scl edu14_sc \
  --run-tag counter_full --overwrite --hide-progress-bar \
  examples/librelane_counter/config.json
```

Run the intermediate CRC-8 example:

```sh
librelane \
  --manual-pdk --pdk-root "$PDK_ROOT" --pdk edu14 --scl edu14_sc \
  --run-tag crc8_full --overwrite --hide-progress-bar \
  examples/librelane_crc8/config.json
```

Run the advanced dual-clock SRAM bridge example:

```sh
librelane \
  --manual-pdk --pdk-root "$PDK_ROOT" --pdk edu14 --scl edu14_sc \
  --run-tag sram_bridge_full --overwrite --hide-progress-bar \
  examples/librelane_sram_bridge/config.json
```

Create a configuration interactively:

```sh
python3 -m librelane.config create-config \
  --file-name config.json --design-dir . --design-name my_design \
  --clock-port clk --clock-period 10.0 \
  --manual-pdk --pdk-root "$PDK_ROOT" --pdk edu14 --scl edu14_sc \
  rtl/my_design.v
```

`create-config` accepts positional source RTL files plus `--file-name`,
`--design-dir`, `--design-name`/`--top-module`, `--clock-port`,
`--clock-period`, `--manual-pdk`/`--ciel-pdk`, `--pdk-root`, `-p`/`--pdk`,
`-s`/`--scl`, `--pad`, `--condensed`/`--full`,
`--show-progress-bar`/`--hide-progress-bar`, and `--log-level`.

Common flow-control examples:

```sh
# Stop after a particular step
librelane --manual-pdk --pdk-root "$PDK_ROOT" --pdk edu14 --scl edu14_sc \
  --to OpenROAD.STAPrePNR examples/librelane_sram/config.json

# Run one step only from a saved state containing that step's inputs
librelane --manual-pdk --pdk-root "$PDK_ROOT" --pdk edu14 --scl edu14_sc \
  --only OpenROAD.DetailedPlacement \
  --with-initial-state runs/example/30-odb-manualglobalplacement/state_out.json \
  examples/librelane_sram/config.json

# Start from a saved state
librelane --manual-pdk --pdk-root "$PDK_ROOT" --pdk edu14 --scl edu14_sc \
  --from OpenROAD.DetailedPlacement \
  --with-initial-state runs/example/30-odb-manualglobalplacement/state_out.json \
  examples/librelane_sram/config.json

# Skip a step
librelane --manual-pdk --pdk-root "$PDK_ROOT" --pdk edu14 --scl edu14_sc \
  --skip OpenROAD.ResizerTimingPostCTS examples/librelane_sram/config.json

# Override settings for one run; values are JSON literals
librelane --manual-pdk --pdk-root "$PDK_ROOT" --pdk edu14 --scl edu14_sc \
  -c 'CLOCK_PERIOD=10.0' -c 'EDU14_MBIT_ENABLED=true' \
  examples/librelane_smoke/config.json
```

Step-level commands:

```sh
python3 -m librelane.steps --help
python3 -m librelane.steps run --help
python3 -m librelane.steps create-reproducible --help
python3 -m librelane.steps eject --help
```

`librelane.steps run` options:

| Option | Description |
| --- | --- |
| `-o`, `--output DIR` | Output directory for step artifacts |
| `--id TEXT` | Step ID; optional when present in `.meta.step` of the step config |
| `-c`, `--config FILE` | Step-specific `config.json`, required |
| `-i`, `--state-in FILE` | Input state JSON |
| `--pdk-root DIR` | PDK root for reproducible runs that do not embed the PDK |
| `--condensed` / `--full` | Log verbosity mode |
| `--show-progress-bar` / `--hide-progress-bar` | Progress display |
| `--log-level LEVEL` | `ALL`, `DEBUG`, `SUBPROCESS`, `VERBOSE`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL` (or numeric value) |

`librelane.steps create-reproducible` options: `-o/--output`, `-d/--step-dir`,
`--id`, `-c/--config`, `-i/--state-in`, `--include-pdk/--no-include-pdk`, and
`--flatten/--no-flatten`. `librelane.steps eject` options: `-o/--output`,
`--id`, `-c/--config`, and `-i/--state-in`.

## LibreLane CLI options

`librelane --help` reports the options for the installed LibreLane version:

| Option | Purpose |
| --- | --- |
| `--version` | Print the LibreLane version and exit |
| `--smoke-test` | Run LibreLane's built-in temporary smoke test |
| `--run-example NAME` | Copy and run a LibreLane example |
| `--manual-pdk` / `--volare-pdk`, `--ciel-pdk` | Use the local PDK tree or Ciel-managed PDK |
| `--pdk-root DIR` | PDK root directory; defaults to `PDK_ROOT` when set |
| `-p`, `--pdk NAME` | PDK name; use `edu14` |
| `-s`, `--scl NAME` | Standard-cell library; use `edu14_sc` |
| `--pad NAME` | Optional pad library |
| `-F`, `--from STEP` | Start at a step ID |
| `-T`, `--to STEP` | Stop after a step ID |
| `--only STEP` | Run only one step; overrides `--from` and `--to` |
| `-S`, `--skip STEP` | Skip a step; may be specified more than once |
| `--run-tag TAG` | Name the directory under `runs/` |
| `--last-run` | Use the latest existing run tag |
| `-f`, `--flow FLOW` | Select `classic`, `vhdlclassic`, `basic`, `chip`, `openinklayout`, `openinopenroad`, `openinmagic`, `optimizing`, `synthesisexploration`, or `edu14` |
| `-c`, `--override-config KEY=VALUE` | Override a configuration variable for one run; repeatable; values are JSON |
| `-e`, `--initial-state-element-override FORMAT=PATH` | Override an input state element |
| `-i`, `--with-initial-state FILE` | Merge an initial-state JSON; repeatable; later files override earlier files |
| `-j`, `--jobs N` | Maximum process/thread count |
| `--condensed` / `--full` | Suppress or show detailed subprocess output |
| `--show-progress-bar` / `--hide-progress-bar` | Control progress display |
| `--log-level LEVEL` | `ALL`, `DEBUG`, `SUBPROCESS`, `VERBOSE`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL` |
| `--reproducible STEP` | Generate a step reproducible and stop the flow |
| `--overwrite` | Replace an existing run with the same tag |
| `--design-dir DIR` | Base directory for `dir::` paths |
| `--save-views-to DIR` | Copy final views into a directory by format/corner |
| `--ef-save-views-to DIR` | Copy views in Efabless-compatible layout |
| `-m`, `--docker-mount PATH` / `--container-mount PATH` | Extra container mount; must precede containerization flags |
| `--docker-tty` / `--docker-no-tty` | Enable or disable container pseudo-TTY |
| `--dockerized` / `--containerized` | Run the flow in a container |

Configuration files may be JSON, YAML, or Tcl; Tcl support is deprecated.
Multiple configuration files are merged left to right, with later files taking
precedence. `meta.flow` selects the flow when the file is not passed with
`--flow`.

## Active EDU14 flow steps

The `Edu14` flow is derived from `Classic`. Its active step sequence is:

```text
01 Verilator.Lint                         [gated by RUN_LINTER]
02 Checker.LintTimingConstructs           [gated by RUN_LINTER]
03 Checker.LintErrors                     [gated by RUN_LINTER]
04 Checker.LintWarnings                   [gated by RUN_LINTER]
05 Yosys.JsonHeader
06 Yosys.Synthesis
07 Checker.YosysUnmappedCells
08 Checker.YosysSynthChecks
09 Checker.NetlistAssignStatements
10 Edu14.MbitBanking
11 OpenROAD.CheckSDCFiles
12 OpenROAD.CheckMacroInstances
13 OpenROAD.STAPrePNR
14 OpenROAD.Floorplan
15 OpenROAD.DumpRCValues
16 Odb.SetPowerConnections
17 Odb.ManualMacroPlacement
18 Edu14.PlacementRegions
19 OpenROAD.CutRows
20 OpenROAD.TapEndcapInsertion       [gated by RUN_TAP_ENDCAP_INSERTION]
21 Odb.AddPDNObstructions
22 OpenROAD.GeneratePDN
23 Odb.RemovePDNObstructions
24 Odb.AddRoutingObstructions
25 OpenROAD.GlobalPlacementSkipIO
26 OpenROAD.IOPlacement
27 Odb.CustomIOPlacement
28 Odb.ApplyDEFTemplate
29 OpenROAD.GlobalPlacement
30 Odb.WriteVerilogHeader
31 Checker.PowerGridViolations
32 OpenROAD.STAMidPNR
33 OpenROAD.RepairDesignPostGPL       [gated by RUN_POST_GPL_DESIGN_REPAIR]
34 Odb.ManualGlobalPlacement
35 OpenROAD.DetailedPlacement
36 OpenROAD.CTS                       [gated by RUN_CTS]
37 OpenROAD.STAMidPNR-1
38 OpenROAD.ResizerTimingPostCTS      [gated by RUN_POST_CTS_RESIZER_TIMING]
39 OpenROAD.STAMidPNR-2
40 OpenROAD.GlobalRouting
41 OpenROAD.RepairDesignPostGRT       [gated by RUN_POST_GRT_DESIGN_REPAIR]
42 OpenROAD.ResizerTimingPostGRT      [gated by RUN_POST_GRT_RESIZER_TIMING]
43 OpenROAD.STAMidPNR-3
44 OpenROAD.DetailedRouting           [gated by RUN_DRT]
45 OpenROAD.STAMidPNR-4
46 Odb.RemoveRoutingObstructions
47 OpenROAD.CheckAntennas
48 Checker.TrDRC
49 Odb.ReportDisconnectedPins
50 Checker.DisconnectedPins
51 Odb.ReportWireLength
52 Checker.WireLength
53 OpenROAD.FillInsertion              [gated by RUN_FILL_INSERTION]
54 Odb.CellFrequencyTables
55 Checker.SetupViolations
56 Checker.HoldViolations
57 Checker.MaxSlewViolations
58 Checker.MaxCapViolations
```

The flow adds `Edu14.MbitBanking` after `Checker.NetlistAssignStatements`,
adds `Edu14.PlacementRegions` after `Odb.ManualMacroPlacement`, and appends
`OpenROAD.STAMidPNR` after `OpenROAD.DetailedRouting`. `Edu14.MbitBanking` is
disabled by default; enable it with `EDU14_MBIT_ENABLED=true` or
`edu14_mbit_enabled = true` in TOML.

Signoff steps removed from `Edu14` include `OpenROAD.RCX`,
`OpenROAD.STAPostPNR`, `OpenROAD.IRDropReport`, `Magic.StreamOut`,
`KLayout.StreamOut`, `KLayout.Render`, `Magic.WriteLEF`,
`Odb.CheckDesignAntennaProperties`, `KLayout.XOR`, `Checker.XOR`,
`Magic.DRC`, `KLayout.DRC`, `Checker.MagicDRC`, `Checker.KLayoutDRC`,
`Magic.SpiceExtraction`, `Checker.IllegalOverlap`, `Netgen.LVS`, `Checker.LVS`,
`Yosys.EQY`, `Misc.ReportManufacturability`,
`Odb.CheckMacroAntennaProperties`, `OpenROAD.CheckAntennas`,
`OpenROAD.RepairAntennasPostGRT`, `OpenROAD.RepairAntennasPostDRT`,
`Odb.DiodesOnPorts`, and `Odb.HeuristicDiodeInsertion`.

### Flow gating variables

Booleans inherited from LibreLane's `Classic` flow:

| Variable | Default | Step affected |
| --- | ---: | --- |
| `RUN_LINTER` | `true` | `Verilator.Lint` and its checkers; examples set `false` |
| `RUN_TAP_ENDCAP_INSERTION` | `true` | `OpenROAD.TapEndcapInsertion` |
| `RUN_POST_GPL_DESIGN_REPAIR` | `true` | `OpenROAD.RepairDesignPostGPL` |
| `RUN_POST_GRT_DESIGN_REPAIR` | `false` | `OpenROAD.RepairDesignPostGRT` |
| `RUN_CTS` | `true` | `OpenROAD.CTS` |
| `RUN_POST_CTS_RESIZER_TIMING` | `true` | `OpenROAD.ResizerTimingPostCTS` |
| `RUN_POST_GRT_RESIZER_TIMING` | `false` | `OpenROAD.ResizerTimingPostGRT` |
| `RUN_DRT` | `true` | `OpenROAD.DetailedRouting` and `Checker.TrDRC` |
| `RUN_FILL_INSERTION` | `true` | `OpenROAD.FillInsertion` |
| `RUN_HEURISTIC_DIODE_INSERTION` | `false` | Removed in `Edu14` |
| `RUN_ANTENNA_REPAIR` | `true` | Removed in `Edu14` |
| `RUN_MCSTA` | `true` | `STAPostPNR` removed in `Edu14` |
| `RUN_SPEF_EXTRACTION` | `true` | `OpenROAD.RCX` removed in `Edu14` |
| `RUN_IRDROP_REPORT` | `true` | Removed in `Edu14` |
| `RUN_LVS` | `true` | Removed in `Edu14` |
| `RUN_MAGIC_STREAMOUT` | `true` | Removed in `Edu14` |
| `RUN_KLAYOUT_STREAMOUT` | `true` | Removed in `Edu14` |
| `RUN_MAGIC_WRITE_LEF` | `true` | Removed in `Edu14` |
| `RUN_KLAYOUT_XOR` | `true` | Removed in `Edu14` |
| `RUN_MAGIC_DRC` | `true` | Removed in `Edu14` |
| `RUN_KLAYOUT_DRC` | `true` | Removed in `Edu14` |
| `RUN_EQY` | `false` | Removed in `Edu14` |

## LibreLane configuration reference

Defaults below are the post-PDK values unless the setting is marked required.
All settings can be overridden in the design JSON/YAML/Tcl configuration.

### Design, clocks, and timing

| Setting | Default | Meaning |
| --- | --- | --- |
| `meta.version` | required | Configuration schema version; use `2` |
| `meta.flow` | required for automatic flow selection | Use `Edu14` |
| `PDK` | `sky130A` upstream | Use `edu14` |
| `STD_CELL_LIBRARY` | `edu14_sc` from EDU14 PDK | Standard-cell library |
| `DESIGN_NAME` | required | Top-level module and output basename |
| `VERILOG_FILES` | required | One RTL path or list of RTL paths |
| `VERILOG_INCLUDE_DIRS` | `null` | Optional include directories |
| `VERILOG_DEFINES` | `null` | Optional Verilog defines |
| `VDD_NETS` | required | Power nets; use `["VDD"]` |
| `GND_NETS` | required | Ground nets; use `["VSS"]` |
| `CLOCK_PORT` | required | Clock input port or list of clock ports |
| `CLOCK_NET` | same as `CLOCK_PORT` | Root clock net name or list of names |
| `CLOCK_PERIOD` | `10.0` ns | Synthesis timing target; custom SDCs can define different actual periods |
| `SYNTH_CORNER` | `DEFAULT_CORNER` | Corner used for synthesis |
| `DEFAULT_CORNER` | `tt_025C_0v80` | Default corner for non-overridden OpenROAD steps |
| `STA_CORNERS` | all three EDU14 corners | Corners for `STAPrePNR` and multi-corner STA |
| `PNR_CORNERS` | `[DEFAULT_CORNER]` in current OpenROAD steps | PnR-specific corner list |
| `PNR_SDC_FILE` | `null` | SDC used by implementation steps; `null` uses generated `FALLBACK_SDC` |
| `SIGNOFF_SDC_FILE` | `null` | SDC for signoff STA; unused when `STAPostPNR` is removed |
| `STA_EXTRA_CORNER_TCL_FILE` | `null` | Additional Tcl sourced by STA after the SDC; per-corner guardband hook |
| `TIMING_VIOLATION_CORNERS` | `["tt_025C_0v80"]` in EDU14 PDK | Corners whose timing violations are fatal by default |
| `SETUP_VIOLATION_CORNERS` | falls back to `TIMING_VIOLATION_CORNERS` | Setup violation corner wildcards |
| `HOLD_VIOLATION_CORNERS` | `["*"]` | Hold violation corner wildcards |
| `MAX_CAP_VIOLATION_CORNERS` | `[""]` | Max-cap violation corners; empty means warnings only |
| `MAX_SLEW_VIOLATION_CORNERS` | `[""]` | Max-slew violation corners; empty means warnings only |
| `MAX_TRANSITION_CONSTRAINT` | `0.2` ns in EDU14 SCL | Generated SDC maximum transition |
| `MAX_CAPACITANCE_CONSTRAINT` | `0.05` pF in EDU14 SCL | Generated SDC maximum capacitance |
| `MAX_FANOUT_CONSTRAINT` | `16` | Generated SDC maximum fanout |
| `CLOCK_UNCERTAINTY_CONSTRAINT` | `0.03` ns | Generated SDC clock uncertainty |
| `CLOCK_TRANSITION_CONSTRAINT` | `0.05` ns | Generated SDC clock transition |
| `TIME_DERATING_CONSTRAINT` | `0.0` % | Generated SDC early/late derate percentage |
| `IO_DELAY_CONSTRAINT` | `10.0` % | Generated SDC input/output delay as percentage of period |
| `OUTPUT_CAP_LOAD` | `5.0` | Generated SDC output load; converted to `0.005` pF by `base.sdc` |

Corner checking switches can be set independently. `SETUP_VIOLATION_CORNERS`,
`HOLD_VIOLATION_CORNERS`, `MAX_SLEW_VIOLATION_CORNERS`, and
`MAX_CAP_VIOLATION_CORNERS` accept corner names or wildcards and override
`TIMING_VIOLATION_CORNERS` for their checker.

The current LibreLane/OpenSTA integration runs `STAPrePNR` once per
`STA_CORNERS` entry, but the appended mid-PnR STA steps use `PNR_CORNERS` or
`DEFAULT_CORNER`. Resizer steps use `RSZ_CORNERS or STA_CORNERS`, and CTS uses
`CTS_CORNERS or STA_CORNERS`. Multi-corner `PNR_CORNERS` can expose
OpenSTA/OpenROAD scene limitations in this LibreLane version; validate a small
design before relying on it.

### Floorplan, macros, and PDN

| Setting | Default | Meaning |
| --- | --- | --- |
| `FP_SIZING` | `relative` | `relative` or `absolute` floorplan sizing |
| `FP_CORE_UTIL` | `50` % | Target core utilization in relative mode |
| `FP_ASPECT_RATIO` | `1` | Core height divided by width |
| `DIE_AREA` | `null` | `[x1, y1, x2, y2]` in µm; used with absolute sizing |
| `CORE_AREA` | `null` | `[x1, y1, x2, y2]` in µm; must be paired with `DIE_AREA` |
| `BOTTOM_MARGIN_MULT`, `TOP_MARGIN_MULT` | `4` site heights | Relative core margins |
| `LEFT_MARGIN_MULT`, `RIGHT_MARGIN_MULT` | `12` site widths | Relative core margins |
| `FP_OBSTRUCTIONS` | `null` | Permanent hard placement obstructions |
| `PL_SOFT_OBSTRUCTIONS` | `null` | Initial-placement-only soft obstructions |
| `FP_MACRO_HORIZONTAL_HALO` | `10` µm | Horizontal macro keepout for row cutting, tap insertion, and placement |
| `FP_MACRO_VERTICAL_HALO` | `10` µm | Vertical macro keepout for row cutting and tap insertion |
| `FP_TAPCELL_DIST` | `20.0` µm in EDU14 | Tap-cell spacing |
| `FP_PRUNE_THRESHOLD` | `null` | Remove row fragments narrower than this width |
| `FP_FLIP_SITES` | `null` | Site names to flip vertically |
| `EXTRA_SITES` | `null` | Additional placement sites beyond `PLACE_SITE` |
| `PLACE_SITE` | `edu14_sc_site` | Floorplan placement site |
| `WELLTAP_CELL` | `TAP_X1` | Tap cell master |
| `ENDCAP_CELL` | `ENDCAP_X1` | Row endcap master |
| `FP_DEF_TEMPLATE` | `null` | Import die/core and compatible I/O pins from a DEF |
| `FP_TEMPLATE_MATCH_MODE` | `strict` | `strict` or `permissive` template-pin matching |
| `FP_TEMPLATE_COPY_POWER_PINS` | `false` | Always copy power pins from the template |
| `MACROS` | `null` | Nested hard-macro view and instance map |
| `MACRO_PLACEMENT_CFG` | `null` | Legacy line-based macro placement override |
| `MANUAL_GLOBAL_PLACEMENTS` | `null` | Per-instance coarse placement overrides |
| `PDN_HORIZONTAL_HALO` | `10` µm | PDN macro halo; use `0` for EDU14 SRAM straps |
| `PDN_VERTICAL_HALO` | `10` µm | PDN macro halo; use `0` for EDU14 SRAM straps |
| `PDN_MACRO_CONNECTIONS` | `null` | List of `<instance_regex> <vdd_net> <gnd_net> <vdd_pin> <gnd_pin>` entries |
| `PDN_CONNECT_MACROS_TO_GRID` | `true` | Connect placed macros to the top-level grid |
| `PDN_ENABLE_GLOBAL_CONNECTIONS` | `true` | Create global power connections |
| `PDN_CFG` | `null` | Optional custom PDN Tcl configuration |
| `PDN_MULTILAYER`, `PDN_ENABLE_RAILS`, `PDN_ENABLE_PINS` | `true` | PDN structure controls |
| `PDN_CORE_RING` | `false` | Enable core power ring |
| `PDN_SKIPTRIM` | `false` | Skip PDN stub trimming |
| `PDN_EXTEND_TO` | `core_ring` | Stripe/ring extent |
| `PDN_OBSTRUCTIONS` | `null` | Obstructions added before PDN generation |
| `PDN_RAIL_LAYER`, `PDN_RAIL_WIDTH`, `PDN_RAIL_OFFSET` | PDK values | Rail geometry |
| `PDN_VERTICAL_LAYER`, `PDN_HORIZONTAL_LAYER` | `met4`, `met5` | Strap layers |
| `PDN_VWIDTH`, `PDN_HWIDTH` | `0.16`, `0.24` µm | Strap widths |
| `PDN_VSPACING`, `PDN_HSPACING` | `0.32`, `0.48` µm | Strap spacing |
| `PDN_VPITCH`, `PDN_HPITCH` | `8.0`, `8.0` µm | Strap pitch |
| `PDN_VOFFSET`, `PDN_HOFFSET` | `0.4`, `0.4` µm | Initial strap offset |
| `PDN_CORE_RING_VWIDTH`, `PDN_CORE_RING_HWIDTH` | `0.16`, `0.24` µm | Core-ring widths |
| `PDN_CORE_RING_VSPACING`, `PDN_CORE_RING_HSPACING` | `0.32`, `0.48` µm | Core-ring spacing |
| `PDN_CORE_RING_VOFFSET`, `PDN_CORE_RING_HOFFSET` | `0.4`, `0.4` µm | Core-ring offsets |

EDU14 SRAM macros require `PDN_HORIZONTAL_HALO = 0` and
`PDN_VERTICAL_HALO = 0` so the met4/met5 core straps reach the macro power
straps. `FP_MACRO_HORIZONTAL_HALO` and `FP_MACRO_VERTICAL_HALO` are independent
placement/tap keepouts; the examples use `1.0` µm to avoid an unnecessary
10 µm gap around the macro.

The `MACROS` object has this structure for each macro type:

```json
"SRAM_256X8": {
    "instances": {
        "u_sram": {"location": [20.0, 20.0], "orientation": "N"}
    },
    "gds": ["pdk_dir::libs.ref/edu14_sram/gds/SRAM_256X8.gds"],
    "lef": ["pdk_dir::libs.ref/edu14_sram/lef/SRAM_256X8.lef"],
    "vh": ["pdk_dir::libs.ref/edu14_sram/verilog/SRAM_256X8.vh"],
    "lib": {
        "tt_025C_0v80": ["pdk_dir::libs.ref/edu14_sram/lib/SRAM_256X8__tt_025C_0v80.lib"],
        "ss_125C_0v72": ["pdk_dir::libs.ref/edu14_sram/lib/SRAM_256X8__ss_125C_0v72.lib"],
        "ff_m40C_0v88": ["pdk_dir::libs.ref/edu14_sram/lib/SRAM_256X8__ff_m40C_0v88.lib"]
    },
    "spef": {},
    "spice": [],
    "sdf": {}
}
```

Available macro types are `SRAM_256X8`, `SRAM_512X8`, `SRAM_1024X8`, and
`SRAM_1024X32`. Their dimensions, pin interface, and timing ranges are
documented in `~/pdk/edu14/docs/srams.md`.

### Placement, resizing, CTS, routing, and timing

| Setting | Default | Meaning |
| --- | --- | --- |
| `PL_TARGET_DENSITY_PCT` | calculated | Global-placement density percentage |
| `PL_TIMING_DRIVEN` | `false` | Enable timing-driven GPL |
| `PL_ROUTABILITY_DRIVEN` | `true` | Enable routability-driven GPL |
| `PL_ROUTABILITY_OVERFLOW_THRESHOLD` | `null` | Routability overflow threshold |
| `PL_SKIP_INITIAL_PLACEMENT` | `false` | Skip GPL initial placement |
| `PL_WIRE_LENGTH_COEF` | `0.25` | Initial wirelength weight |
| `PL_MIN_PHI_COEFFICIENT`, `PL_MAX_PHI_COEFFICIENT` | `null` | GPL convergence bounds |
| `GPL_CELL_PADDING` | `0` sites | Global-placement cell padding |
| `DPL_CELL_PADDING` | `0` sites | Detailed-placement cell padding |
| `PL_MAX_DISPLACEMENT_X`, `PL_MAX_DISPLACEMENT_Y` | `500`, `100` sites/rows | Detailed-placement displacement limits |
| `PL_OPTIMIZE_MIRRORING` | `true` | Mirror cells after legalization |
| `PL_RESIZER_SETUP_SLACK_MARGIN` | `0.05` ns | Setup over-fix margin |
| `PL_RESIZER_HOLD_SLACK_MARGIN` | `0.1` ns; examples use `0.02` | Hold over-fix margin |
| `PL_RESIZER_SETUP_MAX_BUFFER_PCT`, `PL_RESIZER_HOLD_MAX_BUFFER_PCT` | `50` % | Buffer insertion limits |
| `PL_RESIZER_ALLOW_SETUP_VIOS` | `false` | Permit setup degradation while fixing hold |
| `RSZ_CORNERS` | `STA_CORNERS` | Resizer-specific corner override |
| `RSZ_DONT_TOUCH_RX`, `RSZ_DONT_TOUCH_LIST` | `$^`, `null` | Resizer exclusion controls |
| `CTS_ROOT_BUFFER` | `CLKBUF_X32` | Clock root buffer |
| `CTS_CLK_BUFFERS` | `CLKBUF_X8` through `CLKBUF_X32` | Allowed CTS buffers |
| `CTS_CORNERS` | `STA_CORNERS` | CTS-specific corner override |
| `CTS_SINK_CLUSTERING_ENABLE` | `true` | Enable sink clustering |
| `CTS_SINK_CLUSTERING_SIZE`, `CTS_SINK_CLUSTERING_MAX_DIAMETER` | `null` | Sink clustering controls |
| `CTS_MACRO_CLUSTERING_SIZE`, `CTS_MACRO_CLUSTERING_MAX_DIAMETER` | `null` | Macro sink clustering controls |
| `CTS_APPLY_NDR` | `half` | `none`, `root_only`, `half`, or `full` clock NDR |
| `CTS_MAX_CAP`, `CTS_MAX_SLEW` | `null` | Optional CTS characterization overrides |
| `CTS_CLK_MAX_WIRE_LENGTH` | `0` µm | Clock repair wire-length limit; `0` disables |
| `CTS_BALANCE_LEVELS`, `CTS_OBSTRUCTION_AWARE` | `null` | Additional CTS behavior controls |
| `RT_MIN_LAYER`, `RT_MAX_LAYER` | `met3`, `met10` | Signal routing layer range |
| `RT_CLOCK_MIN_LAYER`, `RT_CLOCK_MAX_LAYER` | `null` | Clock routing layer range |
| `GRT_LAYER_ADJUSTMENTS` | `[0, 0, 0.25, 0.15, 0.10, 0, ...]` | Per-layer routing capacity adjustments |
| `GRT_ADJUSTMENT` | `0.3` | Global routing edge reduction |
| `GRT_OVERFLOW_ITERS` | `50` | Global-route overflow iterations |
| `GRT_ALLOW_CONGESTION` | `false` | Permit congested global routing |
| `GRT_MACRO_EXTENSION` | `0` GCells | Extra routing blockage around macros |
| `DRT_OPT_ITERS` | `64` | Detailed-route optimization iterations |
| `DRT_SEED` | `-1` | Detailed-route random seed |
| `DRT_SAVE_SNAPSHOTS`, `DRT_SAVE_DRC_REPORT_ITERS` | `false`, `null` | Detailed-route diagnostics |
| `OPENROAD_THREADS`, `STA_THREADS` | auto | Tool parallelism; `STA_THREADS` controls parallel corner processes |
| `STA_MAX_VIOLATOR_COUNT` | `null` | Limit violating paths listed in `violator_list.rpt` |
| `STA_MACRO_PRIORITIZE_NL` | `true` | Prefer macro netlists/SPEFs over macro Liberty |
| `DEDUPLICATE_CORNERS` | `false` | Collapse identical corners outside final STA |

The remaining resizer, GRT, CTS, DRT, SDF, and synthesis variables are
accessible through the same configuration namespace. Use the discovery snippet
at the end of this file to print every variable supported by the active flow.

### Validation and error controls

| Setting | Default | Effect |
| --- | ---: | --- |
| `ERROR_ON_UNMAPPED_CELLS` | `true` | Fail on unmapped cells after synthesis |
| `ERROR_ON_SYNTH_CHECKS` | `true` | Fail on Yosys `check -assert` errors |
| `ERROR_ON_NL_ASSIGN_STATEMENTS` | `true` | Fail on mapped `assign` statements |
| `ERROR_ON_PDN_VIOLATIONS` | `true` | Fail on power-grid violations |
| `ERROR_ON_TR_DRC` | `true` | Fail on routing DRC errors |
| `ERROR_ON_DISCONNECTED_PINS` | `true` | Fail on critical disconnected pins |
| `ERROR_ON_LONG_WIRE` | `true` | Fail when `WIRE_LENGTH_THRESHOLD` is set and exceeded |
| `WIRE_LENGTH_THRESHOLD` | `null` | Long-wire threshold; unset skips the wire-length checker |
| `ERROR_ON_LINTER_ERRORS` | `true` | Fail on Verilator errors |
| `ERROR_ON_LINTER_WARNINGS` | `false` | Fail on Verilator warnings |
| `ERROR_ON_LINTER_TIMING_CONSTRUCTS` | `true` | Fail on lint timing constructs |
| `ERRORS_ON_UNMATCHED_IO` | `unmatched_design` | DEF-template I/O mismatch policy |

### EDU14 plugin settings

#### MBIT banking (`Edu14.MbitBanking`)

`Edu14.MbitBanking` runs after Yosys mapping and replaces eligible single-bit
flip-flops with wider DFF2/4/8 or EDFF2/4/8 cells before placement. Banking
keeps the original data and output nets, shares the clock pin across the bank,
and reduces the number of sequential-cell instances and clock sinks. Banking
is disabled by default; set `EDU14_MBIT_ENABLED=true` to enable this step.

| Setting | Type | Default | Meaning |
| --- | --- | --- | --- |
| `EDU14_MBIT_ENABLED` | bool | `false` | Enable MBIT banking |
| `EDU14_MBIT_MAX_WIDTH` | int | `8` | Maximum bank width; must be `2`, `4`, or `8` |
| `EDU14_MBIT_FLOP_CELLS` | list | `["DFF_X1", "EDFF_X1"]` | Single-bit cells eligible for banking |
| `EDU14_MBIT_DEBANK_TYPES` | list or null | `null` | MBIT cell-name wildcards to expand back to single-bit cells |
| `EDU14_MBIT_DEBANK_BUSES` | list or null | `null` | Source-bus wildcards to keep as single-bit cells |
| `EDU14_MBIT_DEBANK_INSTANCES` | list or null | `null` | Generated bank-instance wildcards to debank |
| `EDU14_MBIT_YOSYS` | string | `yosys` | Yosys executable |
| `EDU14_MBIT_BANK_SCRIPT` | path or null | `null` | Override the banking script |

Example TOML configuration:

```toml
[librelane]
edu14_mbit_enabled = true
edu14_mbit_max_width = 8
edu14_mbit_flop_cells = ["DFF_X1", "EDFF_X1"]
edu14_mbit_debank_types = ["EDFF8_X1"]
edu14_mbit_debank_buses = ["debug_*"]
edu14_mbit_debank_instances = ["edu14_mbit_DFF2_00000?"]
```

The generator derives wider cell names from each eligible master. With a
maximum width of 8, `DFF_X1` can become `DFF2_X1`, `DFF4_X1`, or `DFF8_X1`,
and `EDFF_X1` can become `EDFF2_X1`, `EDFF4_X1`, or `EDFF8_X1`. Widths are
tried from largest to smallest. Only flops identified as part of a named bus
are banked. The engine recognizes both packed vector nets (`q` with multiple
bits) and scalarized bus bits (`q[0]`, `q[1]`, ...) by their common base name,
then groups compatible bits on the same clock. Ordinary scalar flops and
unnamed flops remain single-bit even when they share a clock. Generated banks
are named `edu14_mbit_<family><width>_<serial>`, for example
`edu14_mbit_DFF8_000001`.

Debanking runs after banking and restores the original single-bit instances.
A generated bank is removed if any entry in any debank list matches it:

- `EDU14_MBIT_DEBANK_TYPES` matches the generated bank cell type, such as
  `DFF8_X1` or `EDFF4_X1`.
- `EDU14_MBIT_DEBANK_BUSES` matches the source register-bus name recorded for
  the bank, such as `q_en`.
- `EDU14_MBIT_DEBANK_INSTANCES` matches the generated bank instance name, such
  as `edu14_mbit_DFF8_000001`.

All three lists use case-sensitive shell-style `fnmatch` wildcards (`*`, `?`,
and `[seq]`), not regular expressions. A bank matching a type, bus, or
instance pattern is restored in full; individual bits are never debanked.
The current implementation has no regex selector for original single-bit
instance names. `EDU14_MBIT_FLOP_CELLS` is a global master-cell allow-list, and
the debank lists can only exclude banks after they have been generated.

The step writes `mbit_report.json` under `06-edu14-mbitbanking/`. Important
report fields are `original_single_bit_flops`, `banked_bits`,
`banks_created`, `banks`, `banks_detail`, `banks_debanked`,
`banks_debanked_detail`, `debank_rules`, `clock_sink_reduction_percent`, and
`cell_distribution`. The flow exposes `mbit__original_single_bit_flops`,
`mbit__banked_bits`, `mbit__banks__count`, and
`mbit__clock_sink_reduction` as metrics.

#### Placement regions (`Edu14.PlacementRegions`)

| Setting | Type | Default | Meaning |
| --- | --- | --- | --- |
| `EDU14_REGION_CONFIG` | path or null | `null` | TOML file containing one or more placement regions; unset skips the step |

`EDU14_REGION_CONFIG` is resolved before the flow starts and must point to an
existing TOML file. The step runs after macro placement and before the first
global-placement pass.

Set `FP_MACRO_HORIZONTAL_HALO` and `FP_MACRO_VERTICAL_HALO` explicitly for macro
designs. The defaults are 10 µm and create a corresponding 10 µm placement gap;
the bundled macro examples set both to 1 µm.

## Placement region TOML reference

Example:

```toml
[[regions]]
name = "sequentials_east"
type = "FENCE"
bounds = [40.0, 35.0, 65.0, 60.0]
cell_patterns = ["DFF*", "EDFF*", "SDFF*"]
instance_patterns = ["u_core/*"]
```

The same array may be written under `[[placement.regions]]` in a project TOML.

| Field | Required | Meaning |
| --- | --- | --- |
| `name` | yes | DEF region name; must start with a letter or `_` and contain only letters, digits, `_`, `.`, or `-` |
| `type` | no | `FENCE` (default) or `GUIDE` |
| `bounds` | yes | One `[x1, y1, x2, y2]` box or a list of boxes, in microns in DEF/die coordinates |
| `cell_patterns` | one selector required | Cell-master shell wildcards such as `DFF*` |
| `instance_patterns` | one selector required | Instance-name shell wildcards such as `u_core/*` |

If both selector fields are present, an instance must match both. A region
matching zero instances is an error, and two regions cannot claim the same
instance. `FENCE` maps to `dbRegionType::EXCLUSIVE` and `+ TYPE FENCE`; `GUIDE`
maps to `SUGGESTED` and `+ TYPE GUIDE`. OpenROAD 26.4's GPL still treats region
groups as constrained subregions, so use `FENCE` for guaranteed containment.

The step creates both a `dbRegion` and a placement `dbGroup`; a bare DEF
`+ REGION` assignment is not honored by this OpenROAD version. The resulting
DEF contains both `REGIONS` and `GROUPS`, and the step reports
`edu14__region__count` and `edu14__region__instance__count` metrics.

## Bundled examples

| Example | Configuration | Purpose |
| --- | --- | --- |
| `examples/librelane_smoke` | Relative floorplan, 35% core utilization, 5 ns clock, MBIT width 8 | Minimal full-flow smoke design |
| `examples/librelane_sram` | Absolute 100 × 100 µm die, one `SRAM_256X8`, sequential placement region, zero PDN halos | Hard-macro integration |
| `examples/librelane_async_fifo` | Two SRAMs, `wclk=8` ns, `rclk=13` ns, async clock groups, custom SDC and per-corner bounds, 1 µm placement halos | Two-clock asynchronous FIFO |
| `examples/librelane_counter` | Relative floorplan, 10 ns clock, MBIT left at its disabled default | Simple progression example: loadable up/down counter |
| `examples/librelane_crc8` | Absolute 60 × 60 µm die, 8 ns custom SDC, sequential FENCE region, MBIT enabled | Intermediate progression example: byte-wise CRC-8 engine |
| `examples/librelane_sram_bridge` | `SRAM_256X8` plus `SRAM_512X8`, `src_clk=10` ns and `dst_clk=14` ns, CDC handshake, custom SDC, per-corner bounds, sequential region, MBIT | Advanced progression example: dual-clock SRAM-to-SRAM copy engine |
| `examples/picorv32_clock` | Legacy `config/project.toml` and SDC | PicoRV32 legacy wrapper example |

For the SRAM example:

```sh
python3 scripts/check_librelane_sram.py \
  --yosys "$(command -v yosys)" --opensta "$(command -v sta)"
```

For the asynchronous FIFO, simulation and routed-result validation use:

```sh
python3 scripts/check_librelane_async_fifo.py \
  --iverilog "$(command -v iverilog)"

python3 scripts/check_librelane_async_fifo.py \
  --iverilog "$(command -v iverilog)" \
  --run-dir examples/librelane_async_fifo/runs/async_fifo_full
```

The simple-to-advanced progression examples are validated together:

```sh
python3 scripts/check_librelane_examples.py \
  --iverilog "$(command -v iverilog)" \
  --counter-run-dir examples/librelane_counter/runs/counter_full \
  --crc8-run-dir examples/librelane_crc8/runs/crc8_full \
  --sram-bridge-run-dir examples/librelane_sram_bridge/runs/sram_bridge_full
```

The async FIFO uses two single-port EDU14 SRAMs because the EDU14 SRAM
interface has one clock. Each domain owns one SRAM, and a registered two-phase
transfer copies entries in order between domains. Throughput is below one word
per cycle by design; a full-rate asynchronous FIFO would require a dual-clock
SRAM macro.

The progression examples exercise increasingly complete flow features:

- The simple counter uses the default relative floorplan and leaves MBIT
  banking disabled. It includes a self-checking simulation for load, up/down
  counting, wrap, and terminal-count behavior.
- The intermediate CRC-8 engine adds a custom SDC, an absolute floorplan, a
  FENCE placement region for sequential cells, and explicit named-bus MBIT
  banking. Its simulation checks the standard CRC-8 result `0xf4` for
  `123456789`.
- The advanced SRAM bridge uses differently sized macros on unrelated clocks.
  A request/acknowledge CDC handshake transfers a byte stream from
  `SRAM_256X8` to `SRAM_512X8`; the example also configures per-corner timing
  bounds, macro placement halos, PDN macro connections, a sequential region,
  and MBIT banking. Its simulation verifies a full 256-byte transfer across
  both clock domains.

## LibreLane outputs

Each invocation creates (or overwrites with `--overwrite`) a run directory:

```text
runs/<run-tag>/
  01-yosys-jsonheader/
  02-yosys-synthesis/
  ...
  <step-name>/
    config.json
    state_in.json
    state_out.json
    _env.tcl
    *.log
    or_metrics_out.json
    <step views>
  final/
    def/<design>.def
    odb/<design>.odb
    nl/<design>.nl.v
    pnl/<design>.pnl.v
    sdc/<design>.sdc
    sdf/<corner>/<design>__<corner>.sdf
    vh/<design>.vh
    metrics.json
    metrics.csv
```

`runs/`, `build/`, and `experiments/` are gitignored. The per-step
`config.json` is the resolved configuration and includes PDK defaults and user
overrides. For a full-flow check, use `final/metrics.json` and
`final/def/<design>.def`.

## Validation commands

| Command | Options | What it validates |
| --- | --- | --- |
| `python3 scripts/toml_to_librelane.py` | `INPUT...`, `-o/--output`, `--check` | TOML-to-JSON translation and stale generated JSON |
| `python3 scripts/check_librelane_mbit.py` | `--yosys` (default `yosys`), `--pdk-root` (default sibling `edu14`), `--output` (default `build/librelane_mbit`) | Full-Liberty Yosys/ABC mapping, MBIT widths 2/4/8, named-bus-only grouping, and scalar-flop retention |
| `python3 scripts/check_librelane_sram.py` | `--yosys`, `--opensta`, `--pdk-root`, `--output` (default `build/librelane_sram`) | SRAM config/TOML sync, region file, macro paths, macro preservation, Yosys/OpenSTA linking |
| `python3 scripts/check_librelane_async_fifo.py` | `--iverilog`, `--run-dir`, `--output` (default `build/librelane_async_fifo`) | Async FIFO config/TOML sync, simulation, two SRAMs, MBIT banking, routed metrics |
| `python3 scripts/check_librelane_examples.py` | `--iverilog`, `--counter-run-dir`, `--crc8-run-dir`, `--sram-bridge-run-dir`, `--output` (default `build/librelane_examples`) | Counter, CRC-8, and SRAM-bridge config sync, simulations, placement regions, MBIT banking, macro preservation, and routed metrics |
| `python3 scripts/check_librelane_sram.py --help` | — | Prints all current options |
| `python3 scripts/check_librelane_async_fifo.py --help` | — | Prints all current options |
| `python3 scripts/check_librelane_examples.py --help` | — | Prints all current options |

`check_librelane_sram.py --opensta` requires `--yosys` because OpenSTA is run
after the Yosys/MBIT checks. Without the tool options, the checks validate
configuration and file presence only.

## EDU14 PDK commands and defaults

### PDK run commands

Run from `~/pdk/edu14` in the LibreLane development shell:

```sh
python3 scripts/build_pdk.py
python3 scripts/check_librelane.py --yosys "$(command -v yosys)"
python3 scripts/check_cell_equivalence.py --yosys "$(command -v yosys)" \
  --jobs 4 --output build/cell_equivalence
python3 scripts/check_icg.py --iverilog "$(command -v iverilog)" \
  --vvp "$(command -v vvp)" --yosys "$(command -v yosys)"
python3 scripts/check_sram.py --opensta "$(command -v sta)" \
  --yosys "$(command -v yosys)"
scripts/run_side_synthesis.sh
```

Additional PDK commands and options:

| Command | Options | Purpose |
| --- | --- | --- |
| `python3 scripts/build_pdk.py` | none | Regenerate and check the complete PDK |
| `python3 scripts/check_librelane.py` | `--yosys` | Check EDU14 views and generated LibreLane PDK configuration |
| `python3 scripts/check_cell_equivalence.py` | `--yosys`, `--jobs`, `--output`, `--match` | Prove generated cell models equivalent to reference logic |
| `python3 scripts/check_icg.py` | `--iverilog`, `--vvp`, `--yosys`, `--skip-simulation` | Simulate clock devices and verify synthesis exclusion |
| `python3 scripts/check_sram.py` | `--opensta`, `--yosys` | Validate SRAM LEF/Liberty/Verilog/GDS/macro config |
| `python3 scripts/check_klayout.py` | none | KLayout technology/view validation; requires KLayout Python (`pya`) |
| `python3 scripts/check_klayout_view.py` | none | KLayout abstract-view validation; requires `pya` |
| `python3 scripts/side_synthesis.py` | `--yosys`, `--corner` (repeatable), `--output` | Map representative RTL for selected corners |
| `scripts/run_side_synthesis.sh` | forwards args to `side_synthesis.py` | Runs side synthesis inside the LibreLane Nix shell; respects `LIBRELANE_ROOT` |
| `python3 scripts/run_extraction.py` | `--design` (required), `--odb` (required), `--output`, `--corner` | Generate SPEF from a routed ODB; `--corner` defaults to `EDU14_CORNER` or `tt_025C_0v80` |

Low-level extraction stages, normally called by `run_extraction.py`, are
`extract_geometry.py`, `map_terminals.py`, `build_routing_graph.py`,
`extract_rc.py`, and `write_spef.py`. They read `EDU14_DESIGN` (default
`inverter`), `EDU14_ODB`, `EDU14_CORNER`, and `EDU14_SPEF` where applicable.
The geometry stage must run in OpenROAD Python because it imports `odb`.

### PDK-level LibreLane defaults

Source: `~/pdk/edu14/libs.tech/librelane/config.tcl`.

| Setting | EDU14 value |
| --- | --- |
| `VDD_PIN` / `GND_PIN` | `VDD` / `VSS` |
| `DEFAULT_CORNER` | `tt_025C_0v80` |
| `STA_CORNERS` | `tt_025C_0v80`, `ss_125C_0v72`, `ff_m40C_0v88` |
| `TIMING_VIOLATION_CORNERS` | `tt_025C_0v80` |
| `DEFAULT_MAX_TRAN` | `0.2` ns |
| `PRIMARY_GDSII_STREAMOUT_TOOL` | `none` |
| `TECH_LEFS` | all three corners map to `edu14_tech.lef` |
| `RT_MIN_LAYER` / `RT_MAX_LAYER` | `met3` / `met10` |
| `LAYERS_RC` | Per-corner resistance/capacitance for `met1`–`met15` |
| `VIAS_R` | Per-corner resistance for `via1`–`via14` |
| `SIGNAL_WIRE_RC_LAYERS` | `met3` |
| `CLOCK_WIRE_RC_LAYERS` | `met13` |
| `GRT_LAYER_ADJUSTMENTS` | `0` for met1–2, `0.25` met3, `0.15` met4, `0.10` met5, `0` for met6–15 |

The three corners are:

| Corner | Process | Voltage | Temperature |
| --- | --- | ---: | ---: |
| `tt_025C_0v80` | Typical | 0.80 V | 25 °C |
| `ss_125C_0v72` | Slow | 0.72 V | 125 °C |
| `ff_m40C_0v88` | Fast | 0.88 V | -40 °C |

### Standard-cell LibreLane defaults

Source: `~/pdk/edu14/libs.tech/librelane/edu14_sc/config.tcl`.

| Setting | EDU14 value |
| --- | --- |
| `SCL_POWER_PINS` / `SCL_GROUND_PINS` | `VDD` / `VSS` |
| `CELL_LIBS` | Full `edu14_sc__<corner>.lib` for all three corners |
| `CELL_LEFS` | `edu14_sc.lef` |
| `CELL_GDS` | empty |
| `CELL_VERILOG_MODELS` | `edu14_sc.v` |
| `CELL_BB_VERILOG_MODELS` | `edu14_sc__blackbox.v` |
| `SYNTH_EXCLUDED_CELL_FILE` / `PNR_EXCLUDED_CELL_FILE` | empty files; no cell exclusions |
| `OUTPUT_CAP_LOAD` | `5.0` (converted to `0.005` pF by `base.sdc`) |
| `MAX_FANOUT_CONSTRAINT` | `16` |
| `MAX_TRANSITION_CONSTRAINT` | `0.2` ns |
| `MAX_CAPACITANCE_CONSTRAINT` | `0.05` pF |
| `CLOCK_UNCERTAINTY_CONSTRAINT` | `0.03` ns |
| `CLOCK_TRANSITION_CONSTRAINT` | `0.05` ns |
| `TIME_DERATING_CONSTRAINT` | `0.0` % |
| `IO_DELAY_CONSTRAINT` | `10.0` % of clock period |
| `SYNTH_DRIVING_CELL` | `BUF_X2/Y` |
| `SYNTH_CLK_DRIVING_CELL` | `CLKBUF_X8/Y` |
| `SYNTH_TIEHI_CELL` / `SYNTH_TIELO_CELL` | `TIEHI_X1/Y` / `TIELO_X1/Y` |
| `SYNTH_BUFFER_CELL` | `BUF_X1/A/Y` |
| `SYNTH_CLOCKGATE_POSEDGE_ICG` | `ICG_X1/EN/CLK/GCLK` |
| `PLACE_SITE` | `edu14_sc_site` |
| `IO_PIN_H_LAYER` / `IO_PIN_V_LAYER` | `met3` / `met4` |
| `FP_TRACKS_INFO` | `edu14_sc/tracks.info` |
| `GPL_CELL_PADDING` / `DPL_CELL_PADDING` | `0` |
| `CELL_PAD_EXCLUDE` | `TAP_*`, `ENDCAP_*`, `FILL_*`, `DECAP_*` |
| `WELLTAP_CELL` / `ENDCAP_CELL` | `TAP_X1` / `ENDCAP_X1` |
| `FP_TAPCELL_DIST` | `20.0` µm |
| `FILL_CELLS` | `FILL_X8`, `FILL_X4`, `FILL_X2`, `FILL_X1` |
| `DECAP_CELLS` | `DECAP_X16`, `DECAP_X8`, `DECAP_X4`, `DECAP_X2` |
| `PDN_RAIL_LAYER` | `met1` |
| `PDN_RAIL_WIDTH` / `PDN_RAIL_OFFSET` | `0.048` µm / `0.0` µm |
| `PDN_VERTICAL_LAYER` / `PDN_HORIZONTAL_LAYER` | `met4` / `met5` |
| `PDN_VWIDTH` / `PDN_HWIDTH` | `0.16` µm / `0.24` µm |
| `PDN_VSPACING` / `PDN_HSPACING` | `0.32` µm / `0.48` µm |
| `PDN_VPITCH` / `PDN_HPITCH` | `8.0` µm / `8.0` µm |
| `PDN_VOFFSET` / `PDN_HOFFSET` | `0.4` µm / `0.4` µm |
| `PDN_CORE_RING_VWIDTH` / `PDN_CORE_RING_HWIDTH` | `0.16` µm / `0.24` µm |
| `PDN_CORE_RING_VSPACING` / `PDN_CORE_RING_HSPACING` | `0.32` µm / `0.48` µm |
| `PDN_CORE_RING_VOFFSET` / `PDN_CORE_RING_HOFFSET` | `0.4` µm / `0.4` µm |
| `CTS_ROOT_BUFFER` | `CLKBUF_X32` |
| `CTS_CLK_BUFFERS` | `CLKBUF_X8`, `CLKBUF_X12`, `CLKBUF_X16`, `CLKBUF_X20`, `CLKBUF_X24`, `CLKBUF_X32` |

The PDK contains 292 logical standard cells and 306 LEF macros, including
`DFF2/4/8`, `EDFF2/4/8`, `SDFF2/4/8`, four `MUX8` variants, clock devices, and
physical-only cells. Clock cells are `dont_use` for ordinary data-path synthesis
but available to CTS and explicit clock structures.

### SRAM macro family

| Macro | Words × width | Address/data bits | Size (µm) | Area (µm²) | Access (ns) |
| --- | ---: | ---: | --- | ---: | ---: |
| `SRAM_256X8` | 256 × 8 | 8 / 8 | 12.960 × 12.672 | 164.229 | 0.38 |
| `SRAM_512X8` | 512 × 8 | 9 / 8 | 19.040 × 17.280 | 329.011 | 0.42 |
| `SRAM_1024X8` | 1024 × 8 | 10 / 8 | 26.480 × 24.768 | 655.857 | 0.46 |
| `SRAM_1024X32` | 1024 × 32 | 10 / 32 | 53.600 × 48.960 | 2624.256 | 0.58 |

All macros are **single-port and single-clock**. `CE` enables an access, `WE=1`
writes `D`, and `WE=0` reads `Q` on the rising edge of `CLK`. The GDS files are
abstract viewer shells, not manufacturing layouts.

## Legacy Python stage flow

The legacy harness reads `config/project.toml` from `EDU14_PROJECT_ROOT` and
writes files under `experiments/$EDU14_EXPERIMENT/`. It uses plain `openroad`,
`yosys`, and `python3` commands rather than LibreLane.

Set the project and experiment once per shell:

```sh
export EDU14_PROJECT_ROOT="$HOME/pdk/edu14_flow/examples/picorv32_clock"
export EDU14_EXPERIMENT=baseline
cd "$EDU14_PROJECT_ROOT"
```

`EDU14_EXPERIMENT` must match `[A-Za-z0-9_-]+`. The default is `baseline`.

### Stage command sequence

The intermediate stage scripts have no command-line options; they read
`EDU14_PROJECT_ROOT`, `EDU14_EXPERIMENT`, and `config/project.toml`.

```sh
python3 "$EDU14_FLOW_ROOT/scripts/synthesis/run_synthesis.py"
python3 "$EDU14_FLOW_ROOT/scripts/physical/run_floorplan.py"
python3 "$EDU14_FLOW_ROOT/scripts/physical/run_placement.py"
python3 "$EDU14_FLOW_ROOT/scripts/physical/run_pdn.py"
python3 "$EDU14_FLOW_ROOT/scripts/physical/run_cts.py"
python3 "$EDU14_FLOW_ROOT/scripts/physical/run_global_routing.py"
python3 "$EDU14_FLOW_ROOT/scripts/physical/run_detailed_routing.py"
python3 "$EDU14_FLOW_ROOT/scripts/physical/run_extraction.py"
python3 "$EDU14_FLOW_ROOT/scripts/timing/run_sta.py"
openroad -python "$EDU14_FLOW_ROOT/scripts/analysis/collect_metrics.py"
```

Optional MBIT experiment:

```sh
python3 "$EDU14_FLOW_ROOT/scripts/synthesis/transform_netlist.py" --mbff 4
python3 "$EDU14_FLOW_ROOT/scripts/synthesis/run_equivalence.py" \
  --experiment mbff4 --baseline-experiment baseline
export EDU14_EXPERIMENT=mbff4
```

Optional timing-driven flop-sizing probe, run after placement for the current
experiment:

```sh
python3 "$EDU14_FLOW_ROOT/scripts/physical/probe_flop_sizing.py"
```

### Legacy script command-line options

| Command | Options |
| --- | --- |
| `transform_netlist.py` | `--mbff {2,4,8}` (required) |
| `run_equivalence.py` | `--experiment` (default `EDU14_EXPERIMENT`), `--baseline-experiment` (default `baseline`) |
| `run_extraction.py` | `--experiment` (default `EDU14_EXPERIMENT`) |
| `run_sta.py` | `--experiment` (default `EDU14_EXPERIMENT`) |
| `collect_metrics.py` | `--experiment` (default `EDU14_EXPERIMENT`); must run through `openroad -python` |
| `probe_flop_sizing.py` | none; uses current `EDU14_EXPERIMENT` |
| `apply_placement_regions.py` | Internal LibreLane Odbpy script: `--config`, `--step-config`, `--input-lef`, `--output-odb`, `--output-def`, positional input ODB; invoked by `Edu14.PlacementRegions` |

### `mbit_bank.py` command-line reference

This is the standalone MBIT engine invoked by `Edu14.MbitBanking`. It can also
be run directly on a mapped Yosys netlist:

```sh
python3 scripts/synthesis/mbit_bank.py \
  --input-verilog input.v \
  --output-verilog banked.v \
  --liberty path/to/stdcell.lib \
  --top top_module \
  --flop-cells DFF_X1,EDFF_X1 \
  --max-width 8 \
  --work-dir build/mbit_work \
  --report build/mbit_report.json \
  --yosys yosys
```

| Option | Required | Default | Meaning |
| --- | ---: | --- | --- |
| `--input-verilog` | yes | — | Mapped single-bit input netlist |
| `--output-verilog` | yes | — | Banked output netlist |
| `--liberty` | yes, repeatable | — | Standard-cell or macro Liberty file |
| `--top` | yes | — | Top module name |
| `--flop-cell` | no, repeatable | — | Single-bit flop type to bank |
| `--flop-cells` | no | — | Comma/space-separated flop types; combined with `--flop-cell` |
| `--max-width` | no | `4` | `2`, `4`, or `8` |
| `--debank-types` | no, repeatable | none | Case-sensitive glob patterns matching generated bank cell types |
| `--debank-buses` | no, repeatable | none | Case-sensitive glob patterns matching source bus names |
| `--debank-instances` | no, repeatable | none | Case-sensitive glob patterns matching generated bank instance names |
| `--yosys` | no | `yosys` | Yosys executable |
| `--work-dir` | yes | — | Work directory for generated Yosys scripts/JSON |
| `--report` | yes | — | JSON report output |

Debank options use `fnmatch` wildcards and are ORed together. Any match
restores all member flops of that bank to their original single-bit cells.
They do not select original flops by regex; banking eligibility is controlled
by `--flop-cell`/`--flop-cells`.

### Legacy `config/project.toml` reference

Example project: `examples/picorv32_clock/config/project.toml`.

#### `[design]`

| Key | Type | Default | Meaning |
| --- | --- | --- | --- |
| `name` | string | present in example | Project metadata; not read by the current stage scripts |
| `top` | string | required | Top-level Verilog module |
| `rtl` | string or list | required | RTL file or files, relative to project root |

#### `[synthesis]`

| Key | Type | Default | Meaning |
| --- | --- | --- | --- |
| `flatten` | bool | `true` | Run Yosys `synth -flatten` |
| `abc_delay_ps` | int | `0` | ABC delay target in ps; `0` leaves ABC unconstrained; must be ≥ 0 |
| `parameters` | table | `{}` | Yosys `chparam` values applied to `top` |

#### `[pdk]`

| Key | Type | Default | Meaning |
| --- | --- | --- | --- |
| `root` | path | required | EDU14 PDK root; `~` and project-relative paths are expanded |
| `name` | string | present in example | Currently not read by the legacy scripts |
| `library` | string | `edu14_sc` | Standard-cell library folder name |
| `corner` | string | `tt_025C_0v80` | One of the three EDU14 corners |

#### `[clock]` and `[timing]`

These values generate `constraints/<top>.sdc` when that file does not already
exist. If a custom SDC exists, it is used unchanged and these fields do not
alter it.

| Section/key | Type | Meaning |
| --- | --- | --- |
| `clock.port` | string | Clock port name |
| `clock.period` | float | Clock period in ns |
| `clock.setup_uncertainty` | float | Setup-clock uncertainty in ns |
| `clock.hold_uncertainty` | float | Hold-clock uncertainty in ns |
| `clock.transition` | float | Clock and input transition in ns |
| `timing.input_delay` | float | Input delay relative to clock in ns |
| `timing.output_delay` | float | Output delay relative to clock in ns |
| `timing.output_load` | float | Output load in pF |

#### `[floorplan]`

| Key | Type | Meaning |
| --- | --- | --- |
| `utilization` | float | Target core utilization as a percentage |
| `aspect_ratio` | float | Core height divided by width |
| `margin` | float | Core-to-die margin in µm; snapped up to site dimensions |
| `site` | string | Placement site; `edu14_sc_site` for EDU14 |

#### `[placement]`

| Key | Type | Default | Meaning |
| --- | --- | --- | --- |
| `target_density` | float | required | GPL density passed directly (`0.40` means 40%) |
| `place_pins` | bool | `true` | Run `place_pins` between preliminary and final global placement |
| `io_horizontal_layers` | string | `met3` | Horizontal pin layer |
| `io_vertical_layers` | string | `met4` | Vertical pin layer |
| `refine` | bool | `false` | Run `improve_placement` |
| `refine_seed` | int | `42` | Seed for `improve_placement` |
| `optimize_mirroring` | bool | `false` | Run `optimize_mirroring` |
| `repair_design` | bool | `false` | Run pre-CTS `repair_design` |
| `max_utilization` | float | `50.0` | `repair_design` utilization limit; must be `(0, 100]` |

#### `[pdn]`

| Key | Type | Meaning |
| --- | --- | --- |
| `profile` | string | `full`, `medium`, or `local`; selects `$PDK/libs.tech/openroad/pdn_<profile>.tcl` |
| `power_net`, `ground_net`, `script` | — | Present in the sample as reserved comments; not read by `run_pdn.py` |

#### `[cts]`

| Key | Type | Default | Meaning |
| --- | --- | --- | --- |
| `root_buffer` | string | required | CTS root buffer cell |
| `buffers` | list of strings | required | Allowed CTS buffer cells |
| `sink_clustering` | bool | `true` | Enable sink clustering |

#### `[routing]`

| Key | Type | Default | Meaning |
| --- | --- | --- | --- |
| `signal_min_layer`, `signal_max_layer` | string | required | Signal routing layer range |
| `clock_min_layer`, `clock_max_layer` | string | required | Clock routing layer range |
| `congestion_iterations` | int | `50` | Global-route congestion iterations; must be ≥ 1 |
| `detailed_route_iterations` | int | required | Detailed-route iterations; must be 1–64 |
| `layer_adjustments` | table | `met3=0.25, met4=0.15, met5=0.10` | Layer-cost adjustments in `(0, 1]` |
| `power_layers` | list | present in example | Not read by the current legacy scripts |

The sample `[inputs]` table (`floorplan_def`, `sdcs`) is reserved for future
wrapper work and is not consumed by the current scripts. The LibreLane flow is
the preferred way to use custom SDCs (`PNR_SDC_FILE`, `SIGNOFF_SDC_FILE`) and
DEF templates (`FP_DEF_TEMPLATE`).

### Legacy output layout

For experiment `<exp>` and top module `<top>`:

```text
experiments/<exp>/
  synthesis/<top>_mapped.v, <top>_mapped.json, stats.json
  floorplan/<top>.odb, <top>.def, dimensions.json
  placement/<top>.odb, <top>.def, <top>.v, preliminary.odb,
            io_placed.odb, global_placement.odb
  pdn/<top>.odb, <top>.def
  cts/<top>.odb, <top>.def, <top>.v
  global_routing/<top>.odb, <top>.def, <top>.guide, congestion.rpt
  detailed_routing/<top>.odb, <top>.def, <top>.v, drc.rpt,
                   guide_coverage.csv
  extraction/<top>.spef
  sta/sta.log, sta.tcl
  metrics.json
```

Each stage writes its Tcl or Yosys script and log beside its outputs. The
legacy harness stops at routed DEF/ODB and this simplified timing/metrics
harness; it is not signoff.

## Discovering additional settings

List every active step ID in the `Edu14` flow:

```sh
PYTHONPATH="$HOME/pdk/edu14_flow${PYTHONPATH:+:$PYTHONPATH}" \
python3 - <<'PY'
from librelane_plugin_edu14.flow import Edu14
for index, step in enumerate(Edu14.Steps, 1):
    print(f"{index:02d} {step.id}")
PY
```

List every configuration variable contributed by the Edu14 flow and its steps:

```sh
PYTHONPATH="$HOME/pdk/edu14_flow${PYTHONPATH:+:$PYTHONPATH}" \
python3 - <<'PY'
from librelane_plugin_edu14.flow import Edu14

variables = {}
for step in Edu14.Steps:
    for variable in getattr(step, "config_vars", []):
        variables.setdefault(variable.name, variable)
for variable in Edu14.config_vars:
    variables.setdefault(variable.name, variable)

for name in sorted(variables):
    variable = variables[name]
    print(f"{name}: {variable.description} (default={variable.default!r})")
PY
```

The argument list for the installed LibreLane version is always authoritative:

```sh
librelane --help
python3 -m librelane.steps --help
python3 -m librelane.config create-config --help
```

Every resolved setting for a run is also written to each step's
`runs/<tag>/<step>/config.json`.
