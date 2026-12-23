import tomllib

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def load_config():
    path = ROOT / "config/project.toml"

    with path.open("rb") as f:
        return tomllib.load(f)


def pdk_root(config):
    return Path(
        config["pdk"]["root"]
    ).expanduser().resolve()


def liberty_path(config):
    library = config["pdk"]["library"]
    corner = config["pdk"]["corner"]

    directory = (
        pdk_root(config)
        / "libs.ref"
        / library
        / "lib"
    )

    preferred = directory / f"{library}__{corner}.lib"

    if preferred.is_file():
        return preferred

    candidates = sorted(directory.glob("*.lib"))

    if len(candidates) == 1:
        return candidates[0]

    raise RuntimeError(
        f"Unable to select Liberty file: {directory}"
    )
