import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from crispr_drawer.errors import InputValidationError, ToolExecutionError
from crispr_drawer.files import sha256_file
from crispr_drawer.genomes import VerifiedGuideArtifact, VerifiedGuideGenome
from crispr_drawer.guides import (
    CAS9_PROFILE,
    CPF1_PROFILE,
    CommandExecution,
    GuideDesigner,
    GuideLimits,
    GuideParameters,
    GuideRow,
    _combined_table_bytes,
    pam_is_iupac_subset,
    read_target_fasta,
)
from crispr_drawer.serialization import stable_tsv_bytes


@dataclass
class FakeRunner:
    calls: list[tuple[tuple[str, ...], Mapping[str, str]]] = field(default_factory=list)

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
        assert cwd.name == "chopchop"
        assert timeout_seconds == 30
        self.calls.append((tuple(argv), dict(environment)))
        stdout_path.write_text(
            "noise before table\n"
            "Rank\tTarget sequence\tGenomic location\tStrand\tGC content (%)\t"
            "Self-complementarity\tEfficiency\tMM0\tMM1\tMM2\tMM3\n"
            "1\tTTTACCCCCCCCCCCCCCCCCCCCC\ttarget-one:5\t+\t47\t0\t12.50\t0\t1\t2\t3\n",
            encoding="utf-8",
        )
        stderr_path.write_text("candidate warning\n", encoding="utf-8")
        return CommandExecution(0, 0.25, 0.1, 0.02, 1234)


def _designer(tmp_path: Path, runner: FakeRunner) -> GuideDesigner:
    home = tmp_path / "chopchop"
    (home / "bowtie").mkdir(parents=True)
    (home / "chopchop.runtime.py").write_text("runtime\n")
    (home / "bowtie" / "bowtie").write_text("binary\n")
    python = tmp_path / "python2.7"
    python.write_text("binary\n")
    return GuideDesigner(
        tmp_path / "scratch",
        home,
        python,
        GuideLimits(10, 1_000, 10_000, 500),
        runner,
        30,
    )


def _genome(tmp_path: Path) -> VerifiedGuideGenome:
    index_directory = tmp_path / "genomes" / "test" / "indexes" / "bowtie"
    index_directory.mkdir(parents=True)
    artifacts = []
    for suffix in (".1.ebwt", ".2.ebwt", ".3.ebwt", ".4.ebwt", ".rev.1.ebwt", ".rev.2.ebwt"):
        path = index_directory / ("test" + suffix)
        path.write_text(suffix, encoding="utf-8")
        artifacts.append(VerifiedGuideArtifact(path, path.stat().st_size, sha256_file(path)))
    return VerifiedGuideGenome(
        "test", index_directory, "test", "a" * 64, tuple(artifacts)
    )


def test_profiles_freeze_defaults_and_reject_incompatible_combinations() -> None:
    assert GuideParameters.defaults("cpf1") == GuideParameters(
        CPF1_PROFILE, "TTTM", 21, 3, "KIM_2018"
    )
    assert GuideParameters.defaults("cas9") == GuideParameters(
        CAS9_PROFILE, "NGG", 20, 3, "DOENCH_2016"
    )
    assert pam_is_iupac_subset("TTTM", "TTTN")
    assert not pam_is_iupac_subset("TTTNN", "TTTN")

    with pytest.raises(InputValidationError, match="same-length PAM subset of TTTN"):
        GuideParameters(CPF1_PROFILE, "NTTN", 21, 3, "KIM_2018").validate()
    with pytest.raises(InputValidationError, match="same-length PAM subset of NGG"):
        GuideParameters(CAS9_PROFILE, "NGGN", 20, 3, "DOENCH_2016").validate()
    with pytest.raises(InputValidationError, match="only the DOENCH_2016"):
        GuideParameters(CAS9_PROFILE, "NGG", 20, 3, "KIM_2018").validate()


def test_target_parser_enforces_unique_ids_and_configured_limits(tmp_path: Path) -> None:
    target = tmp_path / "targets.fa"
    target.write_text(">one first\nACGT\n>two\nNNNN\n", encoding="utf-8")
    assert [record.id for record in read_target_fasta(target, GuideLimits(2, 8, 100, 4))] == [
        "one",
        "two",
    ]

    target.write_text(">same\nACGT\n>same\nACGT\n", encoding="utf-8")
    with pytest.raises(InputValidationError, match="duplicate target FASTA ID"):
        read_target_fasta(target, GuideLimits())


