import json
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

import crispr_drawer.homarm as homarm
from crispr_drawer.errors import InputValidationError, ManifestValidationError
from crispr_drawer.files import sha256_file
from crispr_drawer.genomes import VerifiedGuideArtifact, VerifiedHomarmGenome
from crispr_drawer.homarm import (
    MINIMAP2_VERSION,
    AlignmentExecution,
    HomarmPolicy,
    HomarmWorkflow,
    interpret_sam,
    validate_homarm_result_tree,
)
from crispr_drawer.models import SequenceRecord


def _record(sequence_id: str, length: int, *, circular: bool | None = None) -> SequenceRecord:
    return SequenceRecord(sequence_id, "", length, "a" * 64, circular=circular)


def _sam(path: Path, records: Sequence[str], *, reference_length: int = 50_000) -> Path:
    path.write_text(
        "@HD\tVN:1.6\tSO:unknown\n"
        f"@SQ\tSN:chr\tLN:{reference_length}\n" + "\n".join(records) + "\n",
        encoding="utf-8",
    )
    return path


def _row(
    donor: str,
    flag: int,
    position: int,
    mapq: int,
    cigar: str,
    *,
    contig: str = "chr",
    score: int = 100,
) -> str:
    return (
        f"{donor}\t{flag}\t{contig}\t{position}\t{mapq}\t{cigar}\t*\t0\t0\t*\t*"
        f"\tNM:i:0\tAS:i:{score}"
    )


def test_novel_payload_compatible_pair_ignores_low_descriptive_coverage(tmp_path: Path) -> None:
    sam = _sam(
        tmp_path / "evidence.sam",
        [
            _row("donor", 256, 101, 60, "100M900S"),
            _row("donor", 256, 201, 60, "900S100M"),
            _row("donor", 256, 20_001, 60, "400M600S"),
            _row("donor", 256, 20_401, 60, "600S400M"),
        ],
    )

    evidence = interpret_sam(
        sam, (_record("donor", 1_000),), (_record("chr", 50_000),), HomarmPolicy()
    )

    compatible = [pair for pair in evidence.pairs if pair.compatible]
    assert len(compatible) == 2
    assert compatible[0].descriptive_query_union_fraction == pytest.approx(0.2)
    assert compatible[1].descriptive_query_union_fraction == pytest.approx(0.8)
    assert [pair.compatible_rank for pair in compatible] == [1, 2]
    assert evidence.statuses[0].status == "multiple_compatible_pairs"
    assert evidence.statuses[0].selected_pair_id == compatible[0].pair_id


def test_incompatibilities_one_sided_partial_and_absent_remain_explicit(tmp_path: Path) -> None:
    sam = _sam(
        tmp_path / "evidence.sam",
        [
            _row("opposite", 0, 101, 60, "100M900S"),
            _row("opposite", 2064, 201, 60, "100M900S"),
            _row("left-only", 0, 301, 60, "100M900S"),
            _row("partial", 0, 501, 60, "400S200M400S"),
        ],
    )
    donors = tuple(_record(name, 1_000) for name in ("opposite", "left-only", "partial", "absent"))

    evidence = interpret_sam(sam, donors, (_record("chr", 50_000),), HomarmPolicy())

    status = {item.donor_id: item.status for item in evidence.statuses}
    assert status == {
        "opposite": "incompatible_terminal_evidence",
        "left-only": "left_terminal_only",
        "partial": "partial_nonterminal_only",
        "absent": "absent",
    }
    opposite_pairs = [pair for pair in evidence.pairs if pair.donor_id == "opposite"]
    assert opposite_pairs and opposite_pairs[0].reasons == ("opposite_strand",)


