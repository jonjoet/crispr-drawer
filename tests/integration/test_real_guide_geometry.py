"""Verify reader geometry against the supported patched-engine execution paths."""

import os
from pathlib import Path

import pytest

from crispr_drawer.bowtie import BowtieIndexBuilder
from crispr_drawer.config import StorageConfig
from crispr_drawer.fasta import GenomeLimits
from crispr_drawer.genomes import GenomeRegistry
from crispr_drawer.guide_exports import GuideWorkflow
from crispr_drawer.guide_results import load_guide_result
from crispr_drawer.guides import GuideDesigner, GuideLimits, GuideParameters
from crispr_drawer.selection_exports import selection_table
from crispr_drawer.selections import GuideSelection, SelectionStore
from crispr_drawer.serialization import canonical_json_bytes


@pytest.mark.parametrize("colon_ids", [False, True])
def test_real_engine_geometry_both_profiles_and_strands(tmp_path: Path, colon_ids: bool) -> None:
    # Expected inserts and reverse complements are literal, independent of geometry helpers.
    examples = {
        "cpf1": ("TTTAACGTCAGATCGTACGATCAGT", "ACTGATCGTACGATCTGACGTTAAA"),
        "cas9": ("ACGTCAGATCGTACGATCAGAGG", "CCTCTGATCGTACGATCTGACGT"),
    }
    genome_fasta = tmp_path / "genome.fasta"
    genome_fasta.write_text(
        (">reference:part:1\n" if colon_ids else ">reference\n")
        + "N" * 50
        + ("N" * 50).join(sequence for pair in examples.values() for sequence in pair)
        + "N" * 50
        + "\n"
    )
    storage = StorageConfig(
        tmp_path / "scratch", tmp_path / "genomes", tmp_path / "results", tmp_path / "selections"
    )
    chopchop = Path(os.environ["CHOPCHOP_HOME"])
    registry = GenomeRegistry(storage, GenomeLimits(), BowtieIndexBuilder(chopchop))
    registry.add_upload("geometry", "Geometry fixture", genome_fasta)
    genome = registry.resolve_for_guide_design("geometry")
    designer = GuideDesigner(
        storage.scratch,
        chopchop,
        Path(os.environ["CHOPCHOP_PYTHON"]),
        GuideLimits(),
        timeout_seconds=180,
    )
    observations = []
    forward_id = "forward:part:1" if colon_ids else "forward"
    reverse_id = "reverse:part:1" if colon_ids else "reverse"
    for enzyme, (forward, reverse) in examples.items():
        path = tmp_path / f"{enzyme}.fasta"
        path.write_text(
            f">{forward_id}\n{'G' * 10}{forward}{'G' * 10}\n"
            f">{reverse_id}\n{'G' * 10}{reverse}{'G' * 10}\n"
        )
        run = GuideWorkflow(designer, storage.results).run(
            path, genome, GuideParameters.defaults(enzyme), result_id=f"geometry-{enzyme}"
        )
        result = load_guide_result(run.directory)
        assert all(target.status == "succeeded" for target in result.targets)
        assert [t.target_id for t in result.targets] == [forward_id, reverse_id]
        assert all(t.original_fasta_id == t.target_id for t in result.targets)
        for target_id, strand in ((forward_id, "+"), (reverse_id, "-")):
            matches = [
                guide
                for guide in result.guides
                if guide.row.target_id == target_id
                and guide.row.start == 10
                and guide.row.sequence == forward
                and guide.row.strand == strand
            ]
            assert len(matches) == 1
            guide = matches[0]
            assert guide.row.location == f"{target_id}:11"
            assert guide.guide_id.startswith(target_id + "/")
            expected_spacer = (
                "ACGTCAGATCGTACGATCAGT" if enzyme == "cpf1" else "ACGTCAGATCGTACGATCAG"
            )
            assert guide.geometry.spacer_sequence == expected_spacer
            assert guide.geometry.pam_sequence == ("TTTA" if enzyme == "cpf1" else "AGG")
            assert guide.geometry.cut_positions is None
            observations.append(
                {
                    "enzyme": enzyme,
                    "target_id": target_id,
                    "guide_id": guide.guide_id,
                    "strand": strand,
                    "full_sequence": guide.row.sequence,
                    "spacer": guide.geometry.spacer_sequence,
                    "pam": guide.geometry.pam_sequence,
                    "pam_interval": list(guide.geometry.pam_interval),
                    "spacer_interval": list(guide.geometry.spacer_interval),
                    "cut_positions": None,
                    "cut_reason": guide.geometry.cut_unavailable_reason,
                }
            )
        for target in result.targets:
            ranks = [g.row.rank for g in result.guides if g.row.target_id == target.target_id]
            assert sorted(ranks) == list(range(1, len(ranks) + 1))
        loaded = SelectionStore(storage).save(GuideSelection.create(
            result, "original IDs", 1, tuple(o["guide_id"] for o in observations
                                            if o["enzyme"] == enzyme)
        ))
        assert {r["target_id"] for r in selection_table(loaded).rows} == {forward_id, reverse_id}
    (tmp_path / "geometry-observations.json").write_bytes(canonical_json_bytes(observations))
