"""Validation for optional plain GFF3 annotation uploads."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

from crispr_drawer.errors import InputValidationError
from crispr_drawer.models import SequenceRecord


@dataclass(frozen=True, slots=True)
class Annotation:
    target_id: str
    start: int
    end: int
    feature_type: str
    strand: str
    label: str


def annotation_intervals(
    path: Path, sequences: tuple[SequenceRecord, ...], max_bytes: int, *, data: bytes | None = None
) -> tuple[Annotation, ...]:
    """Project validated GFF3 once from inclusive coordinates to half-open boundaries."""
    validate_gff3(path, sequences, max_bytes, data=data)
    features = []
    text = data.decode("utf-8") if data is not None else path.read_text(encoding="utf-8")
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        columns = line.split("\t")
        attributes = dict(part.split("=", 1) for part in columns[8].split(";") if "=" in part)
        label = unquote(attributes.get("Name") or attributes.get("ID") or columns[2])
        features.append(Annotation(columns[0], int(columns[3]) - 1, int(columns[4]),
                                   columns[2], columns[6], label))
    return tuple(features)


def gff3_sequence_ids(path: Path, max_bytes: int) -> tuple[str, ...]:
    """Return feature sequence IDs in first-seen order after basic input checks."""

    _validate_gff3_input(path, max_bytes)
    sequence_ids: list[str] = []
    seen: set[str] = set()
    try:
        with path.open("r", encoding="utf-8", newline=None) as handle:
            for line_number, raw_line in enumerate(handle, start=1):
                line = raw_line.rstrip("\r\n")
                if not line or line.startswith("#"):
                    continue
                columns = line.split("\t")
                if len(columns) != 9:
                    raise InputValidationError(f"GFF3 line {line_number} must have 9 columns")
                sequence_id = columns[0]
                if sequence_id not in seen:
                    seen.add(sequence_id)
                    sequence_ids.append(sequence_id)
    except UnicodeDecodeError as error:
        raise InputValidationError("GFF3 input must be UTF-8 text") from error
    if not sequence_ids:
        raise InputValidationError("GFF3 contains no feature rows")
    return tuple(sequence_ids)


def validate_gff3(
    path: Path, sequences: tuple[SequenceRecord, ...], max_bytes: int, *, data: bytes | None = None
) -> int:
    if data is None:
        _validate_gff3_input(path, max_bytes)
    elif len(data) > max_bytes:
        raise InputValidationError(f"GFF3 exceeds configured maximum of {max_bytes} bytes")

    lengths = {record.id: record.length for record in sequences}
    circular = {record.id for record in sequences if record.circular is True}
    wrapped: list[tuple[int, str]] = []
    saw_version = False
    feature_count = 0
    try:
        with (
            io.StringIO(data.decode("utf-8"), newline=None)
            if data is not None
            else path.open("r", encoding="utf-8", newline=None)
        ) as handle:
            for line_number, raw_line in enumerate(handle, start=1):
                line = raw_line.rstrip("\r\n")
                if not line or line.startswith("#"):
                    if line == "##gff-version 3":
                        saw_version = True
                    if line == "##FASTA":
                        raise InputValidationError(
                            "embedded FASTA in GFF3 is unsupported; supply plain GFF3"
                        )
                    continue
                columns = line.split("\t")
                if len(columns) != 9:
                    raise InputValidationError(f"GFF3 line {line_number} must have 9 columns")
                sequence_id = columns[0]
                if sequence_id not in lengths:
                    raise InputValidationError(
                        f"GFF3 sequence ID {sequence_id!r} is absent from the uploaded FASTA"
                    )
                try:
                    start = int(columns[3])
                    end = int(columns[4])
                except ValueError as error:
                    raise InputValidationError(
                        f"GFF3 line {line_number} has non-integer coordinates"
                    ) from error
                length = lengths[sequence_id]
                if start < 1 or start > length or end < start or end - start + 1 > length:
                    raise InputValidationError(
                        f"GFF3 line {line_number} coordinates fall outside {sequence_id}"
                    )
                # Only whole-sequence landmarks may declare the sequence's topology.
                if start == 1 and end == length and "Is_circular=true" in columns[8].split(";"):
                    circular.add(sequence_id)
                if end > length:
                    wrapped.append((line_number, sequence_id))
                feature_count += 1
    except UnicodeDecodeError as error:
        raise InputValidationError("GFF3 input must be UTF-8 text") from error
    if not saw_version:
        raise InputValidationError("GFF3 must declare ##gff-version 3")
    if feature_count == 0:
        raise InputValidationError("GFF3 contains no feature rows")
    # Landmarks need not precede their features in the input.
    for line_number, sequence_id in wrapped:
        if sequence_id not in circular:
            raise InputValidationError(
                f"GFF3 line {line_number} coordinates fall outside {sequence_id}; "
                "origin-spanning features require an explicitly circular sequence"
            )
    return feature_count


def _validate_gff3_input(path: Path, max_bytes: int) -> None:
    if path.suffix.lower() in {".gb", ".gbk", ".genbank"}:
        raise InputValidationError("GenBank input is unsupported; supply plain GFF3")
    if path.is_symlink() or not path.is_file():
        raise InputValidationError(f"GFF3 input is not a regular file: {path}")
    if path.stat().st_size > max_bytes:
        raise InputValidationError(f"GFF3 exceeds configured maximum of {max_bytes} bytes")
    _reject_genbank_signature(path)


def _reject_genbank_signature(path: Path) -> None:
    with path.open("rb") as handle:
        prefix = handle.read(4096)
    for line in prefix.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if re.match(rb"LOCUS\s", stripped):
            raise InputValidationError("GenBank input is unsupported; supply plain GFF3")
        break
