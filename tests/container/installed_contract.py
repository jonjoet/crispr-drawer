"""Assert the image's entire Python 3 distribution set equals its frozen locks."""

import argparse
import json
import re
import tomllib
from importlib import metadata
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("output", type=Path)
parser.add_argument("--dev", action="store_true")
parser.add_argument("--pip-version", required=True)
args = parser.parse_args()
assert (args.output / "RUN.txt").is_file(), "Write RUN.txt first"


def normalize(name):
    return re.sub(r"[-_.]+", "-", name).lower()


expected = {}
for lock in ["requirements-runtime.txt"] + (["requirements-dev.txt"] if args.dev else []):
    for line in Path(lock).read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        name, version = line.split("==")
        name = normalize(name)
        assert name not in expected or expected[name] == version, (name, version)
        expected[name] = version
expected["crispr-drawer"] = tomllib.loads(Path("pyproject.toml").read_text())["project"]["version"]
expected["pip"] = args.pip_version
installed = {}
for distribution in metadata.distributions():
    name = normalize(distribution.metadata["Name"])
    assert name not in installed, f"duplicate installed distribution: {name}"
    installed[name] = distribution.version
diff = {
    "unexpected": {k: installed[k] for k in installed.keys() - expected.keys()},
    "missing": {k: expected[k] for k in expected.keys() - installed.keys()},
    "version_mismatch": {
        k: {"expected": expected[k], "installed": installed[k]}
        for k in installed.keys() & expected.keys()
        if installed[k] != expected[k]
    },
}
for name, value in [("expected", expected), ("installed", installed), ("diff", diff)]:
    (args.output / (name + ".json")).write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
assert not any(diff.values()), diff
print(f"Exact installed set: {len(installed)} names and versions match")
