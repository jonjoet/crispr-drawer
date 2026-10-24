import json
from dataclasses import replace
from pathlib import Path

import pytest

from crispr_drawer.bowtie import BOWTIE_SMALL_INDEX_SUFFIXES
from crispr_drawer.config import StorageConfig
from crispr_drawer.errors import ManifestValidationError, PublicationError, ToolExecutionError
from crispr_drawer.fasta import GenomeLimits
from crispr_drawer.files import write_manifest
from crispr_drawer.genomes import GenomeRegistry
from crispr_drawer.ncbi import FetchedAssembly, ProviderFile


class FakeIndexBuilder:
    def version(self) -> str:
        return "fake-bowtie-build 1"

    def build(
        self, reference: Path, prefix: Path, stdout_path: Path, stderr_path: Path
    ) -> tuple[Path, ...]:
        assert reference.read_text().startswith(">")
        prefix.parent.mkdir(parents=True, exist_ok=True)
        stdout_path.parent.mkdir(parents=True, exist_ok=True)
        stdout_path.write_text("built\n")
        stderr_path.write_text("")
        outputs = tuple(Path(str(prefix) + suffix) for suffix in BOWTIE_SMALL_INDEX_SUFFIXES)
        for output in outputs:
            output.write_bytes((output.name + "\n").encode())
        return outputs


class FakeAccessionFetcher:
    def fetch(self, accession: str, work: Path, max_input_bytes: int) -> FetchedAssembly:
        assert accession == "GCF_000005845.2"
        assert max_input_bytes == 10_000
        inputs = work / "inputs" / "ncbi"
        logs = work / "logs"
        inputs.mkdir(parents=True)
        logs.mkdir(parents=True)
        fasta = inputs / "genomic.fna"
        gff = inputs / "genomic.gff3"
        fasta.write_text(">chr1 chromosome\nacgtacgt\n", encoding="utf-8")
        gff.write_text("##gff-version 3\nchr1\tt\tgene\t1\t8\t.\t+\t.\tID=g1\n")
        (inputs / "assembly_data_report.jsonl").write_text("{}\n")
        (inputs / "dataset_catalog.json").write_text("{}\n")
        (logs / "ncbi-datasets.stdout").write_text("downloaded\n")
        (logs / "ncbi-datasets.stderr").write_text("")
        return FetchedAssembly(
            fasta_path=fasta,
            gff3_path=gff,
            canonical_accession=accession,
            default_display_name="Escherichia coli — ASM584v2 (GCF_000005845.2)",
            source_uri=f"https://www.ncbi.nlm.nih.gov/datasets/genome/{accession}/",
            metadata={
                "assembly_name": "ASM584v2",
                "datasets_version": "18.34.0",
                "organism_name": "Escherichia coli",
                "package_bytes": "123",
                "package_sha256": "a" * 64,
                "requested_accession": accession,
                "source_database": "REFSEQ",
            },
            input_files=(
                ProviderFile(
                    "inputs/ncbi/assembly_data_report.jsonl", "ncbi_assembly_report"
                ),
                ProviderFile("inputs/ncbi/dataset_catalog.json", "ncbi_dataset_catalog"),
                ProviderFile("inputs/ncbi/genomic.fna", "accession_fasta"),
                ProviderFile("inputs/ncbi/genomic.gff3", "accession_gff3"),
            ),
            artifact_files=(
                ProviderFile("logs/ncbi-datasets.stdout", "ncbi_datasets_stdout"),
                ProviderFile("logs/ncbi-datasets.stderr", "ncbi_datasets_stderr"),
            ),
            datasets_version="18.34.0",
        )


class FailingAccessionFetcher:
    def fetch(self, accession: str, work: Path, max_input_bytes: int) -> FetchedAssembly:
        del accession, max_input_bytes
        (work / "partial").write_text("not publishable")
        raise ToolExecutionError("provider unavailable")


def _registry(tmp_path: Path) -> GenomeRegistry:
    return GenomeRegistry(
        StorageConfig(tmp_path / "scratch", tmp_path / "genomes", tmp_path / "results"),
        GenomeLimits(max_records=10, max_total_bases=1_000, max_input_bytes=10_000),
        FakeIndexBuilder(),
    )


def _fetch_registry(tmp_path: Path, fetcher: object | None = None) -> GenomeRegistry:
    return GenomeRegistry(
        StorageConfig(tmp_path / "scratch", tmp_path / "genomes", tmp_path / "results"),
        GenomeLimits(max_records=10, max_total_bases=1_000, max_input_bytes=10_000),
        FakeIndexBuilder(),
        fetcher if fetcher is not None else FakeAccessionFetcher(),  # type: ignore[arg-type]
    )