def test_design_uses_exact_argv_config_and_combined_schema(tmp_path: Path) -> None:
    runner = FakeRunner()
    designer = _designer(tmp_path, runner)
    target = tmp_path / "targets.fa"
    target.write_text(">target-one\n" + "A" * 80 + "\n", encoding="utf-8")

    result = designer.design(target, _genome(tmp_path), GuideParameters.defaults("cpf1"))

    assert len(runner.calls) == 1
    argv, environment = runner.calls[0]
    assert argv[argv.index("-M") + 1] == "TTTM"
    assert argv[argv.index("-G") + 1] == "test"
    for flag in ("-F", "-SC", "--rm1perfOff"):
        assert flag in argv
    assert argv[argv.index("-t") + 1] == "WHOLE"
    config = json.loads(Path(environment["CHOPCHOP_CONFIG"]).read_text())
    assert config["PATH"]["BOWTIE_INDEX_DIR"].endswith("/indexes/bowtie")
    assert result.targets[0].status == "succeeded"
    assert result.rows[0].target_id == "target-one"
    assert result.rows[0].score == 12.5
    assert (result.rows[0].start, result.rows[0].end) == (4, 29)
    table = result.combined_table.read_text()
    assert "CHOPCHOP KIM 2018 score" in table.splitlines()[0]
    assert "\t12.50\t" in table
    assert "target_start_0\ttarget_end_0" in table.splitlines()[0]
    assert "spacer_sequence\tpam_sequence" in table.splitlines()[0]
    assert "target_sequence" not in table.splitlines()[0]
    assert "\t" + "C" * 21 + "\tTTTA\t" in table
    metadata = json.loads(result.metadata.read_text())
    assert metadata["genome_manifest_sha256"] == "a" * 64
    assert metadata["fixed_flags"] == ["-F", "-SC", "-t", "WHOLE", "--rm1perfOff"]
    assert metadata["parameters"]["scoring_window"] == {
        "downstream_context_bases": 5,
        "pam_bases": 4,
        "protospacer_bases": 21,
        "total_bases": 34,
        "upstream_context_bases": 4,
    }
    assert metadata["targets"][0]["execution"]["children_max_rss_kib"] == 1234
    assert (result.targets[0].raw_directory / "execution.json").is_file()


@pytest.mark.parametrize("enzyme,pam,length", [("cpf1", "TTTC", 19), ("cas9", "TGG", 20)])
@pytest.mark.parametrize("strand", ["+", "-"])
def test_combined_table_splits_recorded_profile_without_changing_orientation(
    enzyme, pam, length, strand
):
    from dataclasses import replace

    from crispr_drawer.guide_results import read_tsv

    parameters = replace(GuideParameters.defaults(enzyme), pam=pam, guide_length=length)
    spacer = "ACGT" * (length // 4) + "ACGT"[:length % 4]
    sequence = pam + spacer if enzyme == "cpf1" else spacer + pam
    row = GuideRow(
        "target", 1, sequence, "target:8", 7, 7 + len(sequence), strand,
        50, "0", 0.0, "0", "1", "2", "3",
    )
    fields, rows = read_tsv(_combined_table_bytes((row,), parameters))
    assert rows[0]["spacer_sequence"] == spacer
    assert rows[0]["pam_sequence"] == pam
    assert rows[0]["target_start_0"] == "7"
    assert rows[0]["target_end_0"] == str(7 + len(sequence))
    assert "target_sequence" not in fields
    assert _combined_table_bytes((), parameters) == stable_tsv_bytes(fields, ())


def test_multi_target_failure_is_isolated_and_raw_evidence_retained(tmp_path: Path) -> None:
    runner = FakeRunner()
    designer = _designer(tmp_path, runner)
    target = tmp_path / "targets.fa"
    target.write_text(
        ">target-one\n" + "A" * 80 + "\n>target-two\n" + "R" * 80 + "\n",
        encoding="utf-8",
    )

    progress: list[tuple[int, int, str, str]] = []
    result = designer.design(
        target,
        _genome(tmp_path),
        GuideParameters.defaults("cpf1"),
        progress=lambda done, total, target_id, status: progress.append(
            (done, total, target_id, status)
        ),
    )

    assert [item.status for item in result.targets] == ["succeeded", "failed"]
    assert len(result.rows) == 1
    assert len(runner.calls) == 1
    assert "accepts only A/C/G/T/N" in result.targets[1].error
    assert (result.targets[0].raw_directory / "stdout.tsv").is_file()
    assert (result.targets[1].raw_directory / "failure.txt").is_file()
    assert progress == [
        (0, 2, "target-one", "running"),
        (1, 2, "target-one", "succeeded"),
        (1, 2, "target-two", "running"),
        (2, 2, "target-two", "failed"),
    ]


def test_design_rechecks_resolved_bowtie_checksums_immediately_before_use(
    tmp_path: Path,
) -> None:
    runner = FakeRunner()
    designer = _designer(tmp_path, runner)
    genome = _genome(tmp_path)
    genome.index_artifacts[0].path.write_bytes(b"tampered")
    target = tmp_path / "targets.fa"
    target.write_text(">target-one\n" + "A" * 80 + "\n", encoding="utf-8")

    with pytest.raises(ToolExecutionError, match="Bowtie artifact"):
        designer.design(target, genome, GuideParameters.defaults("cpf1"))
    assert runner.calls == []


def test_colon_ids_use_engine_aliases_and_preserve_originals_without_path_collisions(tmp_path):
    from test_guide_exports import TargetAwareRunner

    runner = TargetAwareRunner()
    designer = _designer(tmp_path, runner)
    target = tmp_path / "targets.fa"
    ids = ("forward:part:1", "forward_part_1", "drawer_target_0001")
    target.write_text("".join(f">{name} original description\n{'A' * 80}\n" for name in ids))
    result = designer.design(target, _genome(tmp_path), GuideParameters.defaults("cpf1"))
    assert [row.target_id for row in result.rows] == list(ids)
    assert [row.location for row in result.rows] == [f"{name}:5" for name in ids]
    assert len({t.raw_directory for t in result.targets}) == len(ids)
    assert all(t.status == "succeeded" for t in result.targets)
    for item in result.targets:
        mapping = json.loads((item.raw_directory / "target-id-map.json").read_text())
        assert mapping["target_id"] == item.target_id
        assert ":" not in mapping["engine_target_id"]
        assert (item.raw_directory / "target.fasta").read_text().startswith(
            ">" + mapping["engine_target_id"] + " original description\n"
        )
    assert target.read_text() == (result.work_directory / "submitted-targets.fasta").read_text()
