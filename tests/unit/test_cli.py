from pathlib import Path
from types import SimpleNamespace

import pytest

from crispr_drawer.cli import GenomeRegistry, GuideWorkflow, HomarmWorkflow, main
from crispr_drawer.genomes import RegistryIssue


def test_root_help_names_all_domains(capsys: object) -> None:
    assert main([]) == 0
    output = capsys.readouterr().out  # type: ignore[attr-defined]
    assert "genome" in output
    assert "guides" in output
    assert "homarm" in output


def test_guide_design_requires_explicit_inputs(capsys: object) -> None:
    with pytest.raises(SystemExit):
        main(["guides", "design"])
    error = capsys.readouterr().err  # type: ignore[attr-defined]
    assert "--targets" in error
    assert "--genome-id" in error
    assert "--enzyme" in error


def test_homarm_check_requires_explicit_inputs(capsys: object) -> None:
    with pytest.raises(SystemExit):
        main(["homarm", "check"])
    error = capsys.readouterr().err  # type: ignore[attr-defined]
    assert "--donors" in error
    assert "--genome-id" in error


def test_accession_fetch_calls_shared_registry_surface(
    monkeypatch: pytest.MonkeyPatch, capsys: object, tmp_path: Path
) -> None:
    seen: dict[str, object] = {}

    class FakeManifest:
        def to_json(self) -> dict[str, object]:
            return {"genome_id": "custom-id", "source": {"kind": "accession"}}

    class FakeRegistry:
        def add_accession(
            self,
            accession: str,
            genome_id: str | None = None,
            display_name: str | None = None,
        ) -> Path:
            seen.update(
                accession=accession, genome_id=genome_id, display_name=display_name
            )
            return tmp_path / "custom-id"

        def inspect(self, genome_id: str) -> FakeManifest:
            seen["inspected"] = genome_id
            return FakeManifest()

    monkeypatch.setattr(GenomeRegistry, "from_environment", lambda: FakeRegistry())

    assert main(
        [
            "genome",
            "fetch",
            "GCF_000005845.2",
            "--genome-id",
            "custom-id",
            "--display-name",
            "E. coli K-12",
        ]
    ) == 0
    assert seen == {
        "accession": "GCF_000005845.2",
        "genome_id": "custom-id",
        "display_name": "E. coli K-12",
        "inspected": "custom-id",
    }
    assert '"kind":"accession"' in capsys.readouterr().out  # type: ignore[attr-defined]


def test_online_removal_command_does_not_exist(capsys: object) -> None:
    with pytest.raises(SystemExit):
        main(["genome", "remove"])
    assert "invalid choice" in capsys.readouterr().err  # type: ignore[attr-defined]


def test_genome_list_surfaces_skipped_registry_diagnostics(
    monkeypatch: pytest.MonkeyPatch, capsys: object
) -> None:
    class FakeRegistry:
        def scan_ready(self) -> tuple[tuple[object, ...], tuple[RegistryIssue, ...]]:
            return (), (RegistryIssue("broken", "manifest is not canonical"),)

    monkeypatch.setattr(GenomeRegistry, "from_environment", lambda: FakeRegistry())

    assert main(["genome", "list"]) == 0
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    assert "warning: skipped registry entry 'broken'" in captured.err
    assert "manifest is not canonical" in captured.err


def test_guide_cli_calls_shared_designer_surface(
    monkeypatch: pytest.MonkeyPatch, capsys: object, tmp_path: Path
) -> None:
    target = tmp_path / "targets.fa"
    target.write_text(">one\nACGT\n", encoding="utf-8")
    seen: dict[str, object] = {}
    genome = object()

    class FakeRegistry:
        def resolve_for_guide_design(self, genome_id: str) -> object:
            seen["genome_id"] = genome_id
            return genome

    class FakeDesigner:
        def run(
            self,
            targets: Path,
            selected: object,
            parameters: object,
            *,
            annotation_path: Path | None,
            result_id: str | None,
        ) -> object:
            seen["targets"] = targets
            seen["genome"] = selected
            seen["parameters"] = parameters
            seen["annotation"] = annotation_path
            seen["result_id"] = result_id
            return SimpleNamespace(
                archive=tmp_path / "example.zip",
                combined_table=tmp_path / "combined.tsv",
                metadata=tmp_path / "metadata.json",
                result_id="example-run",
                targets=(SimpleNamespace(status="succeeded"),),
                directory=tmp_path / "run",
            )

    monkeypatch.setattr(GenomeRegistry, "from_environment", lambda: FakeRegistry())
    monkeypatch.setattr(GuideWorkflow, "from_environment", lambda: FakeDesigner())

    assert main(
        [
            "guides",
            "design",
            "--targets",
            str(target),
            "--genome-id",
            "example",
            "--enzyme",
            "cpf1",
            "--output-name",
            "example-run",
        ]
    ) == 0
    assert seen["genome_id"] == "example"
    assert seen["targets"] == target
    assert seen["genome"] is genome
    assert seen["annotation"] is None
    assert seen["result_id"] == "example-run"
    output = capsys.readouterr().out  # type: ignore[attr-defined]
    assert '"succeeded":1' in output
    assert '"archive"' in output


def test_homarm_cli_calls_shared_workflow_surface(
    monkeypatch: pytest.MonkeyPatch, capsys: object, tmp_path: Path
) -> None:
    donors = tmp_path / "donors.fa"
    donors.write_text(">one\nACGT\n", encoding="utf-8")
    seen: dict[str, object] = {}
    genome = object()

    class FakeRegistry:
        def resolve_for_homarm(self, genome_id: str) -> object:
            seen["genome_id"] = genome_id
            return genome

    class FakeWorkflow:
        def run(self, path: Path, selected: object, *, result_id: str | None) -> object:
            seen.update(path=path, selected=selected, result_id=result_id)
            return SimpleNamespace(
                archive=tmp_path / "result.zip",
                metadata=tmp_path / "run_metadata.json",
                pairs_table=tmp_path / "pairs.tsv",
                directory=tmp_path / "run",
                result_id="example-homarm",
                evidence=SimpleNamespace(statuses=(SimpleNamespace(compatible_count=1),)),
            )

    monkeypatch.setattr(GenomeRegistry, "from_environment", lambda: FakeRegistry())
    monkeypatch.setattr(HomarmWorkflow, "from_environment", lambda: FakeWorkflow())

    assert (
        main(
            [
                "homarm",
                "check",
                "--donors",
                str(donors),
                "--genome-id",
                "example",
                "--output-name",
                "example-homarm",
            ]
        )
        == 0
    )
    assert seen == {
        "genome_id": "example",
        "path": donors,
        "selected": genome,
        "result_id": "example-homarm",
    }
    output = capsys.readouterr().out  # type: ignore[attr-defined]
    assert '"compatible":1' in output
    assert '"total_donors":1' in output
