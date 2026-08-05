"""Strict DNA FASTA normalization and FAI creation."""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from crispr_drawer.errors import InputValidationError
from crispr_drawer.models import SequenceRecord

_SEQUENCE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]*\Z")
_DNA_IUPAC = frozenset("ACGTRYSWKMBDHVN")
FASTA_LINE_BASES = 60


@dataclass(frozen=True, slots=True)
class GenomeLimits:
    max_records: int = 10_000
    max_total_bases: int = 50_000_000
    max_input_bytes: int = 100_000_000

    def validate(self) -> None:
        if min(self.max_records, self.max_total_bases, self.max_input_bytes) <= 0:
            raise InputValidationError("all genome limits must be positive")


def normalize_fasta(
    source: Path, destination: Path, limits: GenomeLimits
) -> tuple[SequenceRecord, ...]:
    limits.validate()
    _validate_regular_input(source, limits.max_input_bytes)
    destination.parent.mkdir(parents=True, exist_ok=True)

    seen: set[str] = set()
    records: list[SequenceRecord] = []
    current_id: str | None = None
    current_description = ""
    sequence_chunks: list[str] = []
    total_bases = 0

    def flush(output: TextIO) -> None:
        nonlocal total_bases
        if current_id is None:
            return
        sequence = "".join(sequence_chunks)
        if not sequence:
            raise InputValidationError(f"FASTA record {current_id!r} has no sequence")
        invalid = sorted(set(sequence) - _DNA_IUPAC)
        if invalid:
            raise InputValidationError(
                f"FASTA record {current_id!r} contains non-IUPAC DNA symbols: {''.join(invalid)}"
            )
        total_bases += len(sequence)
        if total_bases > limits.max_total_bases:
            raise InputValidationError(
                f"genome exceeds configured maximum of {limits.max_total_bases} bases"
            )
        output.write(f">{current_id}")
        if current_description:
            output.write(f" {current_description}")
        output.write("\n")
        for start in range(0, len(sequence), FASTA_LINE_BASES):
            output.write(sequence[start : start + FASTA_LINE_BASES] + "\n")
        records.append(
            SequenceRecord(
                id=current_id,
                description=current_description,
                length=len(sequence),
                sha256=hashlib.sha256(sequence.encode("ascii")).hexdigest(),
            )
        )

    try:
        with (
            source.open("r", encoding="utf-8", newline=None) as input_handle,
            destination.open("w", encoding="utf-8", newline="\n") as output_handle,
        ):
            for line_number, raw_line in enumerate(input_handle, start=1):
                line = raw_line.strip()
                if not line:
                    continue
                if line.startswith(">"):
                    flush(output_handle)
                    header = line[1:].strip()
                    if not header:
                        raise InputValidationError(f"empty FASTA header at line {line_number}")
                    parts = header.split(maxsplit=1)
                    candidate_id = parts[0]
                    if not _SEQUENCE_ID.fullmatch(candidate_id):
                        raise InputValidationError(f"unsafe FASTA ID: {candidate_id!r}")
                    if candidate_id in seen:
                        raise InputValidationError(f"duplicate FASTA ID: {candidate_id}")
                    seen.add(candidate_id)
                    if len(seen) > limits.max_records:
                        raise InputValidationError(
                            f"genome exceeds configured maximum of {limits.max_records} records"
                        )
                    current_id = candidate_id
                    current_description = parts[1] if len(parts) == 2 else ""
                    sequence_chunks = []
                    continue
                if current_id is None:
                    raise InputValidationError(
                        f"FASTA sequence occurs before the first header at line {line_number}"
                    )
                sequence_chunks.append(line.upper())
            flush(output_handle)
    except UnicodeDecodeError as error:
        raise InputValidationError("FASTA input must be UTF-8 text") from error

    if not records:
        raise InputValidationError("FASTA input contains no records")
    return tuple(records)


def write_fai(
    normalized_fasta: Path, destination: Path, records: tuple[SequenceRecord, ...]
) -> None:
    offset = 0
    lines: list[str] = []
    for record in records:
        header = f">{record.id}"
        if record.description:
            header += f" {record.description}"
        offset += len((header + "\n").encode("utf-8"))
        line_bases = min(FASTA_LINE_BASES, record.length)
        lines.append(f"{record.id}\t{record.length}\t{offset}\t{line_bases}\t{line_bases + 1}\n")
        offset += record.length + math.ceil(record.length / FASTA_LINE_BASES)
    destination.write_text("".join(lines), encoding="utf-8", newline="\n")
    if offset != normalized_fasta.stat().st_size:
        raise InputValidationError("generated FAI offsets do not match normalized FASTA bytes")


def _validate_regular_input(path: Path, max_bytes: int) -> None:
    if path.suffix.lower() in {".gb", ".gbk", ".genbank"}:
        raise InputValidationError("GenBank input is unsupported; supply FASTA and optional GFF3")
    if path.is_symlink() or not path.is_file():
        raise InputValidationError(f"input is not a regular file: {path}")
    if path.stat().st_size > max_bytes:
        raise InputValidationError(f"input exceeds configured maximum of {max_bytes} bytes")
    _reject_genbank_signature(path)


def _reject_genbank_signature(path: Path) -> None:
    with path.open("rb") as handle:
        prefix = handle.read(4096)
    for line in prefix.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if re.match(rb"LOCUS\s", stripped):
            raise InputValidationError(
                "GenBank input is unsupported; supply FASTA and optional GFF3"
            )
        break