def _fasta(tmp_path: Path) -> Path:
    path = tmp_path / "upload.fa"
    path.write_text(">chr1 chromosome\nacgtacgt\n", encoding="utf-8")
    return path


def test_upload_publishes_strict_ready_manifest_and_artifacts(tmp_path: Path) -> None:
    registry = _registry(tmp_path)
    fasta = _fasta(tmp_path)
    gff = tmp_path / "annotation.gff3"
    gff.write_text("##gff-version 3\nchr1\tt\tgene\t1\t8\t.\t+\t.\tID=g1\n")

    published = registry.add_upload(
        "test-genome", "Test genome", fasta, gff, "2026-08-05T12:00:00Z"
    )
    manifest = registry.inspect("test-genome")

    assert published == registry.storage.genomes / "test-genome"
    assert manifest.state == "ready"
    assert manifest.annotation_available is True
    assert manifest.sequences[0].id == "chr1"
    assert (published / "inputs/source.fasta").read_bytes() == fasta.read_bytes()
    assert (published / "reference/reference.fasta").read_text().endswith("ACGTACGT\n")
    assert len([record for record in manifest.artifacts if record.role == "bowtie_index"]) == 6
    assert manifest.capability_flags() == {
        "annotations": True,
        "guide_design": True,
        "homarm": True,
    }
    assert registry.list_ready() == (manifest,)
    assert list(registry.storage.scratch.iterdir()) == []


def test_accession_and_upload_converge_on_normalization_and_preparation(tmp_path: Path) -> None:
    accession_registry = _fetch_registry(tmp_path / "accession")
    uploaded_registry = _registry(tmp_path / "upload")

    fetched = accession_registry.add_accession(
        "gcf_000005845.2", created_at="2026-08-05T12:00:00Z"
    )
    uploaded = uploaded_registry.add_upload(
        "gcf_000005845.2",
        "Upload",
        fetched / "inputs/ncbi/genomic.fna",
        fetched / "inputs/ncbi/genomic.gff3",
        "2026-08-05T12:00:00Z",
    )
    fetched_manifest = accession_registry.inspect("gcf_000005845.2")
    uploaded_manifest = uploaded_registry.inspect("gcf_000005845.2")

    assert (fetched / "reference/reference.fasta").read_bytes() == (
        uploaded / "reference/reference.fasta"
    ).read_bytes()
    assert fetched_manifest.sequences == uploaded_manifest.sequences
    assert fetched_manifest.capability_flags() == uploaded_manifest.capability_flags()
    assert fetched_manifest.source.kind == "accession"
    assert fetched_manifest.source.canonical_accession == "GCF_000005845.2"
    assert fetched_manifest.source.provider == "NCBI Datasets"
    assert fetched_manifest.tools["ncbi_datasets"] == "18.34.0"
    assert {record.role for record in fetched_manifest.inputs} >= {
        "accession_fasta",
        "accession_gff3",
        "ncbi_assembly_report",
        "ncbi_dataset_catalog",
    }
    assert list(accession_registry.storage.scratch.iterdir()) == []


def test_upload_accepts_circular_gff_and_preserves_original_bytes(tmp_path: Path) -> None:
    registry = _registry(tmp_path)
    gff = tmp_path / "circular.gff3"
    content = (
        b"##gff-version 3\nchr1\tt\tregion\t1\t8\t.\t+\t.\tIs_circular=true\n"
        b"chr1\tt\tpseudogene\t7\t10\t.\t+\t.\tID=wrapped\n"
    )
    gff.write_bytes(content)
    published = registry.add_upload(
        "circular", "Circular", _fasta(tmp_path), gff, "2026-10-24T00:00:00Z"
    )
    assert registry.inspect("circular").state == "ready"
    assert (published / "inputs/source.gff3").read_bytes() == content


def test_accession_failure_never_publishes_or_leaves_scratch(tmp_path: Path) -> None:
    registry = _fetch_registry(tmp_path, FailingAccessionFetcher())

    with pytest.raises(ToolExecutionError, match="provider unavailable"):
        registry.add_accession("GCF_000005845.2")

    assert registry.list_ready() == ()
    assert list(registry.storage.scratch.iterdir()) == []
    assert not registry.storage.genomes.exists()


def test_existing_id_is_never_overwritten(tmp_path: Path) -> None:
    registry = _registry(tmp_path)
    fasta = _fasta(tmp_path)
    first = registry.add_upload("same", "First", fasta, created_at="2026-08-05T12:00:00Z")
    original = (first / "manifest.json").read_bytes()

    with pytest.raises(PublicationError, match="already exists"):
        registry.add_upload("same", "Second", fasta, created_at="2026-08-05T12:00:01Z")
    assert (first / "manifest.json").read_bytes() == original
    assert list((registry.storage.genomes / ".staging").iterdir()) == []


