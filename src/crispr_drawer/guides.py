"""Pinned CHOPCHOP profiles, subprocess adapter, and sequential target orchestration."""

from __future__ import annotations

import csv
import io
import os
import re
import resource
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from types import MappingProxyType
from typing import Protocol, cast

from crispr_drawer.config import StorageConfig
from crispr_drawer.errors import InputValidationError, ToolExecutionError
from crispr_drawer.files import sha256_file
from crispr_drawer.genomes import VerifiedGuideGenome
from crispr_drawer.serialization import (
    JsonValue,
    TsvScalar,
    canonical_json_bytes,
    stable_tsv_bytes,
)

_TARGET_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]*\Z")
_DNA_IUPAC = frozenset("ACGTRYSWKMBDHVN")
_CHOPCHOP_FASTA_DNA = frozenset("ACGTN")
_SAFE_ENGINE_PATH = re.compile(r"[A-Za-z0-9_./:-]+\Z")
_IUPAC: Mapping[str, frozenset[str]] = {
    "A": frozenset("A"),
    "C": frozenset("C"),
    "G": frozenset("G"),
    "T": frozenset("T"),
    "R": frozenset("AG"),
    "Y": frozenset("CT"),
    "S": frozenset("CG"),
    "W": frozenset("AT"),
    "K": frozenset("GT"),
    "M": frozenset("AC"),
    "B": frozenset("CGT"),
    "D": frozenset("AGT"),
    "H": frozenset("ACT"),
    "V": frozenset("ACG"),
    "N": frozenset("ACGT"),
}


@dataclass(frozen=True, slots=True)
class EnzymeProfile:
    key: str
    label: str
    mode: int
    pam: str
    guide_length: int
    max_mismatches: int
    scoring_method: str


CPF1_PROFILE = EnzymeProfile("cpf1", "Cpf1 (Cas12a)", 3, "TTTM", 21, 3, "KIM_2018")
CAS9_PROFILE = EnzymeProfile("cas9", "Cas9", 1, "NGG", 20, 3, "DOENCH_2016")
PROFILES: Mapping[str, EnzymeProfile] = MappingProxyType(
    {
        CPF1_PROFILE.key: CPF1_PROFILE,
        CAS9_PROFILE.key: CAS9_PROFILE,
    }
)


@dataclass(frozen=True, slots=True)
class GuideParameters:
    profile: EnzymeProfile
    pam: str
    guide_length: int
    max_mismatches: int
    scoring_method: str

    @classmethod
    def defaults(cls, profile_key: str) -> GuideParameters:
        try:
            profile = PROFILES[profile_key]
        except KeyError as error:
            raise InputValidationError(f"unsupported enzyme profile: {profile_key}") from error
        return cls(
            profile=profile,
            pam=profile.pam,
            guide_length=profile.guide_length,
            max_mismatches=profile.max_mismatches,
            scoring_method=profile.scoring_method,
        )

    def validate(self) -> None:
        pam = self.pam.upper()
        if not pam or any(base not in _IUPAC for base in pam):
            raise InputValidationError("PAM must be a non-empty IUPAC DNA pattern")
        if not 0 <= self.max_mismatches <= 3:
            raise InputValidationError("maximum mismatches must be between 0 and 3")
        if self.guide_length <= 0:
            raise InputValidationError("guide length must be positive")
        if self.profile == CPF1_PROFILE:
            if self.scoring_method != "KIM_2018":
                raise InputValidationError("Cpf1 supports only the KIM_2018 scorer in version 1")
            if not pam_is_iupac_subset(pam, "TTTN"):
                raise InputValidationError(
                    "KIM_2018 requires a same-length PAM subset of TTTN"
                )
            if self.guide_length + len(pam) > 30:
                raise InputValidationError(
                    "KIM_2018 guide plus PAM cannot exceed its 30-base model body"
                )
        elif self.profile == CAS9_PROFILE:
            if self.scoring_method != "DOENCH_2016":
                raise InputValidationError("Cas9 supports only the DOENCH_2016 scorer in version 1")
            if not pam_is_iupac_subset(pam, "NGG"):
                raise InputValidationError(
                    "DOENCH_2016 requires a same-length PAM subset of NGG"
                )
        else:
            raise InputValidationError(f"unsupported enzyme profile: {self.profile.key}")

    @property
    def score_label(self) -> str:
        if self.scoring_method == "KIM_2018":
            return "CHOPCHOP KIM 2018 score"
        return "CHOPCHOP Doench 2016 score"

    def split_sequence(self, sequence: str) -> tuple[str, str]:
        """Return spacer and PAM from the engine's guide-oriented sequence."""
        if len(sequence) != self.guide_length + len(self.pam):
            raise InputValidationError("guide sequence length disagrees with recorded parameters")
        p = len(self.pam)
        if self.profile.key == "cpf1":
            return sequence[p:], sequence[:p]
        return sequence[:-p], sequence[-p:]

    def window_layout(self) -> dict[str, JsonValue]:
        if self.scoring_method == "KIM_2018":
            downstream = 34 - 4 - len(self.pam) - self.guide_length
            return {
                "downstream_context_bases": downstream,
                "pam_bases": len(self.pam),
                "protospacer_bases": self.guide_length,
                "total_bases": 34,
                "upstream_context_bases": 4,
            }
        return {
            "downstream_context_bases": 3,
            "pam_bases": 3,
            "protospacer_bases": self.guide_length,
            "total_bases": 30,
            "upstream_and_protospacer_bases": 24,
        }


