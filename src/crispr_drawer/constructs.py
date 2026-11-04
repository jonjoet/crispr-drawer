"""Ordered FASTA scaffolds and spacer-only assembly, one target per construct."""

from __future__ import annotations

import csv
import hashlib
import io
from dataclasses import dataclass
from pathlib import Path

from crispr_drawer.config import StorageConfig
from crispr_drawer.errors import InputValidationError
from crispr_drawer.fasta import FASTA_LINE_BASES
from crispr_drawer.guide_results import validate_dna
from crispr_drawer.guides import _TARGET_ID
from crispr_drawer.models import validate_genome_id
from crispr_drawer.restriction import (
    MAX_RESTRICTION_HITS,
    restriction_hits,
    screening_provenance,
    validate_enzymes,
)
from crispr_drawer.selection_exports import SelectionTable, _validate_import_rows, publish_export
from crispr_drawer.selections import refuse_symlinks
from crispr_drawer.serialization import JsonValue, TsvScalar, stable_tsv_bytes


@dataclass(frozen=True, slots=True)
class Scaffold:
    scaffold_id: str
    input_sha256: str
    fragments: tuple[tuple[str, str], ...]
    leading_slot: bool = False
    trailing_slot: bool = False

    @property
    def slot_count(self) -> int:
        return len(self.fragments) - 1 + self.leading_slot + self.trailing_slot


def read_scaffold(
    path: Path,
    scaffold_id: str,
    *,
    leading_slot: bool = False,
    trailing_slot: bool = False,
    max_input_bytes: int = 2_000_000,
    max_fragments: int = 1000,
) -> Scaffold:
    validate_genome_id(scaffold_id)
    if type(leading_slot) is not bool or type(trailing_slot) is not bool:
        raise InputValidationError("scaffold end-slot options must be boolean")
    refuse_symlinks(path)
    if not path.is_file() or path.stat().st_size > max_input_bytes:
        raise InputValidationError("scaffold must be a regular FASTA within the size limit")
    try:
        data = path.read_bytes()
        lines = data.decode("utf-8").splitlines()
    except (OSError, UnicodeError) as error:
        raise InputValidationError("scaffold FASTA must be readable UTF-8") from error
    records: list[tuple[str, str]] = []
    current_id: str | None = None
    chunks: list[str] = []
    seen: set[str] = set()

    def flush() -> None:
        if current_id is None:
            return
        sequence = "".join(chunks)
        if not sequence:
            raise InputValidationError("empty scaffold fragment; use leading/trailing slot options")
        validate_dna(sequence)
        records.append((current_id, sequence))

    for line in lines:
        line = line.strip()
        if not line:
            continue
        if line.startswith(">"):
            flush()
            parts = line[1:].split(maxsplit=1)
            if not parts or not _TARGET_ID.fullmatch(parts[0]) or parts[0] in seen:
                raise InputValidationError("scaffold fragment IDs must be safe and unique")
            current_id = parts[0]
            seen.add(current_id)
            if len(seen) > max_fragments:
                raise InputValidationError("scaffold exceeds fragment limit")
            chunks = []
        elif current_id is None:
            raise InputValidationError("scaffold sequence occurs before first FASTA header")
        else:
            chunks.append("".join(line.split()).upper())
    flush()
    if not records:
        raise InputValidationError("scaffold FASTA contains no fragments")
    return Scaffold(
        scaffold_id, hashlib.sha256(data).hexdigest(), tuple(records), leading_slot, trailing_slot
    )


