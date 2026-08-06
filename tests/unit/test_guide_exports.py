import json
import shutil
import subprocess
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

import crispr_drawer.guide_exports as guide_exports
from crispr_drawer.errors import InputValidationError, ManifestValidationError
from crispr_drawer.files import sha256_file
from crispr_drawer.genomes import VerifiedGuideArtifact, VerifiedGuideGenome
from crispr_drawer.guide_exports import GuideWorkflow, validate_guide_result_tree
from crispr_drawer.guides import (
    CommandExecution,
    GuideDesigner,
    GuideLimits,
    GuideParameters,
)
from crispr_drawer.serialization import canonical_json_bytes


@dataclass
class TargetAwareRunner:
    calls: list[tuple[str, ...]] = field(default_factory=list)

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
        del cwd, environment, timeout_seconds
        self.calls.append(tuple(argv))
        target_path = Path(argv[argv.index("-Target") + 1])
        target_id = target_path.read_text(encoding="utf-8").splitlines()[0][1:].split()[0]
        stdout_path.write_text(
            "Rank\tTarget sequence\tGenomic location\tStrand\tGC content (%)\t"
            "Self-complementarity\tEfficiency\tMM0\tMM1\tMM2\tMM3\n"
            f"1\tTTTACCCCCCCCCCCCCCCCCCCCC\t{target_id}:5\t+\t47\t0\t12.50\t0\t1\t2\t3\n",
            encoding="utf-8",
        )
        stderr_path.write_text("candidate warning\n", encoding="utf-8")
        return CommandExecution(0, 0.25, 0.1, 0.02, 1234)


def _workflow(tmp_path: Path, runner: TargetAwareRunner) -> GuideWorkflow:
    chopchop = tmp_path / "chopchop"
    (chopchop / "bowtie").mkdir(parents=True)
    (chopchop / "chopchop.runtime.py").write_text("runtime\n", encoding="utf-8")
    (chopchop / "bowtie" / "bowtie").write_text("binary\n", encoding="utf-8")
    python = tmp_path / "python2.7"
    python.write_text("binary\n", encoding="utf-8")
    designer = GuideDesigner(
        tmp_path / "scratch",
        chopchop,
        python,
        GuideLimits(10, 1_000, 10_000, 500),
        runner,
        30,
    )
    return GuideWorkflow(designer, tmp_path / "results")


def _genome(tmp_path: Path) -> VerifiedGuideGenome:
    index_directory = tmp_path / "genomes" / "test" / "indexes" / "bowtie"
    index_directory.mkdir(parents=True)
    artifacts = []
    for suffix in (".1.ebwt", ".2.ebwt", ".3.ebwt", ".4.ebwt", ".rev.1.ebwt", ".rev.2.ebwt"):
        path = index_directory / ("test" + suffix)
        path.write_text(suffix, encoding="utf-8")
        artifacts.append(VerifiedGuideArtifact(path, path.stat().st_size, sha256_file(path)))
    return VerifiedGuideGenome("test", index_directory, "test", "a" * 64, tuple(artifacts))


def test_workflow_publishes_complete_target_local_bundle_with_alias(tmp_path: Path) -> None:
    runner = TargetAwareRunner()
    workflow = _workflow(tmp_path, runner)
    targets = tmp_path / "input targets.fasta"
    targets.write_text(">original description\n" + "A" * 80 + "\n", encoding="utf-8")
    annotation = tmp_path / "input.gff3"
    annotation_bytes = (
        b"##gff-version 3\r\n"
        b"annotated\tsource\tgene\t1\t80\t.\t+\t.\tID=gene1\r\n"
    )
    annotation.write_bytes(annotation_bytes)

    result = workflow.run(
        targets,
        _genome(tmp_path),
        GuideParameters.defaults("cpf1"),
        annotation_path=annotation,
        result_id="example-guides",
        created_at="2026-08-05T12:00:00Z",
    )

    assert result.directory == tmp_path / "results" / "example-guides"
    assert result.archive.is_file()
    assert (result.directory / "inputs" / "submitted-targets.fasta").read_bytes() == (
        targets.read_bytes()
    )
    assert (result.directory / "targets.fasta").read_text().startswith(">annotated description\n")
    assert (result.directory / "annotation.gff3").read_bytes() == annotation_bytes
    assert "annotated\tCRISPR_Drawer\tguide_RNA\t5\t29\t12.50\t+" in (
        result.directory / "guides.gff3"
    ).read_text()
    assert "candidate warning" in (result.directory / "warnings.tsv").read_text()

    metadata = json.loads(result.metadata.read_text(encoding="utf-8"))
    assert metadata["aliases"] == [
        {"original_fasta_id": "original", "target_id": "annotated"}
    ]
    assert metadata["targets"][0]["original_fasta_id"] == "original"
    assert metadata["targets"][0]["execution"]["children_max_rss_kib"] == 1234
    assert metadata["targets"][0]["raw_path"] == "raw/0001-annotated"
    assert metadata["created_at"] == "2026-08-05T12:00:00Z"
    assert metadata["warning_count"] == 1
    assert all(
        item["path"] not in {"run_metadata.json", "example-guides.jbrowse.zip"}
        for item in metadata["artifacts"]
    )

    config = json.loads((result.directory / "config.json").read_text(encoding="utf-8"))
    assert [track["trackId"] for track in config["tracks"]] == [
        "designed-guides",
        "submitted-annotation",
    ]
    assert config["assemblies"][0]["sequence"]["adapter"]["fastaLocation"] == {
        "uri": "targets.fasta"
    }
    assert "off-target" not in json.dumps(config).lower()

    with zipfile.ZipFile(result.archive) as handle:
        assert handle.namelist() == sorted(handle.namelist())
        assert all(name.startswith("example-guides.jbrowse/") for name in handle.namelist())
        assert "example-guides.jbrowse/run_metadata.json" in handle.namelist()
        assert all(".." not in Path(name).parts for name in handle.namelist())
    validate_guide_result_tree(result.directory)


