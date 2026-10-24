#!/usr/bin/env python3
"""Preserve a dirty checkout's exact build inputs beside an existing RUN.txt."""

import argparse
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("run", type=Path)
parser.add_argument("label")
args = parser.parse_args()
assert (args.run / "RUN.txt").is_file(), "Write RUN.txt first"
destination = args.run / args.label
destination.mkdir(exist_ok=False)
files = set()
for options in (["--cached"], ["--others", "--exclude-standard"]):
    files.update(
        subprocess.check_output(["git", "ls-files", "-z", *options], text=True).split("\0")
    )
hashes = {}
for name in sorted(files - {""}):
    source = Path(name)
    if source.is_file():
        target = destination / source
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        hashes[name] = hashlib.sha256(target.read_bytes()).hexdigest()
metadata = {
    "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
    "status": subprocess.check_output(["git", "status", "--porcelain"], text=True),
    "files": hashes,
}
(args.run / (args.label + "-hashes.json")).write_text(json.dumps(metadata, indent=2) + "\n")
(args.run / (args.label + ".diff")).write_bytes(
    subprocess.check_output(["git", "diff", "--binary"])
)
(args.run / (args.label + "-untracked.txt")).write_bytes(
    subprocess.check_output(["git", "ls-files", "--others", "--exclude-standard"])
)
print(json.dumps({"snapshot": str(destination.resolve()), "files": len(hashes)}))
