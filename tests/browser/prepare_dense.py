"""Sealed synthetic performance fixture; no scorer or scientific engine is run."""

import argparse
from pathlib import Path

from test_guide_exports import _genome

from crispr_drawer.guide_exports import _build_bundle, _write_target_reference
from crispr_drawer.guides import (
    GuideParameters,
    GuideRow,
    GuideRun,
    TargetGuideResult,
    TargetRecord,
    _combined_table_bytes,
)

parser = argparse.ArgumentParser()
parser.add_argument("work", type=Path)
parser.add_argument("results", type=Path)
args = parser.parse_args()
args.work.mkdir(parents=True, exist_ok=False)
parameters = GuideParameters.defaults("cpf1")
sequence = ("TTTAGCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATC" * 800)[:40000]
rows = []
for start in (i for i in range(len(sequence) - 25) if sequence[i : i + 4] == "TTTA"):
    # Several alternatives at each valid interval stress dense same-lane packing and identity.
    for repeat in range(4):
        rows.append(
            GuideRow(
                "dense",
                len(rows) + 1,
                sequence[start : start + 25],
                f"dense:{start + 1}",
                start,
                start + 25,
                "+",
                48.0,
                "0",
                None if repeat == 0 else 0.0,
                "0",
                "1",
                "2",
                "3",
            )
        )
raw = args.work / "raw" / "dense"
raw.mkdir(parents=True)
(raw / "stderr.log").write_text("synthetic performance fixture; no engine execution\n")
source = args.work / "targets.fasta"
records = _write_target_reference(
    source, [TargetRecord("dense", "Synthetic browser performance fixture", sequence)]
)
combined = args.work / "combined.tsv"
combined.write_bytes(_combined_table_bytes(rows, parameters.score_label))
target = TargetGuideResult("dense", "succeeded", tuple(rows), None, None, None, raw)
run = GuideRun(args.work, tuple(rows), (target,), combined, args.work / "unused")
annotation = args.work / "annotation.gff3"
annotation.write_text(
    "##gff-version 3\ndense\tx\tgene\t1\t100\t.\t+\t.\t"
    "ID=unsafe;Name=%3Cimg%20src=x%20onerror=window.annotationExecuted%3Dtrue%3E\n"
    "dense\tx\tCDS\t50\t120\t.\t-\t.\tID=overlap\n"
)
args.results.mkdir(parents=True, exist_ok=True)
_build_bundle(
    bundle=args.results / "synthetic-dense",
    result_id="synthetic-dense",
    created_at="2026-10-23T00:00:00Z",
    source_targets=source,
    source_target_bytes=source.read_bytes(),
    prepared_targets=source,
    sequence_records=records,
    aliases={},
    annotation_path=annotation,
    annotation_bytes=annotation.read_bytes(),
    annotation_features=2,
    genome=_genome(args.work),
    parameters=parameters,
    run=run,
)
print(f"{len(rows)} guides, {len(sequence)} bases")
