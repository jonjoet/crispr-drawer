import os
from pathlib import Path

from crispr_drawer.bowtie import BowtieIndexBuilder
from crispr_drawer.config import StorageConfig
from crispr_drawer.fasta import GenomeLimits
from crispr_drawer.files import sha256_file
from crispr_drawer.genomes import GenomeRegistry
from crispr_drawer.guides import GuideDesigner, GuideLimits, GuideParameters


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
    cpf1_run = designer.design(cpf1_input, genome, GuideParameters.defaults("cpf1"))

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
