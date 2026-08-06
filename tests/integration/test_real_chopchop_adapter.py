import csv
import json
import os
from pathlib import Path

from crispr_drawer.bowtie import BowtieIndexBuilder
from crispr_drawer.config import StorageConfig
from crispr_drawer.fasta import GenomeLimits
from crispr_drawer.files import sha256_file
from crispr_drawer.genomes import GenomeRegistry
from crispr_drawer.guide_exports import GuideWorkflow, validate_guide_result_tree
from crispr_drawer.guides import GuideDesigner, GuideLimits, GuideParameters

_KIM_FIXTURES = Path(__file__).parents[1] / "fixtures" / "kim"


def _legacy_integer_score(score: float) -> str:
    return f"{score:.0f}"


def test_real_engine_closes_registry_artifacts_and_isolates_targets(tmp_path: Path) -> None:
    pam_sites = {
        "TTTA": "ACGTACGTACGTACGTACGTA",
        "TTTC": "TGCATGCATGCATGCATGCAT",
        "TTTG": "GATCGATCGATCGATCGATCG",
        "TTTT": "CATGCATGCATGCATGCATGC",
    }
    cpf1_target = "G" * 15 + "".join(
        pam + protospacer + "G" * 12 for pam, protospacer in pam_sites.items()
    )
    boundary_target = "TTTA" + "TGCATGCATGCATGCATGCAT" + "C" * 10
    doench_window = "ACCTATCGATGCTGATGCTAGATAAGGTTG"
    reference = cpf1_target + "N" * 80 + boundary_target + "N" * 80 + doench_window
    genome_fasta = tmp_path / "genome.fa"
    genome_fasta.write_text(">chromosome\n" + reference + "\n", encoding="utf-8")
    storage = StorageConfig(tmp_path / "scratch", tmp_path / "genomes", tmp_path / "results")
    chopchop_home = Path(os.environ["CHOPCHOP_HOME"])
    registry = GenomeRegistry(
        storage,
        GenomeLimits(max_records=10, max_total_bases=10_000, max_input_bytes=20_000),
        BowtieIndexBuilder(chopchop_home),
    )
    published = registry.add_upload(
        "closure", "M2 artifact closure", genome_fasta, created_at="2026-08-05T12:00:00Z"
    )
    manifest = registry.inspect("closure")
    before = {
        record.path: sha256_file(published / record.path)
        for record in (*manifest.inputs, *manifest.artifacts)
    }
    genome = registry.resolve_for_guide_design("closure")
    designer = GuideDesigner(
        storage.scratch,
        chopchop_home,
        Path(os.environ["CHOPCHOP_PYTHON"]),
        GuideLimits(10, 10_000, 20_000, 5_000),
        timeout_seconds=180,
    )

    cpf1_input = tmp_path / "cpf1-targets.fa"
    cpf1_input.write_text(
        (
            f">with-site\n{cpf1_target}\n"
            f">boundary-site\n{boundary_target}\n"
            f">without-site\n{'G' * 80}\n"
        ),
        encoding="utf-8",
    )
    cpf1_run = GuideWorkflow(designer, storage.results).run(
        cpf1_input,
        genome,
        GuideParameters.defaults("cpf1"),
        result_id="m3-real-engine",
        created_at="2026-08-05T12:00:00Z",
    )

    assert [target.status for target in cpf1_run.targets] == [
        "succeeded",
        "succeeded",
        "failed",
    ]
    assert cpf1_run.rows
    with_site_rows = [row for row in cpf1_run.rows if row.target_id == "with-site"]
    boundary_rows = [row for row in cpf1_run.rows if row.target_id == "boundary-site"]
    assert all(0 <= row.start < row.end <= len(cpf1_target) for row in with_site_rows)
    assert any(row.score is not None for row in with_site_rows)
    assert {row.sequence[:4] for row in with_site_rows} == {"TTTA", "TTTC"}
    assert boundary_rows and any(row.score is None for row in boundary_rows)
    boundary_stderr = cpf1_run.targets[1].raw_directory / "stderr.log"
    assert "KIM_2018 unavailable" in boundary_stderr.read_text()
    cpf1_argv = cpf1_run.targets[0].argv
    assert cpf1_argv is not None
    assert cpf1_argv[cpf1_argv.index("-M") + 1] == "TTTM"
    validate_guide_result_tree(cpf1_run.directory)
    config = json.loads((cpf1_run.directory / "config.json").read_text())
    reference_adapter = config["assemblies"][0]["sequence"]["adapter"]
    assert reference_adapter["fastaLocation"] == {"uri": "targets.fasta"}
    assert reference_adapter["faiLocation"] == {"uri": "targets.fasta.fai"}
    assert [track["trackId"] for track in config["tracks"]] == ["designed-guides"]
    feature_lines = [
        line
        for line in (cpf1_run.directory / "guides.gff3").read_text().splitlines()
        if line and not line.startswith("#")
    ]
    assert len(feature_lines) == len(cpf1_run.rows)
    reference_lengths = {"with-site": len(cpf1_target), "boundary-site": len(boundary_target)}
    for line in feature_lines:
        columns = line.split("\t")
        assert columns[0] in reference_lengths
        assert 1 <= int(columns[3]) <= int(columns[4]) <= reference_lengths[columns[0]]

    tttn_parameters = GuideParameters(
        GuideParameters.defaults("cpf1").profile,
        "TTTN",
        21,
        3,
        "KIM_2018",
    )
    tttn_input = tmp_path / "tttn-target.fa"
    tttn_input.write_text(f">with-site\n{cpf1_target}\n", encoding="utf-8")
    tttn_run = designer.design(tttn_input, genome, tttn_parameters)
    assert {row.sequence[:4] for row in tttn_run.rows} == {
        "TTTA",
        "TTTC",
        "TTTG",
        "TTTT",
    }
    tttm_scores = {
        (row.location, row.sequence): row.score for row in with_site_rows
    }
    tttn_shared_scores = {
        (row.location, row.sequence): row.score
        for row in tttn_run.rows
        if row.sequence[:4] in {"TTTA", "TTTC"}
    }
    assert tttn_shared_scores == tttm_scores

    cas9_input = tmp_path / "cas9-target.fa"
    cas9_input.write_text(f">doench\n{doench_window}\n", encoding="utf-8")
    cas9_run = designer.design(cas9_input, genome, GuideParameters.defaults("cas9"))

    assert cas9_run.targets[0].status == "succeeded"
    assert any(row.score == 51.81 for row in cas9_run.rows)

    after_manifest = registry.inspect("closure")
    after = {
        record.path: sha256_file(published / record.path)
        for record in (*after_manifest.inputs, *after_manifest.artifacts)
    }
    assert after == before


