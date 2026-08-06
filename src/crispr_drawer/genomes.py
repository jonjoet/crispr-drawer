"""Genome upload normalization, preparation, registry reads, and cleanup."""

from __future__ import annotations

import os
import shutil
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from crispr_drawer import __version__
from crispr_drawer.bowtie import BOWTIE_SMALL_INDEX_SUFFIXES, BowtieIndexBuilder, IndexBuilder
from crispr_drawer.config import StorageConfig
from crispr_drawer.errors import InputValidationError, ManifestValidationError
from crispr_drawer.fasta import FASTA_LINE_BASES, GenomeLimits, normalize_fasta, write_fai
from crispr_drawer.files import (
    artifact_record,
    read_manifest,
    sha256_file,
    verify_manifest_inventory,
    write_manifest,
)
from crispr_drawer.gff import validate_gff3
from crispr_drawer.models import (
    GenomeManifest,
    PreparationInfo,
    SequenceRecord,
    SourceInfo,
    derive_capability_flags,
    validate_genome_id,
    validate_utc_timestamp,
)
from crispr_drawer.ncbi import (
    NCBI_DATASETS_PROVIDER,
    AccessionFetcher,
    NcbiDatasetsClient,
    ProviderFile,
    validate_assembly_accession,
)
from crispr_drawer.publication import cleanup_staging, publish_tree


@dataclass(frozen=True, slots=True)
class RegistryIssue:
    entry_name: str
    message: str


@dataclass(frozen=True, slots=True)
class VerifiedGuideGenome:
    """Read-only, point-of-use-verified Bowtie view for guide design."""

    genome_id: str
    index_directory: Path
    index_name: str
    manifest_sha256: str
    index_artifacts: tuple[VerifiedGuideArtifact, ...]


@dataclass(frozen=True, slots=True)
class VerifiedGuideArtifact:
    path: Path
    bytes: int
    sha256: str


@dataclass(frozen=True, slots=True)
class VerifiedHomarmGenome:
    """Read-only, point-of-use-verified reference view for Homarm."""

    genome_id: str
    fasta_path: Path
    fai_path: Path
    manifest_sha256: str
    sequences: tuple[SequenceRecord, ...]
    reference_artifacts: tuple[VerifiedGuideArtifact, ...]


