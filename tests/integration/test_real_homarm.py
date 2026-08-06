import random
from dataclasses import replace
from pathlib import Path

from crispr_drawer.bowtie import BowtieIndexBuilder
from crispr_drawer.config import StorageConfig
from crispr_drawer.fasta import GenomeLimits, normalize_fasta, write_fai
from crispr_drawer.files import sha256_file
from crispr_drawer.genomes import GenomeRegistry, VerifiedGuideArtifact, VerifiedHomarmGenome
from crispr_drawer.homarm import HomarmWorkflow, Minimap2Aligner, validate_homarm_result_tree


def _dna(seed: int, length: int) -> str:
    generator = random.Random(seed)
    return "".join(generator.choice("ACGT") for _ in range(length))


def _reverse_complement(sequence: str) -> str:
    return sequence.translate(str.maketrans("ACGT", "TGCA"))[::-1]


def _diverge(sequence: str, every: int = 50) -> str:
    changes = {"A": "C", "C": "G", "G": "T", "T": "A"}
    return "".join(
        changes[base] if index % every == 0 else base
        for index, base in enumerate(sequence)
    )


def test_real_minimap2_complete_donor_matrix_and_registry_immutability(
    tmp_path: Path,
) -> None:
    left = _dna(1, 300)
    right = _dna(2, 300)
    payload = _dna(3, 3_000)
    intended = left + right
    inverted = _reverse_complement(intended)
    isolated_left = left
    reference = (
        _dna(10, 2_000)
        + intended
        + _dna(11, 15_000)
        + inverted
        + _dna(12, 15_000)
        + isolated_left
        + _dna(13, 2_000)
    )
    reference_path = tmp_path / "reference.fa"
    reference_path.write_text(f">chr\n{reference}\n", encoding="utf-8")
    donor_path = tmp_path / "donors.fa"
    donor_path.write_text(
        (
            f">novel-payload\n{left}{payload}{right}\n"
            f">left-only\n{left}{_dna(20, 3_300)}\n"
            f">absent\n{_dna(21, 3_600)}\n"
        ),
        encoding="utf-8",
    )
    storage = StorageConfig(tmp_path / "scratch", tmp_path / "genomes", tmp_path / "results")
    registry = GenomeRegistry(
        storage,
        GenomeLimits(max_records=10, max_total_bases=100_000, max_input_bytes=200_000),
        BowtieIndexBuilder(Path("/opt/chopchop")),
    )
    published = registry.add_upload(
        "homarm-fixture",
        "M4 intended and inverted complete-donor fixture",
        reference_path,
        created_at="2026-08-05T12:00:00Z",
    )
    manifest = registry.inspect("homarm-fixture")
    before = {
        record.path: sha256_file(published / record.path)
        for record in (*manifest.inputs, *manifest.artifacts)
    }

    run = HomarmWorkflow(
        storage.scratch,
        storage.results,
        Minimap2Aligner(timeout_seconds=180),
    ).run(
        donor_path,
        registry.resolve_for_homarm("homarm-fixture"),
        result_id="real-homarm",
        created_at="2026-08-05T12:00:00Z",
    )

    statuses = {status.donor_id: status for status in run.evidence.statuses}
    assert statuses["novel-payload"].status == "multiple_compatible_pairs"
    assert statuses["novel-payload"].compatible_count >= 2
    assert statuses["left-only"].status == "left_terminal_only"
    assert statuses["absent"].status == "absent"
    novel_pairs = [
        pair for pair in run.evidence.pairs if pair.donor_id == "novel-payload" and pair.compatible
    ]
    assert {pair.strand for pair in novel_pairs} == {"+", "-"}
    assert all(pair.descriptive_query_union_fraction < 0.25 for pair in novel_pairs)
    assert any(hit.alignment_class == "supplementary" for hit in run.evidence.hits)
    assert any(hit.alignment_class == "secondary" for hit in run.evidence.hits)
    validate_homarm_result_tree(run.directory)

    after_manifest = registry.inspect("homarm-fixture")
    after = {
        record.path: sha256_file(published / record.path)
        for record in (*after_manifest.inputs, *after_manifest.artifacts)
    }
    assert after == before


