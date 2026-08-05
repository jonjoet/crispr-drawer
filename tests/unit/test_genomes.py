import json
from dataclasses import replace
from pathlib import Path

import pytest

from crispr_drawer.bowtie import BOWTIE_SMALL_INDEX_SUFFIXES
from crispr_drawer.config import StorageConfig
from crispr_drawer.errors import ManifestValidationError, PublicationError
from crispr_drawer.fasta import GenomeLimits
from crispr_drawer.files import write_manifest
from crispr_drawer.genomes import GenomeRegistry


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


def _registry(tmp_path: Path) -> GenomeRegistry:
    return GenomeRegistry(
        StorageConfig(tmp_path / "scratch", tmp_path / "genomes", tmp_path / "results"),
        GenomeLimits(max_records=10, max_total_bases=1_000, max_input_bytes=10_000),
        FakeIndexBuilder(),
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