def pam_is_iupac_subset(requested: str, supported: str) -> bool:
    requested = requested.upper()
    supported = supported.upper()
    if len(requested) != len(supported):
        return False
    try:
        return all(
            _IUPAC[left] <= _IUPAC[right]
            for left, right in zip(requested, supported, strict=True)
        )
    except KeyError:
        return False


@dataclass(frozen=True, slots=True)
class GuideLimits:
    max_records: int = 100
    max_total_bases: int = 400_000
    max_input_bytes: int = 2_000_000
    max_record_bases: int = 40_000

    def validate(self) -> None:
        if min(
            self.max_records,
            self.max_total_bases,
            self.max_input_bytes,
            self.max_record_bases,
        ) <= 0:
            raise InputValidationError("all guide target limits must be positive")


@dataclass(frozen=True, slots=True)
class TargetRecord:
    id: str
    description: str
    sequence: str


@dataclass(frozen=True, slots=True)
class GuideRow:
    target_id: str
    rank: int
    sequence: str
    location: str
    start: int
    end: int
    strand: str
    gc_percent: float
    self_complementarity: str
    score: float | None
    off_targets_mm0: str
    off_targets_mm1: str
    off_targets_mm2: str
    off_targets_mm3: str


@dataclass(frozen=True, slots=True)
class TargetGuideResult:
    target_id: str
    status: str
    rows: tuple[GuideRow, ...]
    error: str | None
    argv: tuple[str, ...] | None
    execution: CommandExecution | None
    raw_directory: Path


@dataclass(frozen=True, slots=True)
class GuideRun:
    work_directory: Path
    rows: tuple[GuideRow, ...]
    targets: tuple[TargetGuideResult, ...]
    combined_table: Path
    metadata: Path


GuideProgress = Callable[[int, int, str, str], None]


class CommandRunner(Protocol):
    def run(
        self,
        argv: Sequence[str],
        *,
        cwd: Path,
        environment: Mapping[str, str],
        stdout_path: Path,
        stderr_path: Path,
        timeout_seconds: int,
    ) -> CommandExecution: ...


@dataclass(frozen=True, slots=True)
class CommandExecution:
    return_code: int
    elapsed_seconds: float
    user_cpu_seconds: float
    system_cpu_seconds: float
    children_max_rss_kib: int

    def to_json(self) -> dict[str, JsonValue]:
        return {
            "children_max_rss_kib": self.children_max_rss_kib,
            "elapsed_seconds": round(self.elapsed_seconds, 6),
            "return_code": self.return_code,
            "system_cpu_seconds": round(self.system_cpu_seconds, 6),
            "user_cpu_seconds": round(self.user_cpu_seconds, 6),
        }