def test_real_minimap2_arm_and_circular_policy_matrix(tmp_path: Path) -> None:
    long_left, long_right = _dna(30, 400), _dna(31, 400)
    short_left, short_right = _dna(32, 80), _dna(33, 80)
    diverged_left, diverged_right = _dna(34, 300), _dna(35, 300)
    repeat_left, repeat_right = _dna(36, 250), _dna(37, 250)
    circular_left, circular_right = _dna(38, 300), _dna(39, 300)
    unrelated_left, unrelated_right = _dna(47, 250), _dna(48, 250)
    matrix_reference = (
        unrelated_left
        + _dna(40, 1_000)
        + long_left
        + long_right
        + _dna(41, 2_000)
        + short_left
        + short_right
        + _dna(42, 2_000)
        + diverged_left
        + diverged_right
        + _dna(43, 2_000)
        + repeat_left
        + repeat_right
        + _dna(44, 12_000)
        + repeat_left
        + repeat_right
        + _dna(45, 1_000)
        + unrelated_right
    )
    circular_reference = circular_right + _dna(46, 8_000) + circular_left
    source = tmp_path / "matrix-reference.fa"
    source.write_text(
        f">matrix\n{matrix_reference}\n>circle\n{circular_reference}\n",
        encoding="utf-8",
    )
    normalized = tmp_path / "reference.fasta"
    records = normalize_fasta(
        source,
        normalized,
        GenomeLimits(max_records=10, max_total_bases=100_000, max_input_bytes=200_000),
    )
    records = tuple(replace(record, circular=record.id == "circle") for record in records)
    fai = tmp_path / "reference.fasta.fai"
    write_fai(normalized, fai, records)
    artifacts = tuple(
        VerifiedGuideArtifact(path, path.stat().st_size, sha256_file(path))
        for path in (normalized, fai)
    )
    genome = VerifiedHomarmGenome(
        "matrix",
        normalized,
        fai,
        "c" * 64,
        records,
        artifacts,
    )
    donors = tmp_path / "matrix-donors.fa"
    donors.write_text(
        (
            f">long-large-payload\n{long_left}{_dna(50, 8_000)}{long_right}\n"
            f">short-arms\n{short_left}{_dna(51, 1_000)}{short_right}\n"
            f">diverged-arms\n{_diverge(diverged_left)}{_dna(52, 2_000)}"
            f"{_diverge(diverged_right)}\n"
            f">repetitive-arms\n{repeat_left}{_dna(53, 2_000)}{repeat_right}\n"
            f">circular-boundary\n{circular_left}{_dna(54, 2_000)}{circular_right}\n"
            f">unrelated-terminals\n{unrelated_left}{_dna(55, 2_000)}{unrelated_right}\n"
        ),
        encoding="utf-8",
    )

    run = HomarmWorkflow(
        tmp_path / "scratch",
        tmp_path / "results",
        Minimap2Aligner(timeout_seconds=180),
    ).run(
        donors,
        genome,
        result_id="policy-matrix",
        created_at="2026-08-05T12:00:00Z",
    )

    statuses = {status.donor_id: status for status in run.evidence.statuses}
    assert statuses["long-large-payload"].compatible_count == 1
    assert statuses["short-arms"].compatible_count == 1
    assert statuses["diverged-arms"].compatible_count == 1
    assert statuses["repetitive-arms"].compatible_count >= 2
    assert statuses["repetitive-arms"].repetitive
    assert statuses["unrelated-terminals"].status == "incompatible_terminal_evidence"
    assert any(
        "excessive_separation" in pair.reasons
        for pair in run.evidence.pairs
        if pair.donor_id == "unrelated-terminals"
    )
    circular_pairs = [
        pair
        for pair in run.evidence.pairs
        if pair.donor_id == "circular-boundary" and pair.compatible
    ]
    assert len(circular_pairs) == 1
    assert circular_pairs[0].junction_kind == "circular_wrap"
    assert all(
        pair.descriptive_query_union_fraction < 0.5
        for pair in run.evidence.pairs
        if pair.compatible
    )