def test_reverse_order_and_circular_boundary_are_classified(tmp_path: Path) -> None:
    sam = _sam(
        tmp_path / "evidence.sam",
        [
            _row("linear", 0, 49_901, 60, "100M900S"),
            _row("linear", 2048, 1, 60, "900S100M"),
            _row("circular", 0, 49_901, 60, "100M900S"),
            _row("circular", 2048, 1, 60, "900S100M"),
        ],
    )
    donors = (_record("linear", 1_000), _record("circular", 1_000))
    linear = interpret_sam(sam, donors, (_record("chr", 50_000),), HomarmPolicy())
    circular = interpret_sam(sam, donors, (_record("chr", 50_000, circular=True),), HomarmPolicy())

    assert {status.donor_id: status.status for status in linear.statuses}[
        "linear"
    ] == "incompatible_terminal_evidence"
    circular_pair = next(
        pair for pair in circular.pairs if pair.donor_id == "circular" and pair.compatible
    )
    assert circular_pair.junction_kind == "circular_wrap"
    assert circular_pair.reference_separation == 0


def test_reverse_strand_query_coordinates_follow_original_donor_orientation(tmp_path: Path) -> None:
    sam = _sam(tmp_path / "evidence.sam", [_row("donor", 16, 101, 60, "100M900S")])
    evidence = interpret_sam(
        sam, (_record("donor", 1_000),), (_record("chr", 50_000),), HomarmPolicy()
    )
    hit = evidence.hits[0]
    assert (hit.query_start, hit.query_end) == (900, 1_000)
    assert not hit.reaches_left and hit.reaches_right


def test_contig_order_separation_and_single_segment_compatibility(tmp_path: Path) -> None:
    sam = tmp_path / "evidence.sam"
    sam.write_text(
        "@HD\tVN:1.6\tSO:unknown\n"
        "@SQ\tSN:chr\tLN:50000\n"
        "@SQ\tSN:other\tLN:50000\n"
        + "\n".join(
            (
                _row("cross", 0, 101, 60, "100M900S"),
                _row("cross", 2048, 201, 60, "900S100M", contig="other"),
                _row("reversed", 0, 501, 60, "100M900S"),
                _row("reversed", 2048, 101, 60, "900S100M"),
                _row("far", 0, 101, 60, "100M900S"),
                _row("far", 2048, 20_001, 60, "900S100M"),
                _row("exact", 0, 1_001, 60, "1000M"),
            )
        )
        + "\n",
        encoding="utf-8",
    )
    donors = tuple(_record(name, 1_000) for name in ("cross", "reversed", "far", "exact"))
    references = (_record("chr", 50_000), _record("other", 50_000))

    evidence = interpret_sam(sam, donors, references, HomarmPolicy())

    reasons = {
        pair.donor_id: pair.reasons for pair in evidence.pairs if pair.donor_id != "exact"
    }
    assert reasons == {
        "cross": ("cross_contig",),
        "reversed": ("reversed_order",),
        "far": ("excessive_separation",),
    }
    exact_pair = next(pair for pair in evidence.pairs if pair.donor_id == "exact")
    assert exact_pair.compatible
    assert exact_pair.left_hit_id == exact_pair.right_hit_id
    assert exact_pair.junction_kind == "single_segment"


@dataclass
class FakeAligner:
    calls: list[tuple[Path, Path]] = field(default_factory=list)

    def version(self) -> str:
        return MINIMAP2_VERSION

    def align(
        self,
        reference: Path,
        donors: Path,
        sam_path: Path,
        stderr_path: Path,
        policy: HomarmPolicy,
    ) -> AlignmentExecution:
        del policy
        self.calls.append((reference, donors))
        _sam(
            sam_path,
            [
                _row("novel", 0, 101, 60, "100M900S"),
                _row("novel", 2048, 201, 60, "900S100M"),
            ],
        )
        stderr_path.write_text("synthetic alignment\n", encoding="utf-8")
        return AlignmentExecution(("minimap2", "complete-donors"), 0, 0.25)


