"""EDU14 LibreLane flow definition."""

from librelane.flows import Flow
from librelane.flows.classic import Classic

from .steps import MbitBanking, PlacementRegions


@Flow.factory.register()
class Edu14(Classic):
    """Routed-DEF EDU14 flow with MBIT banking and no GDS signoff."""

    name = "EDU14 Implementation"

    Substitutions = {
        # Bank mapped flops before static timing analysis and physical design.
        "+Checker.NetlistAssignStatements": MbitBanking,
        # Apply sequential placement regions after macro placement and before
        # the first global-placement pass.
        "+Odb.ManualMacroPlacement": PlacementRegions,
        # EDU14 has no OpenRCX rules, transistor GDS, Magic technology,
        # KLayout DRC deck, antenna rules, or Netgen setup.
        "OpenROAD.RCX": None,
        "OpenROAD.STAPostPNR": None,
        "OpenROAD.IRDropReport": None,
        "Magic.StreamOut": None,
        "KLayout.StreamOut": None,
        "KLayout.Render": None,
        "Magic.WriteLEF": None,
        "Odb.CheckDesignAntennaProperties": None,
        "KLayout.XOR": None,
        "Checker.XOR": None,
        "Magic.DRC": None,
        "KLayout.DRC": None,
        "Checker.MagicDRC": None,
        "Checker.KLayoutDRC": None,
        "Magic.SpiceExtraction": None,
        "Checker.IllegalOverlap": None,
        "Netgen.LVS": None,
        "Checker.LVS": None,
        "Yosys.EQY": None,
        "Misc.ReportManufacturability": None,
        "Odb.CheckMacroAntennaProperties": None,
        "OpenROAD.CheckAntennas": None,
        "OpenROAD.RepairAntennasPostGRT": None,
        "OpenROAD.RepairAntennasPostDRT": None,
        "Odb.DiodesOnPorts": None,
        "Odb.HeuristicDiodeInsertion": None,
        # STA is run from the routed ODB using estimated RC. Final timing
        # checkers in Classic consume the metrics from this added step.
        "+OpenROAD.DetailedRouting": "OpenROAD.STAMidPNR",
    }