@dataclass(frozen=True, slots=True)
class SubprocessRunner:
    def run(
        self,
        argv: Sequence[str],
        *,
        cwd: Path,
        environment: Mapping[str, str],
        stdout_path: Path,
        stderr_path: Path,
        timeout_seconds: int,
    ) -> CommandExecution:
        before = resource.getrusage(resource.RUSAGE_CHILDREN)
        started = time.monotonic()
        try:
            with stdout_path.open("wb") as stdout_handle, stderr_path.open("wb") as stderr_handle:
                completed = subprocess.run(
                    list(argv),
                    check=False,
                    cwd=cwd,
                    env=dict(environment),
                    stdin=subprocess.DEVNULL,
                    stdout=stdout_handle,
                    stderr=stderr_handle,
                    timeout=timeout_seconds,
                )
        except subprocess.TimeoutExpired as error:
            raise ToolExecutionError(
                f"CHOPCHOP exceeded the {timeout_seconds}-second per-target timeout"
            ) from error
        except OSError as error:
            raise ToolExecutionError("CHOPCHOP could not be executed") from error
        after = resource.getrusage(resource.RUSAGE_CHILDREN)
        return CommandExecution(
            completed.returncode,
            time.monotonic() - started,
            after.ru_utime - before.ru_utime,
            after.ru_stime - before.ru_stime,
            after.ru_maxrss,
        )


