"""EDU14-specific LibreLane steps."""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

from librelane.common import Path as LLPath
from librelane.config import Variable
from librelane.logging import info
from librelane.state import DesignFormat, State
from librelane.steps import OdbpyStep, Step, StepException


def _default_mbit_bank_script() -> Path:
    repo_root = Path(
        os.environ.get(
            "EDU14_FLOW_ROOT",
            Path(__file__).resolve().parents[1],
        )
    )
    return repo_root / "scripts/synthesis/mbit_bank.py"


def _default_region_script() -> Path:
    repo_root = Path(
        os.environ.get(
            "EDU14_FLOW_ROOT",
            Path(__file__).resolve().parents[1],
        )
    )
    return repo_root / "scripts/physical/apply_placement_regions.py"


@Step.factory.register()
class MbitBanking(Step):
    """Bank mapped single-bit flip-flops into EDU14 MBIT cells."""

    id = "Edu14.MbitBanking"
    name = "MBIT Banking"
    long_name = "Multi-bit Flip-Flop Banking"

    inputs = [DesignFormat.NETLIST]
    outputs = [DesignFormat.NETLIST]

    config_vars = [
        Variable(
            "EDU14_MBIT_ENABLED",
            bool,
            "Enable EDU14 multi-bit flip-flop banking (disabled by default).",
            default=False,
        ),
        Variable(
            "EDU14_MBIT_MAX_WIDTH",
            int,
            "Maximum MBIT bank width: 2, 4, or 8.",
            default=8,
        ),
        Variable(
            "EDU14_MBIT_FLOP_CELLS",
            list[str],
            "Single-bit EDU14 flop cells eligible for banking.",
            default=["DFF_X1", "EDFF_X1"],
        ),
        Variable(
            "EDU14_MBIT_DEBANK_TYPES",
            list[str] | None,
            "MBIT cell-name wildcards to expand back to single-bit cells.",
        ),
        Variable(
            "EDU14_MBIT_DEBANK_BUSES",
            list[str] | None,
            "Register-bus wildcards to keep as single-bit cells.",
        ),
        Variable(
            "EDU14_MBIT_DEBANK_INSTANCES",
            list[str] | None,
            "Generated bank-instance wildcards to expand back to single-bit cells.",
        ),
        Variable(
            "EDU14_MBIT_YOSYS",
            str,
            "Yosys executable used by the MBIT banking engine.",
            default="yosys",
        ),
        Variable(
            "EDU14_MBIT_BANK_SCRIPT",
            LLPath | None,
            "Optional override for the EDU14 MBIT banking script.",
        ),
    ]

    def run(self, state_in: State, **kwargs) -> tuple[dict, dict]:
        if not self.config["EDU14_MBIT_ENABLED"]:
            return {}, {}

        max_width = self.config["EDU14_MBIT_MAX_WIDTH"]
        if max_width not in (2, 4, 8):
            raise StepException(
                "EDU14_MBIT_MAX_WIDTH must be 2, 4, or 8"
            )

        script = Path(
            self.config["EDU14_MBIT_BANK_SCRIPT"]
            or _default_mbit_bank_script()
        )
        if not script.is_file():
            raise StepException(
                f"EDU14 MBIT banking script not found: {script}"
            )

        libs = self.toolbox.filter_views(
            self.config,
            self.config["CELL_LIBS"],
            self.config.get("SYNTH_CORNER"),
        )
        libs.extend(
            self.toolbox.get_macro_views(
                self.config,
                DesignFormat.LIB,
                self.config.get("SYNTH_CORNER"),
            )
        )
        libs = list(dict.fromkeys(libs))
        if not libs:
            raise StepException(
                "No EDU14 Liberty file matched the synthesis corner"
            )

        design_name = self.config["DESIGN_NAME"]
        input_netlist = Path(str(state_in[DesignFormat.NETLIST]))
        output_netlist = Path(self.step_dir) / f"{design_name}.mbit.v"
        report_path = Path(self.step_dir) / "mbit_report.json"
        work_dir = Path(self.step_dir) / "mbit_work"

        command = [
            sys.executable,
            str(script),
            "--input-verilog",
            str(input_netlist),
            "--output-verilog",
            str(output_netlist),
            "--top",
            design_name,
            "--flop-cells",
            ",".join(self.config["EDU14_MBIT_FLOP_CELLS"]),
            "--max-width",
            str(max_width),
            "--yosys",
            self.config["EDU14_MBIT_YOSYS"],
            "--work-dir",
            str(work_dir),
            "--report",
            str(report_path),
        ]
        for liberty in libs:
            command.extend(["--liberty", str(liberty)])

        for config_name, option in [
            ("EDU14_MBIT_DEBANK_TYPES", "--debank-types"),
            ("EDU14_MBIT_DEBANK_BUSES", "--debank-buses"),
            ("EDU14_MBIT_DEBANK_INSTANCES", "--debank-instances"),
        ]:
            for pattern in self.config[config_name] or []:
                command.extend([option, pattern])

        self.run_subprocess(command)

        if not output_netlist.is_file():
            shutil.copyfile(input_netlist, output_netlist)

        metrics = {}
        if report_path.is_file():
            report = json.loads(report_path.read_text())
            for metric_name, report_name in [
                ("mbit__original_single_bit_flops", "original_single_bit_flops"),
                ("mbit__banked_bits", "banked_bits"),
                ("mbit__banks__count", "banks"),
                ("mbit__clock_sink_reduction", "clock_sink_reduction_percent"),
            ]:
                if report_name in report:
                    metrics[metric_name] = report[report_name]

        return {
            DesignFormat.NETLIST: LLPath(output_netlist),
        }, metrics


@Step.factory.register()
class PlacementRegions(OdbpyStep):
    """Apply TOML-defined DEF placement regions before global placement."""

    id = "Edu14.PlacementRegions"
    name = "Placement Regions"
    long_name = "DEF Placement Regions"

    inputs = [DesignFormat.ODB]
    outputs = [DesignFormat.ODB, DesignFormat.DEF]

    config_vars = [
        Variable(
            "EDU14_REGION_CONFIG",
            LLPath | None,
            "Optional TOML file containing [[regions]] placement constraints.",
        ),
    ]

    def get_script_path(self) -> str:
        return str(_default_region_script())

    def get_command(self) -> list[str]:
        region_config = self.config["EDU14_REGION_CONFIG"]
        assert region_config is not None
        return super().get_command() + [
            "--config",
            str(region_config),
        ]

    def run(self, state_in: State, **kwargs) -> tuple[dict, dict]:
        if self.config["EDU14_REGION_CONFIG"] is None:
            info(
                "'EDU14_REGION_CONFIG' is not set. "
                f"Skipping '{self.id}'…"
            )
            return {}, {}
        return super().run(state_in, **kwargs)
