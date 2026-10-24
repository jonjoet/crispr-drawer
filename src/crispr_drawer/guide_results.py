"""Read immutable guide results without rerunning or modifying the engine output."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from crispr_drawer.errors import InputValidationError, ManifestValidationError
from crispr_drawer.files import read_regular_bytes
from crispr_drawer.gff import Annotation, annotation_intervals
from crispr_drawer.guide_exports import (
    GUIDE_RUN_SCHEMA,
    _validate_metadata_payload,
    _validate_result_id,
)
from crispr_drawer.guides import (
    _TARGET_ID,
    GuideLimits,
    GuideParameters,
    GuideRow,
    pam_is_iupac_subset,
    read_target_fasta,
)
from crispr_drawer.models import (
    ArtifactRecord,
    SequenceRecord,
    _array,
    _integer,
    _object,
    _optional_string,
    _string,
    validate_utc_timestamp,
)
from crispr_drawer.serialization import canonical_json_bytes

_COMPLEMENT = str.maketrans("ACGTRYSWKMBDHVN", "TGCAYRSWMKVHDBN")
_MISMATCH_COUNT = re.compile(r"(?:>=)?[0-9]+\Z")
CUT_UNAVAILABLE = (
    "The exposed KIM_2018/DOENCH_2016 execution paths do not define cleavage coordinates; "
    "cutcoords.json contains guide display intervals, not cuts."
)


def reverse_complement(sequence: str) -> str:
    return sequence.translate(_COMPLEMENT)[::-1]


def table_fields(score_label: str) -> tuple[str, ...]:
    return (
        "target_id",
        "rank",
        "target_sequence",
        "target_location",
        "target_start_0",
        "target_end_0",
        "strand",
        "gc_percent",
        "self_complementarity",
        score_label,
        "off_targets_mm0",
        "off_targets_mm1",
        "off_targets_mm2",
        "off_targets_mm3",
    )


def read_tsv(data: bytes) -> tuple[tuple[str, ...], tuple[dict[str, str], ...]]:
    """Reject duplicate columns, short rows, and surplus fields before parsing values."""
    try:
        reader = csv.reader(
            io.StringIO(data.decode("utf-8"), newline=""), delimiter="\t", strict=True
        )
        fields = tuple(next(reader))
        if not fields or len(set(fields)) != len(fields) or any(not field for field in fields):
            raise InputValidationError("table header must have unique nonempty fields")
        rows = []
        for values in reader:
            if len(values) != len(fields):
                raise InputValidationError("table row does not match its header")
            rows.append(dict(zip(fields, values, strict=True)))
        return fields, tuple(rows)
    except (UnicodeError, csv.Error, StopIteration) as error:
        raise InputValidationError("table is not a valid UTF-8 TSV") from error


def parse_integer(value: str, label: str, *, minimum: int = 0) -> int:
    message = f"{label} must be an integer >= {minimum}"
    if not re.fullmatch(r"0|[1-9][0-9]*", value):
        raise InputValidationError(message)
    try:
        number = int(value)
    except ValueError as error:
        raise InputValidationError(message) from error
    if number < minimum:
        raise InputValidationError(message)
    return number


def parse_score(value: str) -> float | None:
    if value == "NA":
        return None
    try:
        score = float(value)
    except ValueError as error:
        raise InputValidationError("score must be finite numeric text or NA") from error
    if not math.isfinite(score):
        raise InputValidationError("score must be finite numeric text or NA")
    return score


def validate_dna(value: str) -> None:
    if not value or set(value) - set("ACGTRYSWKMBDHVN"):
        raise InputValidationError("sequence must be nonempty uppercase IUPAC DNA")


def validate_guide_id(target_id: str, rank: str) -> str:
    if not _TARGET_ID.fullmatch(target_id):
        raise InputValidationError(f"unsafe target ID: {target_id!r}")
    return f"{target_id}/{parse_integer(rank, 'rank', minimum=1)}"


@dataclass(frozen=True, slots=True)
class GuideGeometry:
    pam_interval: tuple[int, int]
    spacer_interval: tuple[int, int]
    pam_sequence: str
    spacer_sequence: str
    cut_positions: tuple[int, ...] | None = None
    cut_unavailable_reason: str = CUT_UNAVAILABLE


def guide_geometry(
    sequence: str,
    start: int,
    end: int,
    strand: str,
    parameters: GuideParameters,
    target_sequence: str | None = None,
) -> GuideGeometry:
    """Split the oriented printed sequence using the supported engine profile semantics."""
    parameters.validate()
    validate_dna(sequence)
    p = len(parameters.pam)
    if strand not in {"+", "-"} or start < 0 or end - start != len(sequence):
        raise InputValidationError("guide has invalid strand or interval")
    if len(sequence) != parameters.guide_length + p:
        raise InputValidationError("guide sequence length disagrees with recorded parameters")
    if target_sequence is not None:
        if end > len(target_sequence):
            raise InputValidationError("guide interval is outside the target")
        expected = target_sequence[start:end]
        if strand == "-":
            expected = reverse_complement(expected)
        if sequence != expected:
            raise InputValidationError("guide sequence disagrees with oriented target slice")
    prefix_pam = parameters.profile.key == "cpf1"
    pam = sequence[:p] if prefix_pam else sequence[-p:]
    spacer = sequence[p:] if prefix_pam else sequence[:-p]
    if not pam_is_iupac_subset(pam, parameters.pam):
        raise InputValidationError("guide PAM disagrees with recorded PAM pattern")
    pam_at_start = prefix_pam == (strand == "+")
    return GuideGeometry(
        (start, start + p) if pam_at_start else (end - p, end),
        (start + p, end) if pam_at_start else (start, end - p),
        pam,
        spacer,
    )


def parse_guide_row(raw: Mapping[str, str], score_label: str) -> GuideRow:
    validate_guide_id(raw["target_id"], raw["rank"])
    gc = parse_score(raw["gc_percent"])
    if gc is None or not 0 <= gc <= 100:
        raise InputValidationError("GC percent must be a finite number between 0 and 100")
    if not raw["self_complementarity"]:
        raise InputValidationError("self-complementarity is missing")
    for name in ("off_targets_mm0", "off_targets_mm1", "off_targets_mm2", "off_targets_mm3"):
        if not _MISMATCH_COUNT.fullmatch(raw[name]):
            raise InputValidationError(f"invalid mismatch count: {name}")
    row = GuideRow(
        raw["target_id"],
        parse_integer(raw["rank"], "rank", minimum=1),
        raw["target_sequence"],
        raw["target_location"],
        parse_integer(raw["target_start_0"], "guide start"),
        parse_integer(raw["target_end_0"], "guide end", minimum=1),
        raw["strand"],
        gc,
        raw["self_complementarity"],
        parse_score(raw[score_label]),
        raw["off_targets_mm0"],
        raw["off_targets_mm1"],
        raw["off_targets_mm2"],
        raw["off_targets_mm3"],
    )
    if row.location != f"{row.target_id}:{row.start + 1}":
        raise InputValidationError("target_location disagrees with target-local guide start")
    return row


@dataclass(frozen=True, slots=True)
class CompletedGuide:
    guide_id: str
    row: GuideRow
    fields: Mapping[str, str]
    geometry: GuideGeometry


@dataclass(frozen=True, slots=True)
class CompletedTarget:
    target_id: str
    original_fasta_id: str
    sequence: str
    description: str
    status: str
    error: str | None
    guide_count: int


@dataclass(frozen=True, slots=True)
class CompletedGuideResult:
    directory: Path
    result_id: str
    run_metadata_sha256: str
    parameters: GuideParameters
    targets: tuple[CompletedTarget, ...]
    guides: tuple[CompletedGuide, ...]
    fieldnames: tuple[str, ...]
    warnings: tuple[Mapping[str, str], ...]
    annotations: tuple[Annotation, ...] = ()


def validate_guide_metadata_identity(directory: Path, metadata: Mapping[str, object]) -> None:
    """Cheap discovery checks; no payload, inventory walk or archive access."""
    if metadata.get("schema_version") != GUIDE_RUN_SCHEMA:
        raise ManifestValidationError("unsupported guide result metadata schema")
    result_id = _string(metadata.get("result_id"), "result ID")
    _validate_result_id(result_id)
    if directory.name != result_id:
        raise ManifestValidationError("result directory and result ID disagree")
    validate_utc_timestamp(_string(metadata.get("created_at"), "created_at"))
    if not _array(metadata.get("targets"), "targets"):
        raise ManifestValidationError("guide result must record at least one target")
    parameters = _object(metadata.get("parameters"), "parameters")
    GuideParameters.defaults(_string(parameters.get("enzyme"), "enzyme"))


def _consumed_bytes(directory: Path, name: str, records: Mapping[str, ArtifactRecord]) -> bytes:
    record = records.get(name)
    if record is None:
        raise ManifestValidationError(f"consumed file is not inventoried: {name}")
    data = read_regular_bytes(directory / name)
    if len(data) != record.bytes or hashlib.sha256(data).hexdigest() != record.sha256:
        raise ManifestValidationError(f"guide result artifact mismatch: {name}")
    return data


def load_guide_result(directory: Path) -> CompletedGuideResult:
    """Read and check consumed picker data; full audits belong to publication/explicit audit."""
    if directory.is_symlink() or not directory.is_dir():
        raise ManifestValidationError(f"guide result is not a regular directory: {directory}")
    try:
        metadata_bytes = read_regular_bytes(directory / "run_metadata.json")
        metadata = json.loads(metadata_bytes)
        validate_guide_metadata_identity(directory, _object(metadata, "run metadata"))
        if metadata_bytes != canonical_json_bytes(metadata):
            raise ManifestValidationError("run_metadata.json is not canonical JSON")
        inventory = tuple(
            ArtifactRecord.from_json(item)
            for item in _array(metadata.get("artifacts"), "artifacts")
        )
        records = {record.path: record for record in inventory}
        if len(records) != len(inventory):
            raise ManifestValidationError("guide result artifact paths must be unique")
        _validate_metadata_payload(metadata, records)
        raw_parameters = _object(metadata["parameters"], "parameters")
        defaults = GuideParameters.defaults(_string(raw_parameters.get("enzyme"), "enzyme"))
        parameters = GuideParameters(
            defaults.profile,
            _string(raw_parameters.get("pam"), "PAM"),
            _integer(raw_parameters.get("guide_length"), "guide length"),
            _integer(raw_parameters.get("max_mismatches"), "max mismatches"),
            _string(raw_parameters.get("scoring_method"), "scoring method"),
        )
        parameters.validate()
        if raw_parameters.get("scoring_window") != parameters.window_layout():
            raise ManifestValidationError("recorded scoring window disagrees with parameters")
        if _object(metadata["score"], "score").get("label") != parameters.score_label:
            raise ManifestValidationError("recorded score label disagrees with profile")
        fasta_bytes = _consumed_bytes(directory, "targets.fasta", records)
        fasta = read_target_fasta(
            directory / "targets.fasta",
            GuideLimits(
                max_records=len(metadata["targets"]),
                max_total_bases=2**63 - 1,
                max_input_bytes=max(1, len(fasta_bytes)),
                max_record_bases=2**63 - 1,
            ),
            data=fasta_bytes,
        )
        if [target.id for target in fasta] != [target["id"] for target in metadata["targets"]]:
            raise ManifestValidationError("target FASTA order/IDs disagree with metadata")
        targets = []
        for record, target in zip(fasta, metadata["targets"], strict=True):
            target = _object(target, "target")
            status = _string(target.get("status"), "target status")
            if status not in {"failed", "succeeded"}:
                raise ManifestValidationError("target status is invalid")
            if (
                target["length"] != len(record.sequence)
                or isinstance(target["length"], bool)
                or target["sequence_sha256"] != hashlib.sha256(record.sequence.encode()).hexdigest()
                or target["description"] != record.description
            ):
                raise ManifestValidationError("target sequence length/hash/description mismatch")
            original_id = _string(target["original_fasta_id"], "original FASTA ID")
            if not _TARGET_ID.fullmatch(original_id):
                raise ManifestValidationError("unsafe original FASTA ID")
            error = _optional_string(target["error"], "target error")
            if (
                target["status"] == "failed"
                and (not isinstance(error, str) or not error)
                or target["status"] == "succeeded"
                and error is not None
            ):
                raise ManifestValidationError("target status and diagnostic disagree")
            count = _integer(target["guide_count"], "guide count")
            if count < 0 or (target["status"] == "failed" and count):
                raise ManifestValidationError("invalid target guide count")
            targets.append(
                CompletedTarget(
                    record.id,
                    original_id,
                    record.sequence,
                    record.description,
                    status,
                    error,
                    count,
                )
            )
        expected_aliases = sorted(
            (
                {"target_id": t.target_id, "original_fasta_id": t.original_fasta_id}
                for t in targets
                if t.target_id != t.original_fasta_id
            ),
            key=lambda x: x["target_id"],
        )
        if metadata["aliases"] != expected_aliases:
            raise ManifestValidationError("target aliases disagree with metadata")
        fields, raw_rows = read_tsv(_consumed_bytes(directory, "guides.tsv", records))
        if fields != table_fields(parameters.score_label):
            raise ManifestValidationError("guide table has an unexpected schema/score column")
        by_target = {target.target_id: target for target in targets}
        guides = []
        ids: set[str] = set()
        counts = dict.fromkeys(by_target, 0)
        for raw in raw_rows:
            row = parse_guide_row(raw, parameters.score_label)
            if row.target_id not in by_target:
                raise ManifestValidationError("guide refers to unknown target")
            guide_id = f"{row.target_id}/{row.rank}"
            if guide_id in ids:
                raise ManifestValidationError(f"duplicate guide ID: {guide_id}")
            ids.add(guide_id)
            counts[row.target_id] += 1
            geometry = guide_geometry(
                row.sequence,
                row.start,
                row.end,
                row.strand,
                parameters,
                by_target[row.target_id].sequence,
            )
            guides.append(CompletedGuide(guide_id, row, MappingProxyType(raw), geometry))
        if any(counts[target.target_id] != target.guide_count for target in targets):
            raise ManifestValidationError("guide row counts disagree with target metadata")
        warning_fields, warnings = read_tsv(_consumed_bytes(directory, "warnings.tsv", records))
        warning_count = _integer(metadata["warning_count"], "warning count")
        if (
            warning_fields != ("target_id", "category", "message")
            or len(warnings) != warning_count
            or any(
                w["target_id"] not in by_target or not w["category"] or not w["message"]
                for w in warnings
            )
        ):
            raise ManifestValidationError("warnings disagree with metadata")
        annotations: tuple[Annotation, ...] = ()
        if metadata["annotation"] is not None:
            annotation = _object(metadata["annotation"], "annotation")
            if annotation.get("path") != "annotation.gff3":
                raise ManifestValidationError("unsupported annotation path")
            data = _consumed_bytes(directory, "annotation.gff3", records)
            if annotation.get("sha256") != records["annotation.gff3"].sha256:
                raise ManifestValidationError("annotation provenance disagrees with inventory")
            annotations = annotation_intervals(
                directory / "annotation.gff3",
                tuple(SequenceRecord(t.target_id, t.description, len(t.sequence), "0" * 64)
                      for t in targets),
                len(data),
                data=data,
            )
            if len(annotations) != _integer(annotation.get("feature_count"), "annotation count"):
                raise ManifestValidationError("annotation count disagrees with metadata")
        return CompletedGuideResult(
            directory,
            metadata["result_id"],
            hashlib.sha256(metadata_bytes).hexdigest(),
            parameters,
            tuple(targets),
            tuple(guides),
            fields,
            tuple(MappingProxyType(w) for w in warnings),
            annotations,
        )
    except (OSError, UnicodeError, ValueError, KeyError, TypeError) as error:
        raise ManifestValidationError(f"cannot load completed guide result: {error}") from error
