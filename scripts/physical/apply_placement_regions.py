#!/usr/bin/env python3
"""Create DEF-style placement regions from a TOML configuration."""

from __future__ import annotations

import fnmatch
import re
import tomllib
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any

import odb

from reader import click, click_odb, lln_metric_i


REGION_TYPE_MAP = {
    "FENCE": "EXCLUSIVE",
    "GUIDE": "SUGGESTED",
}

REGION_KEYS = {
    "name",
    "type",
    "bounds",
    "cell_patterns",
    "instance_patterns",
}

REGION_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*$")


@dataclass(frozen=True)
class RegionSpec:
    name: str
    region_type: str
    bounds: tuple[tuple[Decimal, Decimal, Decimal, Decimal], ...]
    cell_patterns: tuple[str, ...] | None
    instance_patterns: tuple[str, ...] | None


class RegionConfigError(ValueError):
    """An invalid placement-region configuration."""


def _decimal(value: Any, context: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RegionConfigError(f"{context} must be a number, got {value!r}")
    try:
        result = Decimal(str(value))
    except InvalidOperation as exc:
        raise RegionConfigError(
            f"{context} must be a finite number, got {value!r}"
        ) from exc
    if not result.is_finite():
        raise RegionConfigError(
            f"{context} must be a finite number, got {value!r}"
        )
    return result


def _parse_bounds(value: Any, region_name: str) -> tuple[
    tuple[Decimal, Decimal, Decimal, Decimal], ...
]:
    context = f"region {region_name!r} field 'bounds'"
    if not isinstance(value, list) or not value:
        raise RegionConfigError(
            f"{context} must be [x1, y1, x2, y2] or a non-empty list of such boxes"
        )

    raw_boxes = value
    if len(value) == 4 and all(
        not isinstance(item, list) for item in value
    ):
        raw_boxes = [value]

    boxes: list[tuple[Decimal, Decimal, Decimal, Decimal]] = []
    for index, raw_box in enumerate(raw_boxes):
        box_context = f"{context}[{index}]"
        if not isinstance(raw_box, list) or len(raw_box) != 4:
            raise RegionConfigError(
                f"{box_context} must be [x1, y1, x2, y2]"
            )
        x1, y1, x2, y2 = (
            _decimal(item, f"{box_context}[{position}]")
            for position, item in enumerate(raw_box)
        )
        if x1 >= x2 or y1 >= y2:
            raise RegionConfigError(
                f"{box_context} must satisfy x1 < x2 and y1 < y2"
            )
        boxes.append((x1, y1, x2, y2))
    return tuple(boxes)


def _parse_patterns(
    entry: dict[str, Any], key: str, region_name: str
) -> tuple[str, ...] | None:
    value = entry.get(key)
    if value is None:
        return None
    if not isinstance(value, list) or not value:
        raise RegionConfigError(
            f"region {region_name!r} field {key!r} must be a non-empty list of strings"
        )
    patterns: list[str] = []
    for index, pattern in enumerate(value):
        if not isinstance(pattern, str) or not pattern.strip():
            raise RegionConfigError(
                f"region {region_name!r} field {key!r}[{index}] "
                "must be a non-empty string"
            )
        patterns.append(pattern.strip())
    return tuple(patterns)


def _get_raw_regions(data: dict[str, Any]) -> list[Any]:
    top_level = data.get("regions")
    placement = data.get("placement")
    nested = (
        placement.get("regions")
        if isinstance(placement, dict)
        else None
    )
    if top_level is not None and nested is not None:
        raise RegionConfigError(
            "Define regions at top level or under placement.regions, not both"
        )
    regions = top_level if top_level is not None else nested
    if not isinstance(regions, list) or not regions:
        raise RegionConfigError(
            "Region TOML must contain a non-empty [[regions]] table"
        )
    return regions


def load_region_specs(config_path: Path) -> tuple[RegionSpec, ...]:
    """Load and validate region definitions from TOML."""

    try:
        with config_path.open("rb") as config_file:
            data = tomllib.load(config_file)
    except tomllib.TOMLDecodeError as exc:
        raise RegionConfigError(
            f"Invalid TOML in {config_path}: {exc}"
        ) from exc

    raw_regions = _get_raw_regions(data)

    specs: list[RegionSpec] = []
    seen_names: set[str] = set()
    for index, entry in enumerate(raw_regions):
        if not isinstance(entry, dict):
            raise RegionConfigError(f"[[regions]][{index}] must be a table")
        unknown = sorted(set(entry) - REGION_KEYS)
        if unknown:
            raise RegionConfigError(
                f"[[regions]][{index}] has unknown keys: {', '.join(unknown)}"
            )

        name = entry.get("name")
        if not isinstance(name, str) or not REGION_NAME_RE.fullmatch(name):
            raise RegionConfigError(
                f"[[regions]][{index}].name must match {REGION_NAME_RE.pattern!r}"
            )
        if name in seen_names:
            raise RegionConfigError(f"Duplicate region name: {name!r}")
        seen_names.add(name)

        raw_type = entry.get("type", "FENCE")
        if not isinstance(raw_type, str):
            raise RegionConfigError(
                f"region {name!r} field 'type' must be 'FENCE' or 'GUIDE'"
            )
        region_type = raw_type.strip().upper()
        if region_type not in REGION_TYPE_MAP:
            raise RegionConfigError(
                f"region {name!r} has unsupported type {raw_type!r}; use FENCE or GUIDE"
            )

        if "bounds" not in entry:
            raise RegionConfigError(
                f"region {name!r} is missing required field 'bounds'"
            )
        bounds = _parse_bounds(entry["bounds"], name)
        cell_patterns = _parse_patterns(entry, "cell_patterns", name)
        instance_patterns = _parse_patterns(entry, "instance_patterns", name)
        if cell_patterns is None and instance_patterns is None:
            raise RegionConfigError(
                f"region {name!r} must set 'cell_patterns', "
                "'instance_patterns', or both"
            )

        specs.append(
            RegionSpec(
                name=name,
                region_type=region_type,
                bounds=bounds,
                cell_patterns=cell_patterns,
                instance_patterns=instance_patterns,
            )
        )

    return tuple(specs)


def _matches_any(patterns: tuple[str, ...], value: str) -> bool:
    return any(fnmatch.fnmatchcase(value, pattern) for pattern in patterns)


def _select_instances(
    block: odb.dbBlock, spec: RegionSpec
) -> list[odb.dbInst]:
    selected: list[odb.dbInst] = []
    for instance in block.getInsts():
        if spec.cell_patterns is not None and not _matches_any(
            spec.cell_patterns, instance.getMaster().getName()
        ):
            continue
        if spec.instance_patterns is not None and not _matches_any(
            spec.instance_patterns, instance.getName()
        ):
            continue
        selected.append(instance)

    if not selected:
        raise RegionConfigError(
            f"region {spec.name!r} matched no instances"
        )
    return selected


def _to_dbu(value: Decimal, dbu: int) -> int:
    return int(
        (value * Decimal(dbu)).to_integral_value(rounding=ROUND_HALF_UP)
    )


def apply_region_specs(
    reader, specs: tuple[RegionSpec, ...]
) -> tuple[int, int]:
    """Validate and apply all regions transactionally before modifying ODB."""

    block = reader.block
    dbu = int(block.getDbUnitsPerMicron())
    core = block.getCoreArea()
    assignments: list[
        tuple[
            RegionSpec,
            list[odb.dbInst],
            tuple[tuple[int, int, int, int], ...],
        ]
    ] = []
    claimed_instances: dict[str, str] = {}
    existing_groups = {group.getName() for group in block.getGroups()}

    for spec in specs:
        if block.findRegion(spec.name) is not None:
            raise RegionConfigError(
                f"Region {spec.name!r} already exists in the input ODB"
            )

        boxes_dbu = tuple(
            tuple(_to_dbu(value, dbu) for value in bound)
            for bound in spec.bounds
        )
        if not any(
            x2 > core.xMin()
            and x1 < core.xMax()
            and y2 > core.yMin()
            and y1 < core.yMax()
            for x1, y1, x2, y2 in boxes_dbu
        ):
            raise RegionConfigError(
                f"region {spec.name!r} does not overlap the core area"
            )

        instances = _select_instances(block, spec)
        for instance in instances:
            instance_name = instance.getName()
            if instance_name in claimed_instances:
                raise RegionConfigError(
                    f"Instance {instance_name!r} matches both "
                    f"{claimed_instances[instance_name]!r} and {spec.name!r}"
                )
            if instance.getRegion() is not None:
                raise RegionConfigError(
                    f"Instance {instance_name!r} already belongs to region "
                    f"{instance.getRegion().getName()!r}"
                )
            if instance.getGroup() is not None:
                raise RegionConfigError(
                    f"Instance {instance_name!r} already belongs to group "
                    f"{instance.getGroup().getName()!r}"
                )
            claimed_instances[instance_name] = spec.name

        group_name = f"{spec.name}__group"
        if group_name in existing_groups:
            raise RegionConfigError(
                f"Group {group_name!r} already exists in the input ODB"
            )
        existing_groups.add(group_name)
        assignments.append((spec, instances, boxes_dbu))

    total_instances = 0
    for spec, instances, boxes_dbu in assignments:
        region = odb.dbRegion.create(block, spec.name)
        region.setRegionType(REGION_TYPE_MAP[spec.region_type])
        for box in boxes_dbu:
            odb.dbBox.create(region, *box)

        group = odb.dbGroup.create(region, f"{spec.name}__group")
        group.setType("PHYSICAL_CLUSTER")
        for instance in instances:
            group.addInst(instance)
            region.addInst(instance)

        total_instances += len(instances)
        print(
            f"Applied {spec.region_type} region {spec.name!r}: "
            f"{len(instances)} instance(s), {len(boxes_dbu)} boundary box(es)"
        )

    return len(specs), total_instances


@click.command()
@click.option(
    "-c",
    "--config",
    "region_config",
    required=True,
    type=click.Path(exists=True, dir_okay=False, file_okay=True, readable=True),
    help="TOML file containing [[regions]] definitions.",
)
@click_odb
def main(reader, region_config):
    try:
        specs = load_region_specs(Path(region_config))
        region_count, instance_count = apply_region_specs(reader, specs)
    except RegionConfigError as exc:
        raise click.ClickException(str(exc)) from exc

    lln_metric_i("edu14__region__count", region_count)
    lln_metric_i("edu14__region__instance__count", instance_count)


if __name__ == "__main__":
    main()
