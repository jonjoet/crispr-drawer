"""Independently check downloaded bytes, source order, hand-built constructs and provenance."""

import argparse
import csv
import hashlib
import io
import json
import zipfile
from pathlib import Path

from crispr_drawer.guide_results import load_guide_result
from crispr_drawer.selection_exports import import_selection_table

parser = argparse.ArgumentParser()
parser.add_argument("downloads", type=Path)
parser.add_argument("result", type=Path)
args = parser.parse_args()
result = load_guide_result(args.result)
chosen = {"CGL_RS14600/1", "CGL_RS14600/4", "CGL_RS03670/2", "CGL_RS03670/185"}
ids = [g.guide_id for g in result.guides if g.guide_id in chosen]
report = {"ids_in_source_order": ids, "archives": {}}
for archive in sorted(args.downloads.glob("*.zip")):
    with zipfile.ZipFile(archive) as source:
        provenance = json.loads(source.read("provenance.json"))
        for name, digest in provenance["outputs"].items():
            assert hashlib.sha256(source.read(name)).hexdigest() == digest
        if archive.name.startswith("selection-"):
            assert set(source.namelist()) == {"selected-guides.tsv", "provenance.json"}
            table_path = args.downloads / archive.name.replace(".zip", ".tsv")
            table_path.write_bytes(source.read("selected-guides.tsv"))
            if "original" in archive.name:
                rows = list(csv.DictReader(io.StringIO(table_path.read_text()), delimiter="\t"))
                assert [f"{r['target_id']}/{r['rank']}" for r in rows] == ids
                raw = {g.guide_id: g.fields for g in result.guides}
                assert all(r == raw[guide_id] for r, guide_id in zip(rows, ids, strict=True))
            else:
                table = import_selection_table(table_path)
                assert [r["guide_id"] for r in table.rows] == ids
            assert provenance["selection"]["guide_ids"] == ids
            assert provenance["input_kind"] == "saved_selection"
        else:
            assert set(source.namelist()) == {
                "constructs.csv",
                "constructs.fasta",
                "provenance.json",
            }
            rows = list(csv.DictReader(io.StringIO(source.read("constructs.csv").decode())))
            sequences = {}
            for line in source.read("constructs.fasta").decode().splitlines():
                if line.startswith(">"):
                    key = line[1:].split()[0]
                    sequences[key] = ""
                else:
                    sequences[key] += line
            assert len(rows) == len(sequences) == 4
            for row in rows:
                target_ids = [g for g in ids if g.startswith(row["target_id"] + "/")]
                spacers = [
                    next(g.geometry.spacer_sequence for g in result.guides if g.guide_id == key)
                    for key in target_ids
                ]
                expected = (
                    "AC" + spacers[0] + "TTA" + spacers[1] + "GG"
                    if row["scaffold_id"] == "scaffold-1"
                    else spacers[0] + "CCAA" + spacers[1]
                )
                assert row["guide_ids"].split(";") == target_ids
                assert row["sequence"] == sequences[row["construct_id"]] == expected
                assert int(row["length"]) == len(expected)
            assert provenance["input_kind"] == "saved_selection"
        report["archives"][archive.name] = {
            "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
            "outputs": provenance["outputs"],
        }
print(json.dumps(report, indent=2))
