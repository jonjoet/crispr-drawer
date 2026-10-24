"""Verify site exports against source rows and literal scaffold/spacer assembly."""

import argparse
import csv
import hashlib
import io
import json
import zipfile
from pathlib import Path

from crispr_drawer.guide_exports import validate_guide_result_tree
from crispr_drawer.homarm import validate_homarm_result_tree

parser = argparse.ArgumentParser()
parser.add_argument("downloads", type=Path)
parser.add_argument("results", type=Path)
args = parser.parse_args()
site = json.loads((args.downloads / "site.json").read_text())
saved = site["saved"]
result_id = site["result_id"]
result = args.results / result_id
digest = hashlib.sha256((result / "run_metadata.json").read_bytes()).hexdigest()
source = list(csv.DictReader((result / "guides.tsv").open(), delimiter="\t"))
chosen = set(site["ids"])
rows = [r for r in source if f"{r['target_id']}/{r['rank']}" in chosen]
ids = [f"{r['target_id']}/{r['rank']}" for r in rows]
assert len(ids) == len(chosen) == 6
report = {"result_id": result_id, "run_metadata_sha256": digest, "ids": ids, "archives": {}}
for archive in sorted(args.downloads.glob("*.zip")):
    with zipfile.ZipFile(archive) as z:
        if archive.name in ("guide-result.zip", "homarm.zip"):
            directory = (
                result
                if archive.name == "guide-result.zip"
                else next(
                    p
                    for p in args.results.iterdir()
                    if p.name == result_id.replace("guides", "homarm")
                )
            )
            validator = (
                validate_guide_result_tree if directory == result else validate_homarm_result_tree
            )
            validator(directory)
            # Downloaded archive contains exactly the published archive's byte inventory.
            published = next(directory.glob("*.zip"))
            with zipfile.ZipFile(published) as expected:
                assert sorted(z.namelist()) == sorted(expected.namelist())
                assert all(z.read(n) == expected.read(n) for n in expected.namelist())
            report["archives"][archive.name] = {
                "inventory": sorted(z.namelist()),
                "validated": True,
            }
            continue
        p = json.loads(z.read("provenance.json"))
        assert p["input_kind"] == "saved_selection"
        assert p["selection"]["guide_ids"] == ids
        assert p["selection"]["result_id"] == result_id
        assert p["selection"]["run_metadata_sha256"] == digest
        assert p["selection"]["selection_id"] == saved["selection_id"]
        assert p["selection_record_sha256"] == saved["checksum"]
        assert set(z.namelist()) == set(p["outputs"]) | {"provenance.json"}
        for name, expected_digest in p["outputs"].items():
            assert hashlib.sha256(z.read(name)).hexdigest() == expected_digest
        if archive.name.startswith("selection-"):
            actual = list(
                csv.DictReader(io.StringIO(z.read("selected-guides.tsv").decode()), delimiter="\t")
            )
            layout = archive.stem.removeprefix("selection-")
            assert p["layout"] == layout
            if layout == "original":
                assert actual == rows
            else:
                flattened = (
                    actual
                    if layout == "long"
                    else [
                        {
                            **{k: v for k, v in r.items() if not k.startswith("guide_")},
                            **{
                                k.removeprefix(f"guide_{i}_"): v
                                for k, v in r.items()
                                if k.startswith(f"guide_{i}_")
                            },
                        }
                        for r in actual
                        for i in range(1, int(r["selected_count"]) + 1)
                    ]
                )
                assert [r["guide_id"] for r in flattened] == ids
                for row, original in zip(flattened, rows, strict=True):
                    assert row["target_sequence"] == original["target_sequence"]
                    assert row["spacer_sequence"] == original["target_sequence"][4:]
                    assert row["pam_sequence"] == original["target_sequence"][:4]
                    for key in ("target_id", "rank", "strand", "target_start_0", "target_end_0"):
                        assert row[key] == original[key]
                    assert row["run_metadata_sha256"] == digest
        else:
            actual = list(csv.DictReader(io.StringIO(z.read("constructs.csv").decode())))
            fasta = {}
            for line in z.read("constructs.fasta").decode().splitlines():
                if line.startswith(">"):
                    key = line[1:].split()[0]
                    fasta[key] = ""
                else:
                    fasta[key] += line
            assert len(actual) == len(fasta) == 2
            for row in actual:
                target_rows = [r for r in rows if r["target_id"] == row["target_id"]]
                a, b, c = [r["target_sequence"][4:] for r in target_rows]
                expected = "AAA" + a + "CCC" + b + "GGG" + c + "TTT"
                assert row["guide_ids"].split(";") == [
                    f"{r['target_id']}/{r['rank']}" for r in target_rows
                ]
                assert row["sequence"] == fasta[row["construct_id"]] == expected
                assert int(row["length"]) == len(expected)
        report["archives"][archive.name] = {
            "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
            "outputs": p["outputs"],
        }
print(json.dumps(report, indent=2))
