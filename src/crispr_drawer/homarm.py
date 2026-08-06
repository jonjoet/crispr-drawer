"""Complete-donor terminal placement and auditable Homarm result bundles."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Protocol, cast
from urllib.parse import quote

from crispr_drawer import __version__
from crispr_drawer.config import StorageConfig
from crispr_drawer.errors import InputValidationError, ManifestValidationError, ToolExecutionError
from crispr_drawer.fasta import GenomeLimits, normalize_fasta, write_fai
from crispr_drawer.files import artifact_record, sha256_file
from crispr_drawer.genomes import VerifiedHomarmGenome
from crispr_drawer.guide_exports import (
    _localize_config,
    _validate_archive,
    _validate_relative_config,
    _write_compatibility_files,
    _write_deterministic_zip,
)
from crispr_drawer.models import (
    ArtifactRecord,
    SequenceRecord,
    validate_relative_path,
    validate_utc_timestamp,
)
from crispr_drawer.publication import publish_tree
from crispr_drawer.serialization import JsonValue, TsvScalar, canonical_json_bytes, stable_tsv_bytes

HOMARM_RUN_SCHEMA = "crispr-drawer/homarm-run/v1"
MINIMAP2_VERSION = "2.30-r1287"
_RESULT_ID = re.compile(r"[a-z0-9](?:[a-z0-9._-]{0,62}[a-z0-9])?\Z")
_CIGAR = re.compile(r"(\d+)([MIDNSHP=X])")
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")

HIT_FIELDS = (
    "hit_id",
    "donor_id",
    "alignment_class",
    "contig",
    "strand",
    "reference_start_0",
    "reference_end_0",
    "query_start_0",
    "query_end_0",
    "query_length",
    "left_terminal_clipping",
    "right_terminal_clipping",
    "reaches_left_end",
    "reaches_right_end",
    "mapq",
    "alignment_score",
    "edit_distance",
    "cigar",
)

PAIR_FIELDS = (
    "pair_id",
    "donor_id",
    "compatible_rank",
    "compatible",
    "incompatibility_reasons",
    "left_hit_id",
    "right_hit_id",
    "contig",
    "strand",
    "junction_kind",
    "junction_left_0",
    "junction_right_0",
    "reference_separation",
    "terminal_clipping_total",
    "minimum_mapq",
    "secondary_hit_count",
    "descriptive_query_union_fraction",
)

STATUS_FIELDS = (
    "donor_id",
    "status",
    "hit_count",
    "left_terminal_hit_count",
    "right_terminal_hit_count",
    "compatible_pair_count",
    "incompatible_candidate_count",
    "repetitive",
    "selected_pair_id",
    "diagnostic",
)


@dataclass(frozen=True, slots=True)
class HomarmLimits:
    max_records: int = 1_000
    max_total_bases: int = 20_000_000
    max_input_bytes: int = 40_000_000

    def validate(self) -> None:
        if min(self.max_records, self.max_total_bases, self.max_input_bytes) <= 0:
            raise InputValidationError("all Homarm donor limits must be positive")


@dataclass(frozen=True, slots=True)
class HomarmPolicy:
    """Provisional synthetic-fixture policy; donor-wide coverage is descriptive only."""

    preset: str = "asm5"
    minimum_peak_dp_score: int = 40
    maximum_secondary: int = 100
    secondary_score_ratio: float = 0.0
    terminal_reach_bases: int = 30
    maximum_junction_separation: int = 10_000

    def validate(self) -> None:
        if self.preset != "asm5":
            raise InputValidationError("Homarm v1 freezes the minimap2 asm5 preset")
        if self.minimum_peak_dp_score <= 0 or self.maximum_secondary < 0:
            raise InputValidationError("Homarm alignment score policy is invalid")
        if self.secondary_score_ratio != 0.0:
            raise InputValidationError("Homarm v1 retains every reported secondary alignment")
        if self.terminal_reach_bases < 0 or self.maximum_junction_separation < 0:
            raise InputValidationError("Homarm terminal/junction limits cannot be negative")

    def to_json(self) -> dict[str, JsonValue]:
        self.validate()
        return {
            "coverage_policy": (
                "descriptive_query_union_fraction is evidence only; it is excluded from "
                "compatibility, status, and deterministic ranking"
            ),
            "maximum_junction_separation": self.maximum_junction_separation,
            "maximum_secondary": self.maximum_secondary,
            "minimum_peak_dp_score": self.minimum_peak_dp_score,
            "preset": self.preset,
            "secondary_score_ratio": self.secondary_score_ratio,
            "terminal_reach_bases": self.terminal_reach_bases,
        }


@dataclass(frozen=True, slots=True)
class AlignmentExecution:
    argv: tuple[str, ...]
    returncode: int
    elapsed_seconds: float

    def to_json(self) -> dict[str, JsonValue]:
        return {
            "argv": list(self.argv),
            "elapsed_seconds": round(self.elapsed_seconds, 6),
            "returncode": self.returncode,
        }


class DonorAligner(Protocol):
    def version(self) -> str: ...

    def align(
        self,
        reference: Path,
        donors: Path,
        sam_path: Path,
        stderr_path: Path,
        policy: HomarmPolicy,
    ) -> AlignmentExecution: ...


@dataclass(frozen=True, slots=True)
class Minimap2Aligner:
    executable: Path = Path("/usr/local/bin/minimap2")
    timeout_seconds: int = 900

    def version(self) -> str:
        try:
            completed = subprocess.run(
                [str(self.executable), "--version"],
                check=False,
                capture_output=True,
                text=True,
                timeout=30,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise ToolExecutionError(f"cannot execute pinned minimap2: {error}") from error
        observed = completed.stdout.strip()
        if completed.returncode != 0 or observed != MINIMAP2_VERSION:
            raise ToolExecutionError(
                f"pinned minimap2 version mismatch: expected {MINIMAP2_VERSION}, got {observed!r}"
            )
        return observed

    def align(
        self,
        reference: Path,
        donors: Path,
        sam_path: Path,
        stderr_path: Path,
        policy: HomarmPolicy,
    ) -> AlignmentExecution:
        policy.validate()
        argv = (
            str(self.executable),
            "-a",
            "-x",
            policy.preset,
            "-N",
            str(policy.maximum_secondary),
            "-p",
            str(policy.secondary_score_ratio),
            "-s",
            str(policy.minimum_peak_dp_score),
            "--secondary=yes",
            "--secondary-seq",
            "-Y",
            "--eqx",
            "--cs=long",
            str(reference),
            str(donors),
        )
        started = time.monotonic()
        try:
            with sam_path.open("wb") as stdout_handle, stderr_path.open("wb") as stderr_handle:
                completed = subprocess.run(
                    argv,
                    check=False,
                    stdin=subprocess.DEVNULL,
                    stdout=stdout_handle,
                    stderr=stderr_handle,
                    timeout=self.timeout_seconds,
                )
        except subprocess.TimeoutExpired as error:
            raise ToolExecutionError(
                f"minimap2 exceeded the {self.timeout_seconds}-second timeout"
            ) from error
        except OSError as error:
            raise ToolExecutionError(f"cannot execute pinned minimap2: {error}") from error
        elapsed = time.monotonic() - started
        execution = AlignmentExecution(argv, completed.returncode, elapsed)
        if completed.returncode != 0:
            diagnostic = stderr_path.read_text(encoding="utf-8", errors="replace").strip()
            raise ToolExecutionError(
                f"minimap2 failed with exit {completed.returncode}: {diagnostic or 'no diagnostic'}"
            )
        return execution


@dataclass(frozen=True, slots=True)
class TerminalHit:
    hit_id: str
    donor_id: str
    alignment_class: str
    contig: str
    strand: str
    reference_start: int
    reference_end: int
    query_start: int
    query_end: int
    query_length: int
    mapq: int
    alignment_score: int | None
    edit_distance: int | None
    cigar: str
    reaches_left: bool
    reaches_right: bool

    @property
    def left_clipping(self) -> int:
        return self.query_start

    @property
    def right_clipping(self) -> int:
        return self.query_length - self.query_end

    def to_tsv(self) -> dict[str, TsvScalar]:
        return {
            "alignment_class": self.alignment_class,
            "alignment_score": self.alignment_score,
            "cigar": self.cigar,
            "contig": self.contig,
            "donor_id": self.donor_id,
            "edit_distance": self.edit_distance,
            "hit_id": self.hit_id,
            "left_terminal_clipping": self.left_clipping,
            "mapq": self.mapq,
            "query_end_0": self.query_end,
            "query_length": self.query_length,
            "query_start_0": self.query_start,
            "reaches_left_end": self.reaches_left,
            "reaches_right_end": self.reaches_right,
            "reference_end_0": self.reference_end,
            "reference_start_0": self.reference_start,
            "right_terminal_clipping": self.right_clipping,
            "strand": self.strand,
        }


@dataclass(frozen=True, slots=True)
class CandidatePair:
    pair_id: str
    donor_id: str
    compatible_rank: int | None
    compatible: bool
    reasons: tuple[str, ...]
    left_hit_id: str
    right_hit_id: str
    contig: str
    strand: str
    junction_kind: str
    junction_left: int | None
    junction_right: int | None
    reference_separation: int | None
    terminal_clipping_total: int
    minimum_mapq: int
    secondary_hit_count: int
    descriptive_query_union_fraction: float

    def to_tsv(self) -> dict[str, TsvScalar]:
        return {
            "compatible": self.compatible,
            "compatible_rank": self.compatible_rank,
            "contig": self.contig,
            "descriptive_query_union_fraction": (f"{self.descriptive_query_union_fraction:.9f}"),
            "donor_id": self.donor_id,
            "incompatibility_reasons": ",".join(self.reasons),
            "junction_kind": self.junction_kind,
            "junction_left_0": self.junction_left,
            "junction_right_0": self.junction_right,
            "left_hit_id": self.left_hit_id,
            "minimum_mapq": self.minimum_mapq,
            "pair_id": self.pair_id,
            "reference_separation": self.reference_separation,
            "right_hit_id": self.right_hit_id,
            "secondary_hit_count": self.secondary_hit_count,
            "strand": self.strand,
            "terminal_clipping_total": self.terminal_clipping_total,
        }


@dataclass(frozen=True, slots=True)
class DonorStatus:
    donor_id: str
    status: str
    hit_count: int
    left_count: int
    right_count: int
    compatible_count: int
    incompatible_count: int
    repetitive: bool
    selected_pair_id: str | None
    diagnostic: str

    def to_tsv(self) -> dict[str, TsvScalar]:
        return {
            "compatible_pair_count": self.compatible_count,
            "diagnostic": self.diagnostic,
            "donor_id": self.donor_id,
            "hit_count": self.hit_count,
            "incompatible_candidate_count": self.incompatible_count,
            "left_terminal_hit_count": self.left_count,
            "repetitive": self.repetitive,
            "right_terminal_hit_count": self.right_count,
            "selected_pair_id": self.selected_pair_id,
            "status": self.status,
        }


@dataclass(frozen=True, slots=True)
class HomarmEvidence:
    hits: tuple[TerminalHit, ...]
    pairs: tuple[CandidatePair, ...]
    statuses: tuple[DonorStatus, ...]


HomarmProgress = Callable[[str], None]


@dataclass(frozen=True, slots=True)
class PublishedHomarmRun:
    result_id: str
    directory: Path
    archive: Path
    hits_table: Path
    pairs_table: Path
    metadata: Path
    evidence: HomarmEvidence


@dataclass(frozen=True, slots=True)
class HomarmWorkflow:
    scratch_root: Path
    results_root: Path
    aligner: DonorAligner
    limits: HomarmLimits = HomarmLimits()
    policy: HomarmPolicy = HomarmPolicy()

    @classmethod
    def from_environment(cls) -> HomarmWorkflow:
        storage = StorageConfig.from_environment()
        return cls(
            scratch_root=storage.scratch,
            results_root=storage.results,
            aligner=Minimap2Aligner(
                Path(os.environ.get("MINIMAP2", "/usr/local/bin/minimap2")),
                _positive_environment_int("CRISPR_DRAWER_HOMARM_TIMEOUT_SECONDS", 900),
            ),
            limits=HomarmLimits(
                _positive_environment_int("CRISPR_DRAWER_MAX_DONOR_RECORDS", 1_000),
                _positive_environment_int("CRISPR_DRAWER_MAX_DONOR_BASES", 20_000_000),
                _positive_environment_int("CRISPR_DRAWER_MAX_DONOR_INPUT_BYTES", 40_000_000),
            ),
        )

    def run(
        self,
        donors_path: Path,
        genome: VerifiedHomarmGenome,
        *,
        result_id: str | None = None,
        created_at: str | None = None,
        progress: HomarmProgress | None = None,
    ) -> PublishedHomarmRun:
        self.limits.validate()
        self.policy.validate()
        timestamp = created_at or _utc_now()
        validate_utc_timestamp(timestamp)
        stable_id = result_id or _derived_result_id(donors_path, timestamp)
        _validate_result_id(stable_id)
        self.scratch_root.mkdir(parents=True, exist_ok=True)
        assembly = Path(tempfile.mkdtemp(prefix="homarm-", dir=self.scratch_root))
        try:
            if progress is not None:
                progress("validating complete-donor input")
            submitted = assembly / "submitted-donors.fasta"
            _snapshot_input(donors_path, submitted, self.limits.max_input_bytes)
            normalized = assembly / "donors.fasta"
            donors = normalize_fasta(
                submitted,
                normalized,
                GenomeLimits(
                    self.limits.max_records,
                    self.limits.max_total_bases,
                    self.limits.max_input_bytes,
                ),
            )
            write_fai(normalized, assembly / "donors.fasta.fai", donors)
            sam_path = assembly / "alignments.sam"
            stderr_path = assembly / "minimap2.stderr"
            if progress is not None:
                progress("running pinned minimap2")
            version = self.aligner.version()
            if version != MINIMAP2_VERSION:
                raise ToolExecutionError(
                    "pinned minimap2 version mismatch: "
                    f"expected {MINIMAP2_VERSION}, got {version!r}"
                )
            execution = self.aligner.align(
                genome.fasta_path, normalized, sam_path, stderr_path, self.policy
            )
            if progress is not None:
                progress("classifying terminal evidence and ambiguity")
            evidence = interpret_sam(sam_path, donors, genome.sequences, self.policy)
            bundle = assembly / "bundle"
            _build_bundle(
                bundle=bundle,
                result_id=stable_id,
                created_at=timestamp,
                submitted_path=submitted,
                submitted_name=donors_path.name,
                normalized_path=normalized,
                donor_records=donors,
                sam_path=sam_path,
                stderr_path=stderr_path,
                genome=genome,
                evidence=evidence,
                execution=execution,
                policy=self.policy,
                minimap2_version=version,
            )
            if progress is not None:
                progress("validating and publishing completed result")
            published = publish_tree(
                bundle, self.results_root, stable_id, validate_homarm_result_tree
            )
            if progress is not None:
                progress("completed")
            return PublishedHomarmRun(
                stable_id,
                published,
                published / f"{stable_id}.jbrowse.zip",
                published / "hits.tsv",
                published / "pairs.tsv",
                published / "run_metadata.json",
                evidence,
            )
        finally:
            shutil.rmtree(assembly, ignore_errors=True)


def interpret_sam(
    sam_path: Path,
    donors: Sequence[SequenceRecord],
    references: Sequence[SequenceRecord],
    policy: HomarmPolicy,
) -> HomarmEvidence:
    """Parse complete SAM evidence and classify every donor deterministically."""

    policy.validate()
    donor_lengths = {record.id: record.length for record in donors}
    reference_by_id = {record.id: record for record in references}
    if len(donor_lengths) != len(donors) or len(reference_by_id) != len(references):
        raise ManifestValidationError("Homarm sequence inventories must use unique IDs")
    raw_hits: list[TerminalHit] = []
    observed_sq: list[tuple[str, int]] = []
    try:
        lines = sam_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as error:
        raise ToolExecutionError("minimap2 SAM output is unreadable") from error
    for line_number, line in enumerate(lines, 1):
        if line.startswith("@SQ\t"):
            tags = _sam_tags(line.split("\t")[1:], line_number)
            try:
                observed_sq.append((tags["SN"], int(tags["LN"])))
            except (KeyError, ValueError) as error:
                raise ToolExecutionError(f"SAM line {line_number}: malformed @SQ") from error
            continue
        if not line or line.startswith("@"):
            continue
        fields = line.split("\t")
        if len(fields) < 11:
            raise ToolExecutionError(f"SAM line {line_number}: expected at least 11 fields")
        donor_id = fields[0]
        if donor_id not in donor_lengths:
            raise ToolExecutionError(f"SAM line {line_number}: unknown donor {donor_id!r}")
        try:
            flag = int(fields[1])
            position = int(fields[3])
            mapq = int(fields[4])
        except ValueError as error:
            raise ToolExecutionError(f"SAM line {line_number}: invalid numeric field") from error
        if flag & 0x4:
            continue
        contig = fields[2]
        if contig not in reference_by_id:
            raise ToolExecutionError(f"SAM line {line_number}: unknown reference {contig!r}")
        if position < 1 or not (0 <= mapq <= 255):
            raise ToolExecutionError(f"SAM line {line_number}: invalid position or MAPQ")
        query_start, query_end, reference_span = _cigar_spans(
            fields[5], donor_lengths[donor_id], bool(flag & 0x10), line_number
        )
        optional = _optional_sam_tags(fields[11:], line_number)
        alignment_class = (
            "secondary" if flag & 0x100 else "supplementary" if flag & 0x800 else "primary"
        )
        raw_hits.append(
            TerminalHit(
                hit_id="",
                donor_id=donor_id,
                alignment_class=alignment_class,
                contig=contig,
                strand="-" if flag & 0x10 else "+",
                reference_start=position - 1,
                reference_end=position - 1 + reference_span,
                query_start=query_start,
                query_end=query_end,
                query_length=donor_lengths[donor_id],
                mapq=mapq,
                alignment_score=_optional_int(optional, "AS", line_number),
                edit_distance=_optional_int(optional, "NM", line_number),
                cigar=fields[5],
                reaches_left=query_start <= policy.terminal_reach_bases,
                reaches_right=(donor_lengths[donor_id] - query_end <= policy.terminal_reach_bases),
            )
        )
    expected_sq = [(record.id, record.length) for record in references]
    if observed_sq != expected_sq:
        raise ToolExecutionError(
            f"SAM reference dictionary mismatch: expected={expected_sq!r}, observed={observed_sq!r}"
        )
    ordered_hits = sorted(raw_hits, key=_hit_key)
    hits: list[TerminalHit] = []
    donor_counts: dict[str, int] = {}
    for hit in ordered_hits:
        donor_counts[hit.donor_id] = donor_counts.get(hit.donor_id, 0) + 1
        hits.append(
            replace(hit, hit_id=f"{_safe_token(hit.donor_id)}.h{donor_counts[hit.donor_id]:04d}")
        )
    pairs, statuses = _build_pairs_and_statuses(tuple(hits), donors, reference_by_id, policy)
    return HomarmEvidence(tuple(hits), pairs, statuses)


def _build_pairs_and_statuses(
    hits: tuple[TerminalHit, ...],
    donors: Sequence[SequenceRecord],
    references: Mapping[str, SequenceRecord],
    policy: HomarmPolicy,
) -> tuple[tuple[CandidatePair, ...], tuple[DonorStatus, ...]]:
    all_pairs: list[CandidatePair] = []
    statuses: list[DonorStatus] = []
    for donor in donors:
        donor_hits = tuple(hit for hit in hits if hit.donor_id == donor.id)
        left_hits = tuple(hit for hit in donor_hits if hit.reaches_left)
        right_hits = tuple(hit for hit in donor_hits if hit.reaches_right)
        candidates = [
            _candidate_pair(left, right, references, policy)
            for left in left_hits
            for right in right_hits
        ]
        candidates = list(
            {(pair.left_hit_id, pair.right_hit_id): pair for pair in candidates}.values()
        )
        compatible = sorted((pair for pair in candidates if pair.compatible), key=_pair_rank_key)
        incompatible = sorted(
            (pair for pair in candidates if not pair.compatible), key=_pair_content_key
        )
        numbered: list[CandidatePair] = []
        for index, pair in enumerate(compatible, 1):
            numbered.append(
                replace(
                    pair,
                    pair_id=f"{_safe_token(donor.id)}.p{index:04d}",
                    compatible_rank=index,
                )
            )
        for index, pair in enumerate(incompatible, len(numbered) + 1):
            numbered.append(replace(pair, pair_id=f"{_safe_token(donor.id)}.p{index:04d}"))
        all_pairs.extend(numbered)
        selected = numbered[0].pair_id if compatible else None
        if compatible:
            status = (
                "unique_compatible_pair" if len(compatible) == 1 else "multiple_compatible_pairs"
            )
            diagnostic = (
                "one compatible terminal placement"
                if len(compatible) == 1
                else f"{len(compatible)} compatible terminal placements; alternatives retained"
            )
        elif left_hits and right_hits:
            status = "incompatible_terminal_evidence"
            diagnostic = "left and right terminal hits exist but no compatible pair"
        elif left_hits:
            status = "left_terminal_only"
            diagnostic = "only donor-left terminal evidence was found"
        elif right_hits:
            status = "right_terminal_only"
            diagnostic = "only donor-right terminal evidence was found"
        elif donor_hits:
            status = "partial_nonterminal_only"
            diagnostic = "alignments exist but none reaches a donor end"
        else:
            status = "absent"
            diagnostic = "no alignment evidence was reported"
        statuses.append(
            DonorStatus(
                donor.id,
                status,
                len(donor_hits),
                len(left_hits),
                len(right_hits),
                len(compatible),
                len(incompatible),
                len(compatible) > 1,
                selected,
                diagnostic,
            )
        )
    return tuple(all_pairs), tuple(statuses)


def _candidate_pair(
    left: TerminalHit,
    right: TerminalHit,
    references: Mapping[str, SequenceRecord],
    policy: HomarmPolicy,
) -> CandidatePair:
    reasons: list[str] = []
    contig = left.contig if left.contig == right.contig else ""
    strand = left.strand if left.strand == right.strand else ""
    junction_kind = "unresolved"
    junction_left: int | None = None
    junction_right: int | None = None
    separation: int | None = None
    if not contig:
        reasons.append("cross_contig")
    if not strand:
        reasons.append("opposite_strand")
    if contig and strand:
        reference = references[contig]
        if left.hit_id == right.hit_id:
            junction_kind = "single_segment"
            junction_left = left.reference_start
            junction_right = left.reference_end
            separation = 0
        elif strand == "+":
            linear = right.reference_start - left.reference_end
            if right.reference_start >= left.reference_start:
                junction_kind = "linear"
                junction_left = left.reference_end
                junction_right = right.reference_start
                separation = linear
            elif reference.circular:
                junction_kind = "circular_wrap"
                junction_left = left.reference_end
                junction_right = right.reference_start
                separation = reference.length - left.reference_end + right.reference_start
            else:
                reasons.append("reversed_order")
        else:
            linear = left.reference_start - right.reference_end
            if left.reference_start >= right.reference_start:
                junction_kind = "linear"
                junction_left = right.reference_end
                junction_right = left.reference_start
                separation = linear
            elif reference.circular:
                junction_kind = "circular_wrap"
                junction_left = right.reference_end
                junction_right = left.reference_start
                separation = reference.length - right.reference_end + left.reference_start
            else:
                reasons.append("reversed_order")
        if separation is not None and abs(separation) > policy.maximum_junction_separation:
            reasons.append("excessive_separation")
    union_bases = _interval_union_length(
        ((left.query_start, left.query_end), (right.query_start, right.query_end))
    )
    return CandidatePair(
        pair_id="",
        donor_id=left.donor_id,
        compatible_rank=None,
        compatible=not reasons,
        reasons=tuple(reasons),
        left_hit_id=left.hit_id,
        right_hit_id=right.hit_id,
        contig=contig,
        strand=strand,
        junction_kind=junction_kind,
        junction_left=junction_left,
        junction_right=junction_right,
        reference_separation=separation,
        terminal_clipping_total=left.left_clipping + right.right_clipping,
        minimum_mapq=min(left.mapq, right.mapq),
        secondary_hit_count=sum(hit.alignment_class == "secondary" for hit in (left, right)),
        descriptive_query_union_fraction=union_bases / left.query_length,
    )


def _pair_rank_key(pair: CandidatePair) -> tuple[object, ...]:
    """Coverage is deliberately absent from this deterministic placement key."""

    return (
        pair.terminal_clipping_total,
        pair.junction_kind == "circular_wrap",
        abs(cast(int, pair.reference_separation)),
        pair.secondary_hit_count,
        -pair.minimum_mapq,
        pair.contig,
        pair.strand,
        cast(int, pair.junction_left),
        cast(int, pair.junction_right),
        pair.left_hit_id,
        pair.right_hit_id,
    )


def _pair_content_key(pair: CandidatePair) -> tuple[object, ...]:
    return (
        pair.reasons,
        pair.contig,
        pair.strand,
        pair.junction_kind,
        pair.junction_left if pair.junction_left is not None else -1,
        pair.junction_right if pair.junction_right is not None else -1,
        pair.left_hit_id,
        pair.right_hit_id,
    )


def _hit_key(hit: TerminalHit) -> tuple[object, ...]:
    class_rank = {"primary": 0, "supplementary": 1, "secondary": 2}
    return (
        hit.donor_id,
        class_rank[hit.alignment_class],
        hit.contig,
        hit.reference_start,
        hit.reference_end,
        hit.strand,
        hit.query_start,
        hit.query_end,
        -hit.mapq,
        hit.cigar,
    )


def _build_bundle(
    *,
    bundle: Path,
    result_id: str,
    created_at: str,
    submitted_path: Path,
    submitted_name: str,
    normalized_path: Path,
    donor_records: tuple[SequenceRecord, ...],
    sam_path: Path,
    stderr_path: Path,
    genome: VerifiedHomarmGenome,
    evidence: HomarmEvidence,
    execution: AlignmentExecution,
    policy: HomarmPolicy,
    minimap2_version: str,
) -> None:
    bundle.mkdir()
    (bundle / "inputs").mkdir()
    shutil.copyfile(submitted_path, bundle / "inputs" / "submitted-donors.fasta")
    shutil.copyfile(normalized_path, bundle / "donors.fasta")
    shutil.copyfile(normalized_path.with_suffix(".fasta.fai"), bundle / "donors.fasta.fai")
    shutil.copyfile(genome.fasta_path, bundle / "reference.fasta")
    shutil.copyfile(genome.fai_path, bundle / "reference.fasta.fai")
    shutil.copyfile(sam_path, bundle / "alignments.sam")
    shutil.copyfile(stderr_path, bundle / "minimap2.stderr")
    (bundle / "hits.tsv").write_bytes(
        stable_tsv_bytes(HIT_FIELDS, (hit.to_tsv() for hit in evidence.hits))
    )
    (bundle / "pairs.tsv").write_bytes(
        stable_tsv_bytes(PAIR_FIELDS, (pair.to_tsv() for pair in evidence.pairs))
    )
    (bundle / "statuses.tsv").write_bytes(
        stable_tsv_bytes(STATUS_FIELDS, (status.to_tsv() for status in evidence.statuses))
    )
    (bundle / "placements.gff3").write_bytes(_gff3_bytes(evidence.hits, genome.sequences))
    (bundle / "junctions.bedpe").write_bytes(_bedpe_bytes(evidence.pairs, evidence.hits))
    (bundle / "policy.json").write_bytes(canonical_json_bytes(policy.to_json()))
    config = _jbrowse_config()
    (bundle / "config.json").write_bytes(canonical_json_bytes(config))
    (bundle / "local.template.jbrowse").write_bytes(canonical_json_bytes(_localize_config(config)))
    _write_compatibility_files(bundle, result_id, workflow_label="Homarm")
    artifacts = _artifact_inventory(bundle)
    metadata: JsonValue = {
        "alignment": {
            "execution": execution.to_json(),
            "evidence_path": "alignments.sam",
            "minimap2_version": minimap2_version,
        },
        "application_version": __version__,
        "artifacts": [record.to_json() for record in artifacts],
        "coordinate_conventions": {
            "bedpe": "zero-based half-open",
            "gff3": "one-based inclusive",
            "sam": "SAM v1 coordinates",
            "tsv": "reference/query *_0 fields are zero-based half-open",
        },
        "created_at": created_at,
        "donors": [
            {
                "description": donor.description,
                "id": donor.id,
                "length": donor.length,
                "sequence_sha256": donor.sha256,
                "status": next(
                    status.status for status in evidence.statuses if status.donor_id == donor.id
                ),
            }
            for donor in donor_records
        ],
        "download_archive": f"{result_id}.jbrowse.zip",
        "genome_id": genome.genome_id,
        "genome_manifest_sha256": genome.manifest_sha256,
        "inventory_scope": "all result files except run_metadata.json and the download archive",
        "jbrowse": {
            "assembly": "selected-genome",
            "config": "config.json",
            "reference_fasta": "reference.fasta",
            "tracks": ["homarm-terminal-hits"],
        },
        "policy": policy.to_json(),
        "provenance": {
            "concept_source": "cc_gcev bbc8a7f5340c90fdee051e76625450144f5cdf5d",
            "port_scope": (
                "complete-donor alignment and split-evidence concepts; "
                "independent implementation"
            ),
        },
        "result_id": result_id,
        "schema_version": HOMARM_RUN_SCHEMA,
        "source": {
            "bytes": submitted_path.stat().st_size,
            "name": submitted_name,
            "path": "inputs/submitted-donors.fasta",
            "sha256": sha256_file(submitted_path),
        },
    }
    (bundle / "run_metadata.json").write_bytes(canonical_json_bytes(metadata))
    _write_deterministic_zip(bundle, result_id)
    validate_homarm_result_tree(bundle)


def validate_homarm_result_tree(root: Path) -> None:
    metadata_path = root / "run_metadata.json"
    if metadata_path.is_symlink() or not metadata_path.is_file():
        raise ManifestValidationError("Homarm result lacks a regular run_metadata.json")
    try:
        value = cast(object, json.loads(metadata_path.read_text(encoding="utf-8")))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ManifestValidationError("Homarm result metadata is unreadable") from error
    if not isinstance(value, dict) or value.get("schema_version") != HOMARM_RUN_SCHEMA:
        raise ManifestValidationError("unsupported Homarm result metadata schema")
    if metadata_path.read_bytes() != canonical_json_bytes(cast(JsonValue, value)):
        raise ManifestValidationError("Homarm run_metadata.json is not canonical JSON")
    expected_keys = {
        "alignment",
        "application_version",
        "artifacts",
        "coordinate_conventions",
        "created_at",
        "donors",
        "download_archive",
        "genome_id",
        "genome_manifest_sha256",
        "inventory_scope",
        "jbrowse",
        "policy",
        "provenance",
        "result_id",
        "schema_version",
        "source",
    }
    if set(value) != expected_keys:
        raise ManifestValidationError("Homarm result metadata fields do not match schema v1")
    result_id = value.get("result_id")
    archive_name = value.get("download_archive")
    artifacts_value = value.get("artifacts")
    if not isinstance(result_id, str) or not isinstance(archive_name, str):
        raise ManifestValidationError("Homarm result lacks result/archive identity")
    _validate_result_id(result_id)
    validate_relative_path(archive_name)
    if archive_name != f"{result_id}.jbrowse.zip" or not isinstance(artifacts_value, list):
        raise ManifestValidationError("Homarm archive or artifact inventory is invalid")
    artifacts = tuple(ArtifactRecord.from_json(item) for item in artifacts_value)
    paths = [item.path for item in artifacts]
    if len(paths) != len(set(paths)) or "run_metadata.json" in paths or archive_name in paths:
        raise ManifestValidationError("Homarm artifact inventory contains duplicate/self paths")
    policy = value.get("policy")
    if not isinstance(policy, dict) or "coverage_policy" not in policy:
        raise ManifestValidationError(
            "Homarm result lacks explicit descriptive-only coverage policy"
        )
    if (root / "policy.json").read_bytes() != canonical_json_bytes(cast(JsonValue, policy)):
        raise ManifestValidationError("Homarm policy.json does not match run metadata")
    created_at = value.get("created_at")
    if not isinstance(created_at, str):
        raise ManifestValidationError("Homarm created_at must be a string")
    validate_utc_timestamp(created_at)
    genome_sha = value.get("genome_manifest_sha256")
    if not isinstance(genome_sha, str) or not _SHA256.fullmatch(genome_sha):
        raise ManifestValidationError("Homarm genome manifest SHA-256 is invalid")
    actual: set[str] = set()
    for path in root.rglob("*"):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            raise ManifestValidationError(f"Homarm result contains a symlink: {relative}")
        if path.is_file():
            actual.add(relative)
    expected = set(paths) | {"run_metadata.json", archive_name}
    if actual != expected:
        raise ManifestValidationError(
            "Homarm result inventory mismatch; "
            f"missing={sorted(expected - actual)}, extra={sorted(actual - expected)}"
        )
    for record in artifacts:
        path = root / record.path
        if path.stat().st_size != record.bytes or sha256_file(path) != record.sha256:
            raise ManifestValidationError(f"Homarm result artifact mismatch: {record.path}")
    _validate_relative_config(root, root / "config.json")
    _validate_archive(root, result_id, archive_name, sorted(expected - {archive_name}))


def _artifact_inventory(root: Path) -> tuple[ArtifactRecord, ...]:
    roles = {
        "README.html": "readme",
        "README.txt": "readme",
        "alignments.sam": "alignment_evidence",
        "config.json": "jbrowse_config",
        "donors.fasta": "donor_fasta",
        "donors.fasta.fai": "donor_fai",
        "hits.tsv": "hit_table",
        "inputs": "submitted_input",
        "junctions.bedpe": "junction_bedpe",
        "local.template.jbrowse": "jbrowse_local_template",
        "minimap2.stderr": "alignment_stderr",
        "pairs.tsv": "pair_table",
        "placements.gff3": "placement_gff3",
        "policy.json": "alignment_policy",
        "reference.fasta": "reference_fasta",
        "reference.fasta.fai": "reference_fai",
        "resolve-local.cmd": "jbrowse_resolver",
        "resolve-local.ps1": "jbrowse_resolver",
        "resolve-local.sh": "jbrowse_resolver",
        "statuses.tsv": "status_table",
    }
    records: list[ArtifactRecord] = []
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        relative = path.relative_to(root).as_posix()
        top = PurePosixPath(relative).parts[0]
        records.append(artifact_record(root, relative, roles[top]))
    return tuple(records)


def _gff3_bytes(hits: Sequence[TerminalHit], references: Sequence[SequenceRecord]) -> bytes:
    lines = ["##gff-version 3"]
    lines.extend(f"##sequence-region {record.id} 1 {record.length}" for record in references)
    for hit in hits:
        terminal = (
            "both"
            if hit.reaches_left and hit.reaches_right
            else "left"
            if hit.reaches_left
            else "right"
            if hit.reaches_right
            else "neither"
        )
        attributes = ";".join(
            f"{key}={quote(value, safe=':@|+_.-')}"
            for key, value in {
                "ID": hit.hit_id,
                "Name": f"{hit.donor_id} {terminal} terminal hit",
                "alignment_class": hit.alignment_class,
                "donor_id": hit.donor_id,
                "query_interval": f"{hit.query_start}-{hit.query_end}",
                "terminal": terminal,
            }.items()
        )
        lines.append(
            "\t".join(
                (
                    hit.contig,
                    "CRISPR_Drawer",
                    "homology_arm_hit",
                    str(hit.reference_start + 1),
                    str(hit.reference_end),
                    str(hit.mapq),
                    hit.strand,
                    ".",
                    attributes,
                )
            )
        )
    return ("\n".join(lines) + "\n").encode()


def _bedpe_bytes(pairs: Sequence[CandidatePair], hits: Sequence[TerminalHit]) -> bytes:
    by_id = {hit.hit_id: hit for hit in hits}
    rows: list[dict[str, TsvScalar]] = []
    for pair in pairs:
        if not pair.compatible:
            continue
        left = by_id[pair.left_hit_id]
        right = by_id[pair.right_hit_id]
        rows.append(
            {
                "chrom1": left.contig,
                "start1": left.reference_start,
                "end1": left.reference_end,
                "chrom2": right.contig,
                "start2": right.reference_start,
                "end2": right.reference_end,
                "name": pair.pair_id,
                "strand1": left.strand,
                "strand2": right.strand,
            }
        )
    return stable_tsv_bytes(
        ("chrom1", "start1", "end1", "chrom2", "start2", "end2", "name", "strand1", "strand2"), rows
    )


def _jbrowse_config() -> JsonValue:
    return {
        "assemblies": [
            {
                "name": "selected-genome",
                "sequence": {
                    "adapter": {
                        "faiLocation": {"uri": "reference.fasta.fai"},
                        "fastaLocation": {"uri": "reference.fasta"},
                        "type": "IndexedFastaAdapter",
                    },
                    "trackId": "selected-genome-reference",
                    "type": "ReferenceSequenceTrack",
                },
            }
        ],
        "configuration": {"disableAnalytics": True},
        "defaultSession": {
            "id": "homarm-results",
            "name": "Homarm results",
            "views": [
                {
                    "id": "homarm-view",
                    "init": {"assembly": "selected-genome", "tracks": ["homarm-terminal-hits"]},
                    "type": "LinearGenomeView",
                }
            ],
        },
        "tracks": [
            {
                "adapter": {"gffLocation": {"uri": "placements.gff3"}, "type": "Gff3Adapter"},
                "assemblyNames": ["selected-genome"],
                "name": "Homarm terminal hits",
                "trackId": "homarm-terminal-hits",
                "type": "FeatureTrack",
            }
        ],
    }


def _cigar_spans(
    cigar: str, query_length: int, reverse: bool, line_number: int
) -> tuple[int, int, int]:
    tokens = [(int(length), operation) for length, operation in _CIGAR.findall(cigar)]
    if not tokens or "".join(f"{length}{operation}" for length, operation in tokens) != cigar:
        raise ToolExecutionError(f"SAM line {line_number}: malformed CIGAR {cigar!r}")
    leading = tokens[0][0] if tokens[0][1] in {"S", "H"} else 0
    trailing = tokens[-1][0] if tokens[-1][1] in {"S", "H"} else 0
    query_span = sum(length for length, operation in tokens if operation in {"M", "I", "=", "X"})
    reference_span = sum(
        length for length, operation in tokens if operation in {"M", "D", "N", "=", "X"}
    )
    if leading + query_span + trailing != query_length or query_span <= 0 or reference_span <= 0:
        raise ToolExecutionError(
            f"SAM line {line_number}: CIGAR does not reconcile with donor length"
        )
    query_start = trailing if reverse else leading
    query_end = query_length - leading if reverse else query_length - trailing
    return query_start, query_end, reference_span


def _sam_tags(fields: Sequence[str], line_number: int) -> dict[str, str]:
    result: dict[str, str] = {}
    for field in fields:
        if ":" not in field:
            raise ToolExecutionError(f"SAM line {line_number}: malformed header tag")
        key, value = field.split(":", 1)
        if key in result:
            raise ToolExecutionError(f"SAM line {line_number}: duplicate header tag {key}")
        result[key] = value
    return result


def _optional_sam_tags(fields: Sequence[str], line_number: int) -> dict[str, tuple[str, str]]:
    result: dict[str, tuple[str, str]] = {}
    for field in fields:
        parts = field.split(":", 2)
        if len(parts) != 3 or len(parts[0]) != 2:
            raise ToolExecutionError(f"SAM line {line_number}: malformed optional tag")
        if parts[0] in result:
            raise ToolExecutionError(f"SAM line {line_number}: duplicate optional tag {parts[0]}")
        result[parts[0]] = (parts[1], parts[2])
    return result


def _optional_int(tags: Mapping[str, tuple[str, str]], key: str, line_number: int) -> int | None:
    value = tags.get(key)
    if value is None:
        return None
    if value[0] != "i":
        raise ToolExecutionError(f"SAM line {line_number}: tag {key} is not integer")
    try:
        return int(value[1])
    except ValueError as error:
        raise ToolExecutionError(f"SAM line {line_number}: tag {key} is invalid") from error


def _interval_union_length(intervals: Sequence[tuple[int, int]]) -> int:
    ordered = sorted(intervals)
    total = 0
    start, end = ordered[0]
    for next_start, next_end in ordered[1:]:
        if next_start <= end:
            end = max(end, next_end)
        else:
            total += end - start
            start, end = next_start, next_end
    return total + end - start


def _safe_token(value: str) -> str:
    return value


def _validate_result_id(value: str) -> None:
    if not _RESULT_ID.fullmatch(value):
        raise InputValidationError(
            "result ID must be 1-64 lowercase letters, digits, dots, underscores, or hyphens"
        )


def _derived_result_id(path: Path, created_at: str) -> str:
    stem = re.sub(r"[^a-z0-9]+", "-", path.stem.lower()).strip("-") or "homarm"
    stamp = created_at.replace("-", "").replace(":", "").replace("T", "-").rstrip("Z")
    return f"{stem[:35]}-{stamp}-{uuid.uuid4().hex[:8]}"


def _snapshot_input(source: Path, destination: Path, max_bytes: int) -> None:
    if source.suffix.lower() in {".gb", ".gbk", ".genbank"}:
        raise InputValidationError("GenBank input is unsupported; supply complete-donor FASTA")
    if source.is_symlink() or not source.is_file():
        raise InputValidationError(f"input is not a regular file: {source}")
    if source.stat().st_size > max_bytes:
        raise InputValidationError(f"input exceeds configured maximum of {max_bytes} bytes")
    destination.write_bytes(source.read_bytes())


def _positive_environment_int(name: str, default: int) -> int:
    try:
        value = int(os.environ.get(name, str(default)))
    except ValueError as error:
        raise InputValidationError(f"{name} must be a positive integer") from error
    if value <= 0:
        raise InputValidationError(f"{name} must be a positive integer")
    return value


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