@dataclass(frozen=True, slots=True)
class GuideDesigner:
    scratch_root: Path
    chopchop_home: Path
    python_executable: Path
    limits: GuideLimits
    runner: CommandRunner = SubprocessRunner()
    timeout_seconds: int = 900

    @classmethod
    def from_environment(cls) -> GuideDesigner:
        storage = StorageConfig.from_environment()
        chopchop_home = Path(os.environ.get("CHOPCHOP_HOME", "/opt/chopchop"))
        limits = GuideLimits(
            max_records=_positive_environment_int("CRISPR_DRAWER_MAX_TARGET_RECORDS", 100),
            max_total_bases=_positive_environment_int("CRISPR_DRAWER_MAX_TARGET_BASES", 400_000),
            max_input_bytes=_positive_environment_int(
                "CRISPR_DRAWER_MAX_TARGET_INPUT_BYTES", 2_000_000
            ),
            max_record_bases=_positive_environment_int(
                "CRISPR_DRAWER_MAX_TARGET_RECORD_BASES", 40_000
            ),
        )
        return cls(
            storage.scratch,
            chopchop_home,
            Path(os.environ.get("CHOPCHOP_PYTHON", "/usr/local/bin/python2.7")),
            limits,
        )

    @property
    def script(self) -> Path:
        return self.chopchop_home / "chopchop.runtime.py"

    def design(
        self,
        targets_path: Path,
        genome: VerifiedGuideGenome,
        parameters: GuideParameters,
        progress: GuideProgress | None = None,
    ) -> GuideRun:
        parameters.validate()
        self.limits.validate()
        targets = read_target_fasta(targets_path, self.limits)
        self._validate_runtime(genome)
        self.scratch_root.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix="guide-run-", dir=self.scratch_root))
        try:
            shutil.copyfile(targets_path, work / "submitted-targets.fasta")
            target_results_list: list[TargetGuideResult] = []
            for index, target in enumerate(targets, start=1):
                if progress is not None:
                    progress(index - 1, len(targets), target.id, "running")
                result = self._design_target(work, index, target, genome, parameters)
                target_results_list.append(result)
                if progress is not None:
                    progress(index, len(targets), target.id, result.status)
            target_results = tuple(target_results_list)
            rows = tuple(row for result in target_results for row in result.rows)
            combined_table = work / "combined-guides.tsv"
            combined_table.write_bytes(_combined_table_bytes(rows, parameters))
            metadata = work / "run_metadata.json"
            metadata.write_bytes(
                canonical_json_bytes(
                    _metadata_value(targets_path, genome, parameters, target_results)
                )
            )
            return GuideRun(work, rows, target_results, combined_table, metadata)
        except Exception:
            shutil.rmtree(work, ignore_errors=True)
            raise

    def _design_target(
        self,
        work: Path,
        index: int,
        target: TargetRecord,
        genome: VerifiedGuideGenome,
        parameters: GuideParameters,
    ) -> TargetGuideResult:
        raw = work / "raw" / f"{index:04d}-{_path_component(target.id)}"
        raw.mkdir(parents=True)
        target_path = raw / "target.fasta"
        # The pinned engine splits guide names on colons; each invocation has one target.
        engine_id = f"drawer_target_{index:04d}" if ":" in target.id else target.id
        _write_target(target_path, replace(target, id=engine_id))
        (raw / "target-id-map.json").write_bytes(canonical_json_bytes({
            "engine_target_id": engine_id, "target_id": target.id,
        }))
        unsupported = sorted(set(target.sequence) - _CHOPCHOP_FASTA_DNA)
        if unsupported:
            message = (
                "pinned CHOPCHOP target FASTA accepts only A/C/G/T/N; "
                f"found {''.join(unsupported)}"
            )
            (raw / "failure.txt").write_text(message + "\n", encoding="utf-8")
            return TargetGuideResult(target.id, "failed", (), message, None, None, raw)

        output = raw / "engine-output"
        output.mkdir()
        config_path = raw / "chopchop.config.json"
        config_path.write_bytes(canonical_json_bytes(self._engine_config(genome, output)))
        argv = self._argv(target_path, output, genome, parameters)
        (raw / "argv.json").write_bytes(
            canonical_json_bytes(cast(JsonValue, list(argv)))
        )
        stdout_path = raw / "stdout.tsv"
        stderr_path = raw / "stderr.log"
        environment = dict(os.environ)
        environment["CHOPCHOP_CONFIG"] = str(config_path)
        execution: CommandExecution | None = None
        try:
            execution = self.runner.run(
                argv,
                cwd=self.chopchop_home,
                environment=environment,
                stdout_path=stdout_path,
                stderr_path=stderr_path,
                timeout_seconds=self.timeout_seconds,
            )
            (raw / "execution.json").write_bytes(
                canonical_json_bytes(execution.to_json())
            )
            if execution.return_code != 0:
                raise ToolExecutionError(
                    f"CHOPCHOP exited with status {execution.return_code}"
                )
            rows = parse_chopchop_table(stdout_path, target.id, engine_target_id=engine_id)
            if not rows:
                diagnostic = stderr_path.read_text(encoding="utf-8", errors="replace").strip()
                raise ToolExecutionError(diagnostic or "CHOPCHOP returned no guide rows")
            return TargetGuideResult(
                target.id, "succeeded", rows, None, argv, execution, raw
            )
        except ToolExecutionError as error:
            message = str(error)
            (raw / "failure.txt").write_text(message + "\n", encoding="utf-8")
            if execution is None:
                (raw / "execution.json").write_bytes(
                    canonical_json_bytes({"error": message, "return_code": None})
                )
            return TargetGuideResult(
                target.id, "failed", (), message, argv, execution, raw
            )

    def _argv(
        self,
        target_path: Path,
        output: Path,
        genome: VerifiedGuideGenome,
        parameters: GuideParameters,
    ) -> tuple[str, ...]:
        return (
            str(self.python_executable),
            str(self.script),
            "-Target",
            str(target_path),
            "-F",
            "-G",
            genome.index_name,
            "-SC",
            "-scoringMethod",
            parameters.scoring_method,
            "-T",
            str(parameters.profile.mode),
            "-M",
            parameters.pam.upper(),
            "--maxMismatches",
            str(parameters.max_mismatches),
            "-g",
            str(parameters.guide_length),
            "-t",
            "WHOLE",
            "--rm1perfOff",
            "-o",
            str(output),
        )

    def _engine_config(
        self, genome: VerifiedGuideGenome, output: Path
    ) -> dict[str, JsonValue]:
        return {
            "PATH": {
                "BOWTIE": str(self.chopchop_home / "bowtie" / "bowtie"),
                "BOWTIE_INDEX_DIR": str(genome.index_directory),
                "GENE_TABLE_INDEX_DIR": str(output),
                "ISOFORMS_INDEX_DIR": str(output),
                "ISOFORMS_MT_DIR": str(output),
                "PRIMER3": str(self.chopchop_home / "primer3_core"),
                "TWOBITTOFA": str(self.chopchop_home / "twoBitToFa"),
                "TWOBIT_INDEX_DIR": str(output),
            },
            "THREADS": 1,
        }

    def _validate_runtime(self, genome: VerifiedGuideGenome) -> None:
        files = (
            ("CHOPCHOP Python", self.python_executable),
            ("patched CHOPCHOP runtime", self.script),
            ("pinned Bowtie", self.chopchop_home / "bowtie" / "bowtie"),
        )
        for label, path in files:
            if path.is_symlink() or not path.is_file():
                raise ToolExecutionError(f"{label} is missing: {path}")
            if not _SAFE_ENGINE_PATH.fullmatch(str(path)):
                raise ToolExecutionError(
                    f"{label} path contains characters unsafe for the pinned engine: {path}"
                )
        if genome.index_directory.is_symlink() or not genome.index_directory.is_dir():
            raise ToolExecutionError(
                f"Bowtie index directory is missing: {genome.index_directory}"
            )
        for label, path in (
            ("Bowtie index directory", genome.index_directory),
            ("scratch root", self.scratch_root),
        ):
            if not _SAFE_ENGINE_PATH.fullmatch(str(path)):
                raise ToolExecutionError(
                    f"{label} path contains characters unsafe for the pinned engine: {path}"
                )
        if len(genome.index_artifacts) != 6:
            raise ToolExecutionError("guide design requires exactly six verified Bowtie artifacts")
        for artifact in genome.index_artifacts:
            if artifact.path.is_symlink() or not artifact.path.is_file():
                raise ToolExecutionError(f"Bowtie artifact is missing: {artifact.path}")
            if artifact.path.stat().st_size != artifact.bytes:
                raise ToolExecutionError(f"Bowtie artifact size changed: {artifact.path}")
            if sha256_file(artifact.path) != artifact.sha256:
                raise ToolExecutionError(f"Bowtie artifact checksum changed: {artifact.path}")