def test_tampered_or_hidden_directories_are_not_selectable(tmp_path: Path) -> None:
    registry = _registry(tmp_path)
    fasta = _fasta(tmp_path)
    published = registry.add_upload("ready", "Ready", fasta, created_at="2026-08-05T12:00:00Z")
    (registry.storage.genomes / ".partial").mkdir()
    manifest = registry.inspect("ready")
    reference = published / "reference/reference.fasta"
    reference.write_bytes(reference.read_bytes().replace(b"ACGTACGT", b"AAAAAAAA"))

    assert registry.list_ready() == (manifest,)
    with pytest.raises(ManifestValidationError, match="checksum mismatch"):
        registry.inspect("ready")


def test_capabilities_are_derived_at_write_and_trusted_at_read(tmp_path: Path) -> None:
    registry = _registry(tmp_path)
    registry.add_upload(
        "capabilities", "Capabilities", _fasta(tmp_path), created_at="2026-08-05T12:00:00Z"
    )
    manifest = registry.inspect("capabilities")
    degraded = replace(
        manifest,
        guide_design_available=False,
        artifacts=tuple(
            record
            for record in manifest.artifacts
            if not (record.role == "bowtie_index" and record.path.endswith(".1.ebwt"))
        ),
    )
    encoded = degraded.to_json()

    assert encoded["capabilities"] == {
        "annotations": False,
        "guide_design": False,
        "homarm": True,
    }
    assert type(manifest).from_json(encoded) == degraded

    inconsistent = replace(degraded, guide_design_available=True)
    assert type(manifest).from_json(inconsistent.to_json()) == inconsistent
    invalid_root = tmp_path / "invalid-manifest"
    invalid_root.mkdir()
    with pytest.raises(ManifestValidationError, match="declared artifact set"):
        write_manifest(invalid_root, inconsistent)


def test_cleanup_covers_both_durable_volumes(tmp_path: Path) -> None:
    registry = _registry(tmp_path)
    for root in (registry.storage.genomes, registry.storage.results):
        (root / ".staging" / "orphan").mkdir(parents=True)
    assert registry.cleanup_staging() == {"genomes": ("orphan",), "results": ("orphan",)}


def test_unknown_manifest_field_is_rejected_and_not_listed(tmp_path: Path) -> None:
    registry = _registry(tmp_path)
    published = registry.add_upload(
        "strict", "Strict", _fasta(tmp_path), created_at="2026-08-05T12:00:00Z"
    )
    manifest_path = published / "manifest.json"
    value = json.loads(manifest_path.read_text())
    value["unexpected"] = True
    manifest_path.write_text(json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n")

    ready, issues = registry.scan_ready()
    assert ready == ()
    assert len(issues) == 1
    assert issues[0].entry_name == "strict"
    assert "keys mismatch" in issues[0].message
    assert registry.list_ready() == ()
    with pytest.raises(ManifestValidationError, match="keys mismatch"):
        registry.inspect("strict")


def test_repeat_preparation_produces_identical_published_bytes(tmp_path: Path) -> None:
    fasta = _fasta(tmp_path)
    published: list[Path] = []
    for name in ("run-one", "run-two"):
        registry = _registry(tmp_path / name)
        published.append(
            registry.add_upload(
                "deterministic",
                "Deterministic",
                fasta,
                created_at="2026-08-05T12:00:00Z",
            )
        )

    snapshots = [
        {
            path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob("*")
            if path.is_file()
        }
        for root in published
    ]
    assert snapshots[0] == snapshots[1]


def test_guide_resolution_verifies_point_of_use_artifacts_not_capability_flag(
    tmp_path: Path,
) -> None:
    registry = _registry(tmp_path)
    published = registry.add_upload(
        "guide-ready", "Guide ready", _fasta(tmp_path), created_at="2026-08-05T12:00:00Z"
    )

    resolved = registry.resolve_for_guide_design("guide-ready")

    assert resolved.genome_id == "guide-ready"
    assert resolved.index_directory == published / "indexes/bowtie"
    assert resolved.index_name == "guide-ready"
    assert len(resolved.index_artifacts) == 6
    assert len(resolved.manifest_sha256) == 64

    index = published / "indexes/bowtie/guide-ready.1.ebwt"
    original = index.read_bytes()
    index.write_bytes(b"X" * len(original))
    with pytest.raises(ManifestValidationError, match="checksum mismatch"):
        registry.resolve_for_guide_design("guide-ready")
