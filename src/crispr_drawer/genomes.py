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
    SourceInfo,
    derive_capability_flags,
    validate_genome_id,
    validate_utc_timestamp,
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


class GenomeRegistry:
    def __init__(
        self,
        storage: StorageConfig,
        limits: GenomeLimits,
        bowtie: IndexBuilder,
    ) -> None:
        storage.validate()
        limits.validate()
        self.storage = storage
        self.limits = limits
        self.bowtie = bowtie

    @classmethod
    def from_environment(cls) -> GenomeRegistry:
        storage = StorageConfig.from_environment()
        limits = GenomeLimits(
            max_records=_positive_environment_int("CRISPR_DRAWER_MAX_GENOME_RECORDS", 10_000),
            max_total_bases=_positive_environment_int("CRISPR_DRAWER_MAX_GENOME_BASES", 50_000_000),
            max_input_bytes=_positive_environment_int("CRISPR_DRAWER_MAX_INPUT_BYTES", 100_000_000),
        )
        chopchop_home = Path(os.environ.get("CHOPCHOP_HOME", "/opt/chopchop"))
        return cls(storage, limits, BowtieIndexBuilder(chopchop_home))

    def add_upload(
        self,
        genome_id: str,
        display_name: str,
        fasta_path: Path,
        gff3_path: Path | None = None,
        created_at: str | None = None,
    ) -> Path:
        validate_genome_id(genome_id)
        if not display_name.strip() or len(display_name) > 200:
            raise InputValidationError("display name must contain 1-200 non-whitespace characters")
        timestamp = created_at or _utc_now()
        validate_utc_timestamp(timestamp)
        self.storage.scratch.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix=f"prepare-{genome_id}-", dir=self.storage.scratch))
        try:
            return self._prepare_and_publish(
                work, genome_id, display_name, fasta_path, gff3_path, timestamp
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

    def cleanup_staging(self) -> dict[str, tuple[str, ...]]:
        return {
            "genomes": cleanup_staging(self.storage.genomes),
            "results": cleanup_staging(self.storage.results),
        }

    def _prepare_and_publish(
        self,
        work: Path,
        genome_id: str,
        display_name: str,
        fasta_path: Path,
        gff3_path: Path | None,
        created_at: str,
    ) -> Path:
        original_fasta = work / "inputs" / "source.fasta"
        original_fasta.parent.mkdir(parents=True)
        normalized_fasta = work / "reference" / "reference.fasta"
        sequences = normalize_fasta(fasta_path, normalized_fasta, self.limits)
        shutil.copyfile(fasta_path, original_fasta)
        fai = work / "reference" / "reference.fasta.fai"
        write_fai(normalized_fasta, fai, sequences)

        original_gff3: Path | None = None
        if gff3_path is not None:
            validate_gff3(gff3_path, sequences, self.limits.max_input_bytes)
            original_gff3 = work / "inputs" / "source.gff3"
            shutil.copyfile(gff3_path, original_gff3)

        prefix_relative = f"indexes/bowtie/{genome_id}"
        prefix = work / prefix_relative
        stdout_path = work / "logs" / "bowtie-build.stdout"
        stderr_path = work / "logs" / "bowtie-build.stderr"
        self.bowtie.build(normalized_fasta, prefix, stdout_path, stderr_path)

        input_records = [artifact_record(work, "inputs/source.fasta", "upload_fasta")]
        if original_gff3 is not None:
            input_records.append(artifact_record(work, "inputs/source.gff3", "upload_gff3"))
        artifact_specs = [
            ("reference/reference.fasta", "normalized_fasta"),
            ("reference/reference.fasta.fai", "fasta_index"),
            ("logs/bowtie-build.stdout", "bowtie_stdout"),
            ("logs/bowtie-build.stderr", "bowtie_stderr"),
        ]
        artifact_specs.extend(
            (prefix_relative + suffix, "bowtie_index") for suffix in BOWTIE_SMALL_INDEX_SUFFIXES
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
            annotation_available=original_gff3 is not None,
        )
        manifest = GenomeManifest(
            genome_id=genome_id,
            display_name=display_name,
            created_at=created_at,
            source=SourceInfo.upload(fasta_path.name, gff3_path.name if gff3_path else None),
            inputs=tuple(input_records),
            sequences=sequences,
            artifacts=tuple(artifacts),
            tools={"bowtie_build": self.bowtie.version(), "crispr_drawer": __version__},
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