def read_target_fasta(
    path: Path, limits: GuideLimits, *, data: bytes | None = None
) -> tuple[TargetRecord, ...]:
    limits.validate()
    if path.suffix.lower() in {".gb", ".gbk", ".genbank"}:
        raise InputValidationError("GenBank input is unsupported; supply target FASTA")
    if data is None and (path.is_symlink() or not path.is_file()):
        raise InputValidationError(f"target FASTA is not a regular file: {path}")
    if (len(data) if data is not None else path.stat().st_size) > limits.max_input_bytes:
        raise InputValidationError(
            f"target FASTA exceeds configured maximum of {limits.max_input_bytes} bytes"
        )

    records: list[TargetRecord] = []
    current_id: str | None = None
    current_description = ""
    chunks: list[str] = []
    seen: set[str] = set()
    total_bases = 0

    def flush() -> None:
        nonlocal total_bases
        if current_id is None:
            return
        sequence = "".join(chunks)
        if not sequence:
            raise InputValidationError(f"target FASTA record {current_id!r} has no sequence")
        invalid = sorted(set(sequence) - _DNA_IUPAC)
        if invalid:
            raise InputValidationError(
                f"target FASTA record {current_id!r} contains non-IUPAC DNA symbols: "
                f"{''.join(invalid)}"
            )
        if len(sequence) > limits.max_record_bases:
            raise InputValidationError(
                f"target FASTA record {current_id!r} exceeds {limits.max_record_bases} bases"
            )
        total_bases += len(sequence)
        if total_bases > limits.max_total_bases:
            raise InputValidationError(
                f"targets exceed configured maximum of {limits.max_total_bases} bases"
            )
        records.append(TargetRecord(current_id, current_description, sequence))

    try:
        with (
            io.StringIO(data.decode("utf-8"), newline=None)
            if data is not None
            else path.open("r", encoding="utf-8", newline=None)
        ) as handle:
            for line_number, raw_line in enumerate(handle, start=1):
                line = raw_line.strip()
                if not line:
                    continue
                if line.startswith(">"):
                    flush()
                    header = line[1:].strip()
                    if not header:
                        raise InputValidationError(
                            f"empty target FASTA header at line {line_number}"
                        )
                    parts = header.split(maxsplit=1)
                    candidate = parts[0]
                    if not _TARGET_ID.fullmatch(candidate):
                        raise InputValidationError(f"unsafe target FASTA ID: {candidate!r}")
                    if candidate in seen:
                        raise InputValidationError(f"duplicate target FASTA ID: {candidate}")
                    seen.add(candidate)
                    if len(seen) > limits.max_records:
                        raise InputValidationError(
                            f"targets exceed configured maximum of {limits.max_records} records"
                        )
                    current_id = candidate
                    current_description = parts[1] if len(parts) == 2 else ""
                    chunks = []
                elif current_id is None:
                    if line.startswith("LOCUS "):
                        raise InputValidationError(
                            "GenBank input is unsupported; supply target FASTA"
                        )
                    raise InputValidationError(
                        f"target sequence occurs before the first header at line {line_number}"
                    )
                else:
                    chunks.append(line.upper())
            flush()
    except UnicodeDecodeError as error:
        raise InputValidationError("target FASTA must be UTF-8 text") from error
    if not records:
        raise InputValidationError("target FASTA contains no records")
    return tuple(records)