def assemble_constructs(
    table: SelectionTable,
    scaffolds: tuple[Scaffold, ...],
    destination: Path,
    storage: StorageConfig,
    *,
    restriction_enzymes: tuple[str, ...] = (),
) -> Path:
    restriction_enzymes = validate_enzymes(restriction_enzymes)
    cap = _validate_import_rows(table.rows)
    if cap != table.max_guides_per_target:
        raise InputValidationError("selection table cap disagrees with its rows")
    if not scaffolds or len({s.scaffold_id for s in scaffolds}) != len(scaffolds):
        raise InputValidationError("provide one or more uniquely named scaffolds")
    groups: dict[str, list[dict[str, str]]] = {}
    for row in sorted(table.rows, key=lambda r: (int(r["target_order"]), int(r["guide_order"]))):
        groups.setdefault(row["target_id"], []).append(row)
    failures = [
        f"target {target}: {len(rows)}/{cap} guides"
        for target, rows in groups.items()
        if len(rows) != cap
    ]
    for scaffold in scaffolds:
        validate_genome_id(scaffold.scaffold_id)
        if (
            not scaffold.fragments
            or type(scaffold.leading_slot) is not bool
            or type(scaffold.trailing_slot) is not bool
        ):
            raise InputValidationError("invalid scaffold fragments/end-slot options")
        fragment_ids = [fragment_id for fragment_id, _ in scaffold.fragments]
        if len(set(fragment_ids)) != len(fragment_ids) or any(
            not _TARGET_ID.fullmatch(fragment_id) for fragment_id in fragment_ids
        ):
            raise InputValidationError("scaffold fragment IDs must be safe and unique")
        for _, sequence in scaffold.fragments:
            validate_dna(sequence)
        if scaffold.slot_count != cap:
            failures.append(f"scaffold {scaffold.scaffold_id}: {scaffold.slot_count}/{cap} slots")
    if failures:
        raise InputValidationError("incomplete assembly: " + "; ".join(failures))
    csv_output = io.StringIO(newline="")
    writer = csv.writer(csv_output, lineterminator="\n")
    writer.writerow(("construct_id", "target_id", "scaffold_id", "guide_ids", "length", "sequence"))
    fasta = []
    assignments: list[JsonValue] = []
    site_rows: list[dict[str, TsvScalar]] = []
    flagged_constructs: set[str] = set()
    for target_id, rows in groups.items():
        for scaffold in scaffolds:
            construct_id = f"construct-{len(assignments) + 1:06d}"
            spacers = iter(row["spacer_sequence"] for row in rows)
            pieces = [next(spacers)] if scaffold.leading_slot else []
            for index, (_, fragment) in enumerate(scaffold.fragments):
                pieces.append(fragment)
                if index < len(scaffold.fragments) - 1 or scaffold.trailing_slot:
                    pieces.append(next(spacers))
            sequence = "".join(pieces)
            if restriction_enzymes:
                sequences = [("construct", "", sequence)] + [
                    ("spacer", row["guide_id"], row["spacer_sequence"]) for row in rows
                ]
                for scope, guide_id, dna in sequences:
                    for hit in restriction_hits(
                        dna, restriction_enzymes, max_hits=MAX_RESTRICTION_HITS - len(site_rows)
                    ):
                        if scope == "construct":
                            flagged_constructs.add(construct_id)
                        site_rows.append({
                            "sequence_kind": scope,
                            "construct_id": construct_id,
                            "target_id": target_id,
                            "scaffold_id": scaffold.scaffold_id,
                            "guide_id": guide_id,
                            "enzyme": hit.enzyme,
                            "start_0": hit.start,
                            "end_0": hit.end,
                            "strand": hit.strand,
                            "recognition_motif": hit.recognition_motif,
                            "matched_sequence": hit.matched_sequence,
                            "certainty": hit.certainty,
                        })
            guide_ids = [row["guide_id"] for row in rows]
            writer.writerow(
                (
                    construct_id,
                    target_id,
                    scaffold.scaffold_id,
                    ";".join(guide_ids),
                    len(sequence),
                    sequence,
                )
            )
            fasta.append(f">{construct_id} target={target_id} scaffold={scaffold.scaffold_id}")
            fasta.extend(
                sequence[start : start + FASTA_LINE_BASES]
                for start in range(0, len(sequence), FASTA_LINE_BASES)
            )
            assignments.append(
                {
                    "construct_id": construct_id,
                    "target_id": target_id,
                    "scaffold_id": scaffold.scaffold_id,
                    "slots": [
                        {
                            "slot": index,
                            "guide_id": row["guide_id"],
                            "spacer_sequence": row["spacer_sequence"],
                        }
                        for index, row in enumerate(rows, start=1)
                    ],
                }
            )
    provenance = dict(table.provenance)
    provenance.update(
        {
            "assembly_schema": "crispr-drawer/constructs/v1",
            "max_guides_per_target": cap,
            "guide_parameters": {
                "enzyme": table.rows[0]["enzyme"],
                "pam_pattern": table.rows[0]["pam_pattern"],
                "guide_length": int(table.rows[0]["guide_length"]),
                "pam_position": "prefix" if table.rows[0]["enzyme"] == "cpf1" else "suffix",
            },
            "normalization": (
                "FASTA whitespace removed; uppercase DNA IUPAC; input hashes are exact bytes"
            ),
            "insert_rule": (
                "profile-derived spacer only, already guide oriented; no further reverse complement"
            ),
            "scaffolds": [
                {
                    "scaffold_id": s.scaffold_id,
                    "input_sha256": s.input_sha256,
                    "leading_slot": s.leading_slot,
                    "trailing_slot": s.trailing_slot,
                    "effective_slot_count": s.slot_count,
                    "fragments": [
                        {"id": name, "sequence": sequence} for name, sequence in s.fragments
                    ],
                }
                for s in scaffolds
            ],
            "constructs": assignments,
        }
    )
    files = {
        "constructs.csv": csv_output.getvalue().encode(),
        "constructs.fasta": ("\n".join(fasta) + "\n").encode(),
    }
    if restriction_enzymes:
        screening = screening_provenance(restriction_enzymes)
        screening["report"] = "restriction-sites.tsv"
        screening["coordinates"] = (
            "zero-based half-open on the full forward construct for construct rows; "
            "on the guide-oriented spacer for spacer rows; reverse hits use the same coordinates"
        )
        screening["summary"] = (
            f"Restriction screening: {len(flagged_constructs)}/{len(assignments)} constructs "
            f"flagged; {sum(r['sequence_kind'] == 'construct' for r in site_rows)} construct "
            f"sites; {sum(r['sequence_kind'] == 'spacer' for r in site_rows)} "
            "spacer hits across constructs; "
            f"{sum(r['certainty'] == 'possible' for r in site_rows)} possible hits. "
            "All constructs retained. See restriction-sites.tsv."
        )
        provenance["restriction_screening"] = screening
        files["restriction-sites.tsv"] = stable_tsv_bytes((
            "sequence_kind", "construct_id", "target_id", "scaffold_id", "guide_id", "enzyme",
            "start_0", "end_0", "strand", "recognition_motif", "matched_sequence", "certainty",
        ), site_rows)
    return publish_export(destination, files, provenance, storage)