def test_archive_bytes_are_deterministic_for_an_unchanged_bundle(tmp_path: Path) -> None:
    runner = TargetAwareRunner()
    workflow = _workflow(tmp_path, runner)
    targets = tmp_path / "targets.fa"
    targets.write_text(">one\n" + "A" * 80 + "\n", encoding="utf-8")
    result = workflow.run(
        targets,
        _genome(tmp_path),
        GuideParameters.defaults("cpf1"),
        result_id="deterministic",
        created_at="2026-08-05T12:00:00Z",
    )
    first = result.archive.read_bytes()
    result.archive.unlink()
    guide_exports._write_deterministic_zip(result.directory, result.result_id)
    assert result.archive.read_bytes() == first
    validate_guide_result_tree(result.directory)


def test_linux_local_resolver_handles_hostile_relocatable_path(tmp_path: Path) -> None:
    runner = TargetAwareRunner()
    workflow = _workflow(tmp_path, runner)
    targets = tmp_path / "targets.fa"
    targets.write_text(">one\n" + "A" * 80 + "\n", encoding="utf-8")
    result = workflow.run(
        targets,
        _genome(tmp_path),
        GuideParameters.defaults("cpf1"),
        result_id="resolver",
        created_at="2026-08-05T12:00:00Z",
    )
    relocated = tmp_path / "space $ & [brackets] (round) 'quote'" / "resolver.jbrowse"
    shutil.copytree(result.directory, relocated)
    portable_before = sha256_file(relocated / "config.json")

    completed = subprocess.run(
        ["bash", str(relocated / "resolve-local.sh")],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr
    local = relocated / "resolver.local.jbrowse"
    localized = json.loads(local.read_text(encoding="utf-8"))
    rendered = json.dumps(localized)
    assert str(relocated / "targets.fasta") in rendered
    assert str(relocated / "guides.gff3") in rendered
    assert "__CRISPR_DRAWER_BUNDLE_ROOT__" not in rendered
    assert sha256_file(relocated / "config.json") == portable_before

    repeated = subprocess.run(
        ["bash", str(relocated / "resolve-local.sh")],
        check=False,
        capture_output=True,
        text=True,
    )
    assert repeated.returncode == 0
    assert "Unchanged" in repeated.stdout

    local.write_text("{}\n", encoding="utf-8")
    divergent = subprocess.run(
        ["bash", str(relocated / "resolve-local.sh")],
        check=False,
        capture_output=True,
        text=True,
    )
    assert divergent.returncode == 2
    assert "refusing to replace different local config" in divergent.stderr


def test_multi_record_annotation_requires_exact_sequence_ids(tmp_path: Path) -> None:
    runner = TargetAwareRunner()
    workflow = _workflow(tmp_path, runner)
    targets = tmp_path / "targets.fa"
    targets.write_text(">one\nAAAA\n>two\nCCCC\n", encoding="utf-8")
    annotation = tmp_path / "annotation.gff3"
    annotation.write_text(
        "##gff-version 3\none\tsource\tgene\t1\t4\t.\t+\t.\tID=x\n",
        encoding="utf-8",
    )

    with pytest.raises(InputValidationError, match="exactly matching sequence IDs"):
        workflow.run(
            targets,
            _genome(tmp_path),
            GuideParameters.defaults("cpf1"),
            annotation_path=annotation,
            result_id="bad-annotation",
            created_at="2026-08-05T12:00:00Z",
        )
    assert runner.calls == []
    assert not (tmp_path / "results" / "bad-annotation").exists()


def test_bundle_validator_rejects_an_uninventoried_file(tmp_path: Path) -> None:
    runner = TargetAwareRunner()
    workflow = _workflow(tmp_path, runner)
    targets = tmp_path / "targets.fa"
    targets.write_text(">one\n" + "A" * 80 + "\n", encoding="utf-8")
    result = workflow.run(
        targets,
        _genome(tmp_path),
        GuideParameters.defaults("cpf1"),
        result_id="validation",
        created_at="2026-08-05T12:00:00Z",
    )
    (result.directory / "unexpected").write_text("partial\n", encoding="utf-8")
    with pytest.raises(ManifestValidationError, match="inventory mismatch"):
        validate_guide_result_tree(result.directory)


def test_bundle_validator_rejects_unknown_canonical_metadata_field(tmp_path: Path) -> None:
    runner = TargetAwareRunner()
    workflow = _workflow(tmp_path, runner)
    targets = tmp_path / "targets.fa"
    targets.write_text(">one\n" + "A" * 80 + "\n", encoding="utf-8")
    result = workflow.run(
        targets,
        _genome(tmp_path),
        GuideParameters.defaults("cpf1"),
        result_id="metadata-schema",
        created_at="2026-08-05T12:00:00Z",
    )
    metadata = json.loads(result.metadata.read_text(encoding="utf-8"))
    metadata["unexpected"] = True
    result.metadata.write_bytes(canonical_json_bytes(metadata))
    with pytest.raises(ManifestValidationError, match="fields do not match schema v1"):
        validate_guide_result_tree(result.directory)
