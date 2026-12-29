#!/usr/bin/env python3
"""Translate readable TOML into LibreLane JSON configuration files."""

from __future__ import annotations

import argparse
import json
import sys
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any


class ConfigTranslationError(ValueError):
    """An invalid TOML structure for LibreLane translation."""


def _put(mapping: dict[str, Any], key: str, value: Any) -> None:
    if key in mapping:
        raise ConfigTranslationError(
            f"Duplicate LibreLane setting after translation: {key}"
        )
    mapping[key] = value


def translate_config(data: Mapping[str, Any]) -> dict[str, Any]:
    """Translate grouped TOML settings into a LibreLane config dictionary.

    ``[librelane]`` entries are flattened to the top-level LibreLane namespace.
    Immediate keys in that table are uppercased, so both ``design_name`` and
    ``DESIGN_NAME`` are accepted. A top-level ``[macros]`` table is renamed to
    LibreLane's ``MACROS`` object. Other top-level keys are preserved as-is.
    """

    result: dict[str, Any] = {}
    for key, value in data.items():
        if key == "librelane":
            if not isinstance(value, Mapping):
                raise ConfigTranslationError(
                    "'librelane' must be a TOML table"
                )
            for setting_name, setting_value in value.items():
                if not isinstance(setting_name, str):
                    raise ConfigTranslationError(
                        "LibreLane setting names must be strings"
                    )
                _put(result, setting_name.upper(), setting_value)
        elif key == "macros":
            if not isinstance(value, Mapping):
                raise ConfigTranslationError("'macros' must be a TOML table")
            _put(result, "MACROS", value)
        else:
            _put(result, key, value)
    return result


def load_config(path: Path) -> dict[str, Any]:
    """Load and translate one TOML configuration file."""

    try:
        with path.open("rb") as config_file:
            data = tomllib.load(config_file)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigTranslationError(f"{path}: {exc}") from exc

    translated = translate_config(data)
    try:
        json.dumps(translated, ensure_ascii=False)
    except (TypeError, ValueError) as exc:
        raise ConfigTranslationError(
            f"{path}: translated values are not JSON-compatible: {exc}"
        ) from exc
    return translated


def render_config(config: Mapping[str, Any]) -> str:
    """Render a LibreLane config using the repository's canonical JSON style."""

    return json.dumps(config, indent=4, ensure_ascii=False) + "\n"


def default_output(input_path: Path) -> Path:
    return input_path.with_suffix(".json")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "inputs",
        type=Path,
        nargs="+",
        help="One or more LibreLane TOML configuration files",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Output JSON path (only valid with one input)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify existing JSON files are up to date without writing",
    )
    args = parser.parse_args(argv)

    if args.output is not None and len(args.inputs) != 1:
        parser.error("--output may only be used with a single input file")

    inputs = [path.expanduser().resolve() for path in args.inputs]
    outputs = (
        [args.output.expanduser().resolve()]
        if args.output is not None
        else [default_output(path) for path in inputs]
    )

    failed = False
    for input_path, output_path in zip(inputs, outputs):
        try:
            rendered = render_config(load_config(input_path))
        except ConfigTranslationError as exc:
            print(f"error: {exc}", file=sys.stderr)
            failed = True
            continue

        if args.check:
            if not output_path.is_file():
                print(
                    f"error: missing generated JSON: {output_path}",
                    file=sys.stderr,
                )
                failed = True
                continue
            if output_path.read_text(encoding="utf8") != rendered:
                print(
                    f"error: {output_path} is stale; regenerate it from "
                    f"{input_path}",
                    file=sys.stderr,
                )
                failed = True
                continue
            print(f"OK {output_path}")
            continue

        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(rendered, encoding="utf8")
        print(f"Wrote {output_path} from {input_path}")

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