class GenomeRegistry:
    def __init__(
        self,
        storage: StorageConfig,
        limits: GenomeLimits,
        bowtie: IndexBuilder,
        accessions: AccessionFetcher | None = None,
    ) -> None:
        storage.validate()
        limits.validate()
        self.storage = storage
        self.limits = limits
        self.bowtie = bowtie
        self.accessions = accessions

    @classmethod
    def from_environment(cls) -> GenomeRegistry:
        storage = StorageConfig.from_environment()
        limits = GenomeLimits(
            max_records=_positive_environment_int("CRISPR_DRAWER_MAX_GENOME_RECORDS", 10_000),
            max_total_bases=_positive_environment_int("CRISPR_DRAWER_MAX_GENOME_BASES", 50_000_000),
            max_input_bytes=_positive_environment_int("CRISPR_DRAWER_MAX_INPUT_BYTES", 100_000_000),
        )
        chopchop_home = Path(os.environ.get("CHOPCHOP_HOME", "/opt/chopchop"))
        datasets_path = Path(os.environ.get("NCBI_DATASETS", "/usr/local/bin/datasets"))
        datasets_timeout = _positive_environment_int("CRISPR_DRAWER_NCBI_TIMEOUT_SECONDS", 900)
        return cls(
            storage,
            limits,
            BowtieIndexBuilder(chopchop_home),
            NcbiDatasetsClient(datasets_path, datasets_timeout),
        )

    def add_upload(
        self,
        genome_id: str,
        display_name: str,
        fasta_path: Path,
        gff3_path: Path | None = None,
        created_at: str | None = None,
    ) -> Path:
        _validate_identity(genome_id, display_name)
        timestamp = created_at or _utc_now()
        validate_utc_timestamp(timestamp)
        self.storage.scratch.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix=f"prepare-{genome_id}-", dir=self.storage.scratch))
        try:
            original_fasta = work / "inputs" / "source.fasta"
            original_gff3: Path | None = None
            input_files = [ProviderFile("inputs/source.fasta", "upload_fasta")]
            staged_inputs = [(fasta_path, original_fasta)]
            if gff3_path is not None:
                original_gff3 = work / "inputs" / "source.gff3"
                input_files.append(ProviderFile("inputs/source.gff3", "upload_gff3"))
                staged_inputs.append((gff3_path, original_gff3))
            return self._prepare_and_publish(
                work=work,
                genome_id=genome_id,
                display_name=display_name,
                fasta_path=fasta_path,
                gff3_path=gff3_path,
                created_at=timestamp,
                source=SourceInfo.upload(fasta_path.name, gff3_path.name if gff3_path else None),
                input_files=tuple(input_files),
                extra_artifact_files=(),
                extra_tools={},
                staged_inputs=tuple(staged_inputs),
            )
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def add_accession(
        self,
        accession: str,
        genome_id: str | None = None,
        display_name: str | None = None,
        created_at: str | None = None,
    ) -> Path:
        requested = validate_assembly_accession(accession)
        selected_id = genome_id or requested.lower()
        validate_genome_id(selected_id)
        if display_name is not None:
            _validate_identity(selected_id, display_name)
        timestamp = created_at or _utc_now()
        validate_utc_timestamp(timestamp)
        if self.accessions is None:
            raise InputValidationError("accession retrieval is not configured")
        self.storage.scratch.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix=f"fetch-{selected_id}-", dir=self.storage.scratch))
        try:
            fetched = self.accessions.fetch(requested, work, self.limits.max_input_bytes)
            canonical = validate_assembly_accession(fetched.canonical_accession)
            if canonical != requested:
                raise InputValidationError(
                    f"accession provider returned {canonical} for requested {requested}"
                )
            selected_name = display_name or fetched.default_display_name
            _validate_identity(selected_id, selected_name)
            source = SourceInfo(
                kind="accession",
                canonical_accession=canonical,
                provider=NCBI_DATASETS_PROVIDER,
                source_uri=fetched.source_uri,
                retrieved_at=timestamp,
                metadata=fetched.metadata,
            )
            return self._prepare_and_publish(
                work=work,
                genome_id=selected_id,
                display_name=selected_name,
                fasta_path=fetched.fasta_path,
                gff3_path=fetched.gff3_path,
                created_at=timestamp,
                source=source,
                input_files=fetched.input_files,
                extra_artifact_files=fetched.artifact_files,
                extra_tools={"ncbi_datasets": fetched.datasets_version},
                staged_inputs=(),
            )
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def list_ready(self) -> tuple[GenomeManifest, ...]:
        return self.scan_ready()[0]

    def scan_ready(self) -> tuple[tuple[GenomeManifest, ...], tuple[RegistryIssue, ...]]:
        if not self.storage.genomes.exists():
            return (), ()
        ready: list[GenomeManifest] = []
        issues: list[RegistryIssue] = []
        for path in sorted(self.storage.genomes.iterdir(), key=lambda item: item.name):
            if path.name.startswith("."):
                continue
            if path.is_symlink() or not path.is_dir():
                issues.append(RegistryIssue(path.name, "entry is not a regular directory"))
                continue
            try:
                manifest = self._inspect_path(path, verify_checksums=False)
            except (ManifestValidationError, OSError) as error:
                issues.append(RegistryIssue(path.name, str(error)))
                continue
            ready.append(manifest)
        return tuple(ready), tuple(issues)

    def inspect(self, genome_id: str) -> GenomeManifest:
        validate_genome_id(genome_id)
        path = self.storage.genomes / genome_id
        if path.is_symlink() or not path.is_dir():
            raise ManifestValidationError(f"ready genome does not exist: {genome_id}")
        return self._inspect_path(path)

    def resolve_for_guide_design(self, genome_id: str) -> VerifiedGuideGenome:
        """Verify the manifest and exact Bowtie artifacts without exposing registry mutation."""

        manifest = self.inspect(genome_id)
        root = self.storage.genomes / genome_id
        expected = {
            manifest.preparation.bowtie_index_prefix + suffix
            for suffix in BOWTIE_SMALL_INDEX_SUFFIXES
        }
        declared = {
            record.path: record
            for record in manifest.artifacts
            if record.role == "bowtie_index"
        }
        if not expected.issubset(declared):
            missing = sorted(expected - set(declared))
            raise ManifestValidationError(
                f"guide design requires declared Bowtie artifacts; missing={missing}"
            )
        prefix = root / manifest.preparation.bowtie_index_prefix
        artifacts = tuple(
            VerifiedGuideArtifact(root / path, declared[path].bytes, declared[path].sha256)
            for path in sorted(expected)
        )
        return VerifiedGuideGenome(
            manifest.genome_id,
            prefix.parent,
            prefix.name,
            sha256_file(root / "manifest.json"),
            artifacts,
        )

    def resolve_for_homarm(self, genome_id: str) -> VerifiedHomarmGenome:
        """Verify the exact normalized reference without exposing registry mutation."""

        manifest = self.inspect(genome_id)
        root = self.storage.genomes / genome_id
        expected_roles = {
            "reference/reference.fasta": "normalized_fasta",
            "reference/reference.fasta.fai": "fasta_index",
        }
        declared = {record.path: record for record in manifest.artifacts}
        for relative, role in expected_roles.items():
            record = declared.get(relative)
            if record is None or record.role != role:
                raise ManifestValidationError(
                    f"Homarm requires declared {role} artifact: {relative}"
                )
        artifacts = tuple(
            VerifiedGuideArtifact(
                root / relative,
                declared[relative].bytes,
                declared[relative].sha256,
            )
            for relative in expected_roles
        )
        return VerifiedHomarmGenome(
            genome_id=manifest.genome_id,
            fasta_path=artifacts[0].path,
            fai_path=artifacts[1].path,
            manifest_sha256=sha256_file(root / "manifest.json"),
            sequences=manifest.sequences,
            reference_artifacts=artifacts,
        )

    def cleanup_staging(self) -> dict[str, tuple[str, ...]]:
        return {
            "genomes": cleanup_staging(self.storage.genomes),
            "results": cleanup_staging(self.storage.results),
        }

    def _prepare_and_publish(
        self,
        *,
        work: Path,
        genome_id: str,
        display_name: str,
        fasta_path: Path,
        gff3_path: Path | None,
        created_at: str,
        source: SourceInfo,
        input_files: tuple[ProviderFile, ...],
        extra_artifact_files: tuple[ProviderFile, ...],
        extra_tools: dict[str, str],
        staged_inputs: tuple[tuple[Path, Path], ...],
    ) -> Path:
        normalized_fasta = work / "reference" / "reference.fasta"
        sequences = normalize_fasta(fasta_path, normalized_fasta, self.limits)
        fai = work / "reference" / "reference.fasta.fai"
        write_fai(normalized_fasta, fai, sequences)

        if gff3_path is not None:
            validate_gff3(gff3_path, sequences, self.limits.max_input_bytes)

        for source_path, destination_path in staged_inputs:
            destination_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source_path, destination_path)

        prefix_relative = f"indexes/bowtie/{genome_id}"
        prefix = work / prefix_relative
        stdout_path = work / "logs" / "bowtie-build.stdout"
        stderr_path = work / "logs" / "bowtie-build.stderr"
        self.bowtie.build(normalized_fasta, prefix, stdout_path, stderr_path)

        input_records = [
            artifact_record(work, item.relative_path, item.role) for item in input_files
        ]
        artifact_specs = [
            ("reference/reference.fasta", "normalized_fasta"),
            ("reference/reference.fasta.fai", "fasta_index"),
            ("logs/bowtie-build.stdout", "bowtie_stdout"),
            ("logs/bowtie-build.stderr", "bowtie_stderr"),
        ]
        artifact_specs.extend(
            (prefix_relative + suffix, "bowtie_index") for suffix in BOWTIE_SMALL_INDEX_SUFFIXES
        )
        artifact_specs.extend(
            (item.relative_path, item.role) for item in extra_artifact_files
        )
        artifacts = [artifact_record(work, path, role) for path, role in sorted(artifact_specs)]

        preparation = PreparationInfo(
            bowtie_index_prefix=prefix_relative,
            fasta_line_bases=FASTA_LINE_BASES,
            max_records=self.limits.max_records,
            max_total_bases=self.limits.max_total_bases,
            max_input_bytes=self.limits.max_input_bytes,
        )
        capabilities = derive_capability_flags(
            inputs=tuple(input_records),
            artifacts=tuple(artifacts),
            preparation=preparation,
            annotation_available=gff3_path is not None,
        )
        manifest = GenomeManifest(
            genome_id=genome_id,
            display_name=display_name,
            created_at=created_at,
            source=source,
            inputs=tuple(input_records),
            sequences=sequences,
            artifacts=tuple(artifacts),
            tools={
                "bowtie_build": self.bowtie.version(),
                "crispr_drawer": __version__,
                **extra_tools,
            },
            preparation=preparation,
            annotation_available=capabilities["annotations"],
            guide_design_available=capabilities["guide_design"],
            homarm_available=capabilities["homarm"],
        )
        write_manifest(work, manifest)
        verify_manifest_inventory(work, manifest)
        return publish_tree(work, self.storage.genomes, genome_id, _validate_published_tree)

    def _inspect_path(self, path: Path, *, verify_checksums: bool = True) -> GenomeManifest:
        manifest = read_manifest(path)
        if manifest.genome_id != path.name:
            raise ManifestValidationError(
                "manifest genome ID does not match its registry directory"
            )
        verify_manifest_inventory(path, manifest, verify_checksums=verify_checksums)
        return manifest


def _validate_published_tree(path: Path) -> None:
    manifest = read_manifest(path)
    verify_manifest_inventory(path, manifest)


def _validate_identity(genome_id: str, display_name: str) -> None:
    validate_genome_id(genome_id)
    if not display_name.strip() or len(display_name) > 200:
        raise InputValidationError("display name must contain 1-200 non-whitespace characters")


def _positive_environment_int(name: str, default: int) -> int:
    raw = os.environ.get(name, str(default))
    try:
        value = int(raw)
    except ValueError as error:
        raise InputValidationError(f"{name} must be a positive integer") from error
    if value <= 0:
        raise InputValidationError(f"{name} must be a positive integer")
    return value


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
