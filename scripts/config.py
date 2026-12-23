import os
import re
import tomllib

from pathlib import Path


FRAMEWORK_ROOT = Path(__file__).resolve().parents[1]

PROJECT_ROOT = Path(
    os.environ.get("EDU14_PROJECT_ROOT", str(Path.cwd()))
).expanduser().resolve()

# Backward compatibility with existing scripts.
ROOT = PROJECT_ROOT

CONFIG_PATH = PROJECT_ROOT / "config/project.toml"

EXPERIMENT = os.environ.get("EDU14_EXPERIMENT", "baseline")

if not re.fullmatch(r"[A-Za-z0-9_-]+", EXPERIMENT):
    raise ValueError(f"Invalid experiment name: {EXPERIMENT}")


def load_config():
    if not CONFIG_PATH.is_file():
        raise FileNotFoundError(
            f"Project configuration not found: {CONFIG_PATH}"
        )

    with CONFIG_PATH.open("rb") as f:
        return tomllib.load(f)


def design_name(config):
    return config["design"]["name"]


def top_module(config):
    return config["design"]["top"]


def rtl_paths(config):
    files = config["design"]["rtl"]

    if isinstance(files, str):
        files = [files]

    return [project_path(file) for file in files]


def project_path(path):
    path = Path(path).expanduser()

    if not path.is_absolute():
        path = PROJECT_ROOT / path

    return path.resolve()


def experiment_dir(name=None):
    name = EXPERIMENT if name is None else name

    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise ValueError(f"Invalid experiment name: {name}")

    return PROJECT_ROOT / "experiments" / name


def stage_dir(stage):
    directory = experiment_dir() / stage
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def pdk_root(config):
    return project_path(config["pdk"]["root"])


def scl_root(config):
    return (
        pdk_root(config)
        / "libs.ref"
        / config["pdk"]["library"]
    )


def liberty_path(config):
    library = config["pdk"]["library"]
    corner = config["pdk"]["corner"]

    directory = scl_root(config) / "lib"
    preferred = directory / f"{library}__{corner}.lib"

    if preferred.is_file():
        return preferred

    candidates = sorted(directory.glob("*.lib"))

    if len(candidates) == 1:
        print(f"WARNING: Using fallback Liberty: {candidates[0]}")
        return candidates[0]

    raise RuntimeError(
        f"Unable to select Liberty file: {directory}"
    )


def tech_lef_path(config):
    return (
        pdk_root(config)
        / "libs.tech/openroad/edu14_tech.lef"
    )


def cell_lef_path(config):
    library = config["pdk"]["library"]
    return scl_root(config) / "lef" / f"{library}.lef"


def cell_verilog_path(config):
    library = config["pdk"]["library"]
    return scl_root(config) / "verilog" / f"{library}.v"


def cell_blackbox_path(config):
    library = config["pdk"]["library"]

    return (
        scl_root(config)
        / "verilog"
        / f"{library}__blackbox.v"
    )
