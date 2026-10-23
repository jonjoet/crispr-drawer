"""Compare actual downloaded CSV/FASTA/provenance against the displayed end slots."""

import argparse
import csv
import hashlib
import io
import json
import zipfile
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("browser", type=Path)
args = parser.parse_args()
observations = json.loads((args.browser / "observations.json").read_text())
report = {}
for name, flags in (
    ("busy", observations["afterBusyFlags"]),
    ("trailing", observations["legitimateFlags"]),
):
    archive = args.browser / f"{name}-constructs.zip"
    expanded = args.browser / f"{name}-expanded"
    expanded.mkdir()
    with zipfile.ZipFile(archive) as source:
        assert set(source.namelist()) == {"constructs.csv", "constructs.fasta", "provenance.json"}
        for filename in source.namelist():
            (expanded / filename).write_bytes(source.read(filename))
        provenance = json.loads(source.read("provenance.json"))
        assert provenance["source_verified"] is False
        assert provenance["input_kind"] == "imported_selection_table"
        assert all(
            hashlib.sha256(source.read(filename)).hexdigest() == digest
            for filename, digest in provenance["outputs"].items()
        )
        rows = list(csv.DictReader(io.StringIO(source.read("constructs.csv").decode())))
        assert len(rows) == 1
        spacer = "ACGTCAGATCGTACGATCAGT"
        expected = (spacer if flags["leading"] else "") + "GATTACA"
        expected += spacer if flags["trailing"] else ""
        fasta = "".join(source.read("constructs.fasta").decode().splitlines()[1:])
        scaffold = provenance["scaffolds"][0]
        agrees = (
            rows[0]["sequence"] == fasta == expected
            and scaffold["leading_slot"] == flags["leading"]
            and scaffold["trailing_slot"] == flags["trailing"]
        )
        report[name] = {
            "archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
            "displayed": flags,
            "provenance_leading": scaffold["leading_slot"],
            "provenance_trailing": scaffold["trailing_slot"],
            "sequence": rows[0]["sequence"],
            "expected_from_display": expected,
            "agrees": agrees,
        }
(args.browser / "download-checks.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report, indent=2))
assert all(item["agrees"] for item in report.values())