def test_real_engine_matches_deployed_fakegene_fixture_end_to_end(tmp_path: Path) -> None:
    fixture = json.loads((_KIM_FIXTURES / "deployed_fakegene.json").read_text())
    fasta = _KIM_FIXTURES / "deployed_fakegene_source.fasta"
    deployed_tsv = _KIM_FIXTURES / "deployed_fakegene_source_guides.tsv"

    assert sha256_file(fasta) == fixture["source"]["fasta_sha256"]
    assert sha256_file(deployed_tsv) == fixture["source"]["tsv_sha256"]

    storage = StorageConfig(tmp_path / "scratch", tmp_path / "genomes", tmp_path / "results")
    chopchop_home = Path(os.environ["CHOPCHOP_HOME"])
    registry = GenomeRegistry(
        storage,
        GenomeLimits(max_records=10, max_total_bases=50_000, max_input_bytes=100_000),
        BowtieIndexBuilder(chopchop_home),
    )
    registry.add_upload(
        "deployed-fakegene",
        "Deployed fakegene plasmid-origin fixture",
        fasta,
        created_at="2026-08-05T12:00:00Z",
    )
    genome = registry.resolve_for_guide_design("deployed-fakegene")
    designer = GuideDesigner(
        storage.scratch,
        chopchop_home,
        Path(os.environ["CHOPCHOP_PYTHON"]),
        GuideLimits(10, 50_000, 100_000, 20_000),
        timeout_seconds=600,
    )
    configuration = fixture["configuration"]
    parameters = GuideParameters(
        GuideParameters.defaults("cpf1").profile,
        configuration["pam"],
        configuration["guide_length"],
        3,
        configuration["scoring_method"],
    )
    run = designer.design(fasta, genome, parameters)

    assert [target.status for target in run.targets] == ["succeeded"]
    expected_audit = fixture["full_fixture_audit"]
    assert len(run.rows) == expected_audit["candidate_rows"] == 83

    with deployed_tsv.open(encoding="utf-8", newline="") as handle:
        deployed_rows = list(csv.DictReader(handle, delimiter="\t"))
    assert len(deployed_rows) == expected_audit["candidate_rows"]

    actual_by_location = {row.location: row for row in run.rows}
    deployed_by_location = {row["Genomic location"]: row for row in deployed_rows}
    assert len(actual_by_location) == len(run.rows)
    assert len(deployed_by_location) == len(deployed_rows)
    assert set(actual_by_location) == set(deployed_by_location)

    eligible_matches = 0
    eligible_mismatches = []
    corrected_locations = []
    for location, deployed in deployed_by_location.items():
        actual = actual_by_location[location]
        assert actual.sequence == deployed["Target sequence"]
        assert actual.strand == deployed["Strand"]
        if actual.score is None:
            corrected_locations.append(location)
        elif _legacy_integer_score(actual.score) == deployed["Efficiency"]:
            eligible_matches += 1
        else:
            eligible_mismatches.append(location)

    assert eligible_matches == expected_audit["eligible_rows_matching_deployed_integer_rounding"]
    assert eligible_matches == 82
    assert eligible_mismatches == []
    assert corrected_locations == [fixture["corrected_boundary_candidate"]["location"]]
    assert len(corrected_locations) == expected_audit["intentional_boundary_corrections"] == 1

    compatible = fixture["compatible_candidate"]
    compatible_row = actual_by_location[compatible["location"]]
    assert compatible_row.sequence == compatible["sequence"]
    assert compatible_row.score == 96.57
    assert (
        _legacy_integer_score(compatible_row.score)
        == compatible["deployed_integer_score"]
        == "97"
    )

    boundary = fixture["corrected_boundary_candidate"]
    boundary_row = actual_by_location[boundary["location"]]
    assert boundary_row.sequence == boundary["sequence"]
    assert boundary_row.score is None
    assert deployed_by_location[boundary["location"]]["Efficiency"] == "23"
    stderr = run.targets[0].raw_directory / "stderr.log"
    assert boundary["reason"] == "KIM_2018 requires 5 downstream context bases"
    assert boundary["reason"] in stderr.read_text(encoding="utf-8")