def parse_chopchop_table(
    path: Path, target_id: str, *, engine_target_id: str | None = None
) -> tuple[GuideRow, ...]:
    try:
        text = path.read_text(encoding="utf-8", errors="strict")
    except (OSError, UnicodeError) as error:
        raise ToolExecutionError("CHOPCHOP result table is unreadable") from error
    lines = text.splitlines()
    header_index = next(
        (index for index, line in enumerate(lines) if line.startswith("Rank\tTarget sequence\t")),
        None,
    )
    if header_index is None:
        return ()
    reader = csv.DictReader(io.StringIO("\n".join(lines[header_index:]) + "\n"), delimiter="\t")
    rows: list[GuideRow] = []
    for raw in reader:
        if None in raw or "Efficiency" not in raw:
            raise ToolExecutionError("CHOPCHOP result table has an unexpected schema")
        efficiency = raw["Efficiency"]
        sequence = _table_value(raw, "Target sequence")
        location = _table_value(raw, "Genomic location")
        start, end = _target_interval(location, engine_target_id or target_id, len(sequence))
        if engine_target_id is not None and engine_target_id != target_id:
            location = f"{target_id}:{start + 1}"
        rows.append(
            GuideRow(
                target_id=target_id,
                rank=_table_int(raw, "Rank"),
                sequence=sequence,
                location=location,
                start=start,
                end=end,
                strand=_table_value(raw, "Strand"),
                gc_percent=_table_float(raw, "GC content (%)"),
                self_complementarity=_table_value(raw, "Self-complementarity"),
                score=None if efficiency == "NA" else _table_float(raw, "Efficiency"),
                off_targets_mm0=_table_value(raw, "MM0"),
                off_targets_mm1=_table_value(raw, "MM1"),
                off_targets_mm2=_table_value(raw, "MM2"),
                off_targets_mm3=_table_value(raw, "MM3"),
            )
        )
    return tuple(rows)