def _genome(tmp_path: Path) -> VerifiedHomarmGenome:
    root = tmp_path / "genome"
    root.mkdir()
    fasta = root / "reference.fasta"
    fai = root / "reference.fasta.fai"
    fasta.write_text(">chr\n" + "A" * 50_000 + "\n", encoding="utf-8")
    fai.write_text("chr\t50000\t5\t50000\t50001\n", encoding="utf-8")
    artifacts = tuple(
        VerifiedGuideArtifact(path, path.stat().st_size, sha256_file(path)) for path in (fasta, fai)
    )
    return VerifiedHomarmGenome(
        "genome", fasta, fai, "b" * 64, (_record("chr", 50_000),), artifacts
    )


def test_workflow_publishes_complete_deterministic_bundle(tmp_path: Path) -> None:
    donors = tmp_path / "submitted donors.fa"
    donors.write_text(">novel payload\n" + "A" * 1_000 + "\n", encoding="utf-8")
    aligner = FakeAligner()
    workflow = HomarmWorkflow(tmp_path / "scratch", tmp_path / "results", aligner)
    progress: list[str] = []

    run = workflow.run(
        donors,
        _genome(tmp_path),
        result_id="homarm-example",
        created_at="2026-08-05T12:00:00Z",
        progress=progress.append,
    )

    assert len(aligner.calls) == 1
    assert progress == [
        "validating complete-donor input",
        "running pinned minimap2",
        "classifying terminal evidence and ambiguity",
        "validating and publishing completed result",
        "completed",
    ]
    assert run.evidence.statuses[0].status == "unique_compatible_pair"
    validate_homarm_result_tree(run.directory)
    metadata = json.loads(run.metadata.read_text(encoding="utf-8"))
    assert "descriptive" in metadata["policy"]["coverage_policy"]
    assert "confidence" not in json.dumps(metadata).lower()
    assert metadata["source"]["name"] == "submitted donors.fa"
    assert (run.directory / "inputs" / "submitted-donors.fasta").read_bytes() == donors.read_bytes()
    assert (run.directory / "reference.fasta").is_file()
    assert (run.directory / "placements.gff3").is_file()
    assert (run.directory / "junctions.bedpe").is_file()
    with zipfile.ZipFile(run.archive) as handle:
        assert handle.namelist() == sorted(handle.namelist())
        assert "homarm-example.jbrowse/run_metadata.json" in handle.namelist()

    first_archive = run.archive.read_bytes()
    run.archive.unlink()
    homarm._write_deterministic_zip(run.directory, run.result_id)
    assert run.archive.read_bytes() == first_archive
    validate_homarm_result_tree(run.directory)


def test_validator_rejects_policy_metadata_divergence(tmp_path: Path) -> None:
    donors = tmp_path / "donors.fa"
    donors.write_text(">novel\n" + "A" * 1_000 + "\n", encoding="utf-8")
    run = HomarmWorkflow(tmp_path / "scratch", tmp_path / "results", FakeAligner()).run(
        donors,
        _genome(tmp_path),
        result_id="policy-check",
        created_at="2026-08-05T12:00:00Z",
    )
    policy = json.loads((run.directory / "policy.json").read_text(encoding="utf-8"))
    policy["terminal_reach_bases"] = 999
    (run.directory / "policy.json").write_text(
        json.dumps(policy, separators=(",", ":"), sort_keys=True) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ManifestValidationError, match="does not match run metadata"):
        validate_homarm_result_tree(run.directory)


def test_workflow_rejects_genbank_before_alignment(tmp_path: Path) -> None:
    donors = tmp_path / "donors.gbk"
    donors.write_text("LOCUS fake\n", encoding="utf-8")
    aligner = FakeAligner()

    with pytest.raises(InputValidationError, match="GenBank input is unsupported"):
        HomarmWorkflow(tmp_path / "scratch", tmp_path / "results", aligner).run(
            donors,
            _genome(tmp_path),
            result_id="genbank",
            created_at="2026-08-05T12:00:00Z",
        )
    assert aligner.calls == []