def table_fields(score_label: str, *, legacy: bool = False) -> tuple[str, ...]:
    return (
        "target_id",
        "rank",
        *(("target_sequence",) if legacy else ("spacer_sequence", "pam_sequence")),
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


def _combined_table_bytes(rows: Sequence[GuideRow], parameters: GuideParameters) -> bytes:
    parameters.validate()
    score_label = parameters.score_label
    fields = table_fields(score_label)
    values: list[dict[str, TsvScalar]] = []
    for row in rows:
        spacer, pam = parameters.split_sequence(row.sequence)
        values.append(
            {
                "target_id": row.target_id,
                "rank": row.rank,
                "spacer_sequence": spacer,
                "pam_sequence": pam,
                "target_location": row.location,
                "target_start_0": row.start,
                "target_end_0": row.end,
                "strand": row.strand,
                "gc_percent": row.gc_percent,
                "self_complementarity": row.self_complementarity,
                score_label: "NA" if row.score is None else f"{row.score:.2f}",
                "off_targets_mm0": row.off_targets_mm0,
                "off_targets_mm1": row.off_targets_mm1,
                "off_targets_mm2": row.off_targets_mm2,
                "off_targets_mm3": row.off_targets_mm3,
            }
        )
    return stable_tsv_bytes(fields, values)


def _metadata_value(
    targets_path: Path,
    genome: VerifiedGuideGenome,
    parameters: GuideParameters,
    results: Sequence[TargetGuideResult],
) -> JsonValue:
    return {
        "engine": "vendored JokingHero/chopchop a5638846852368ceb524241261fcfcf774942edf",
        "fixed_flags": ["-F", "-SC", "-t", "WHOLE", "--rm1perfOff"],
        "genome_id": genome.genome_id,
        "genome_manifest_sha256": genome.manifest_sha256,
        "guide_coordinates": "zero-based half-open on each submitted target record",
        "parameters": {
            "enzyme": parameters.profile.key,
            "guide_length": parameters.guide_length,
            "max_mismatches": parameters.max_mismatches,
            "pam": parameters.pam.upper(),
            "scoring_method": parameters.scoring_method,
            "scoring_window": parameters.window_layout(),
        },
        "score_label": parameters.score_label,
        "source_name": targets_path.name,
        "targets": [
            {
                "argv": list(result.argv) if result.argv is not None else None,
                "error": result.error,
                "execution": (
                    result.execution.to_json() if result.execution is not None else None
                ),
                "guide_count": len(result.rows),
                "status": result.status,
                "target_id": result.target_id,
            }
            for result in results
        ],
    }


def _write_target(path: Path, target: TargetRecord) -> None:
    header = f">{target.id}"
    if target.description:
        header += f" {target.description}"
    lines = [header]
    lines.extend(
        target.sequence[start : start + 60]
        for start in range(0, len(target.sequence), 60)
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def _path_component(value: str) -> str:
    return value.replace(":", "_")


def _table_value(row: Mapping[str, str | None], name: str) -> str:
    value = row.get(name)
    if value is None or value == "":
        raise ToolExecutionError(f"CHOPCHOP result row is missing {name!r}")
    return value


def _target_interval(location: str, target_id: str, sequence_length: int) -> tuple[int, int]:
    try:
        sequence_id, raw_start = location.rsplit(":", 1)
        start = int(raw_start) - 1
    except (ValueError, IndexError) as error:
        raise ToolExecutionError(
            f"CHOPCHOP genomic location is malformed: {location!r}"
        ) from error
    if sequence_id != target_id or start < 0:
        raise ToolExecutionError(
            f"CHOPCHOP genomic location does not match target {target_id!r}: {location!r}"
        )
    return start, start + sequence_length


def _table_int(row: Mapping[str, str | None], name: str) -> int:
    try:
        return int(_table_value(row, name))
    except ValueError as error:
        raise ToolExecutionError(f"CHOPCHOP result field {name!r} is not an integer") from error


def _table_float(row: Mapping[str, str | None], name: str) -> float:
    try:
        return float(_table_value(row, name))
    except ValueError as error:
        raise ToolExecutionError(f"CHOPCHOP result field {name!r} is not numeric") from error


def _positive_environment_int(name: str, default: int) -> int:
    raw = os.environ.get(name, str(default))
    try:
        value = int(raw)
    except ValueError as error:
        raise InputValidationError(f"{name} must be a positive integer") from error
    if value <= 0:
        raise InputValidationError(f"{name} must be a positive integer")
    return value
