from pathlib import Path
from types import SimpleNamespace

import pytest

from crispr_drawer.cli import GenomeRegistry, GuideDesigner, main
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


def test_accession_fetch_remains_explicitly_gated(capsys: object) -> None:
    assert main(["genome", "fetch", "GCF_000000000.1"]) == 2
    error = capsys.readouterr().err  # type: ignore[attr-defined]
    assert "after the accession-source ruling" in error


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
        def design(self, targets: Path, selected: object, parameters: object) -> object:
            seen["targets"] = targets
            seen["genome"] = selected
            seen["parameters"] = parameters
            return SimpleNamespace(
                combined_table=tmp_path / "combined.tsv",
                metadata=tmp_path / "metadata.json",
                targets=(SimpleNamespace(status="succeeded"),),
                work_directory=tmp_path / "run",
            )

    monkeypatch.setattr(GenomeRegistry, "from_environment", lambda: FakeRegistry())
    monkeypatch.setattr(GuideDesigner, "from_environment", lambda: FakeDesigner())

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
        ]
    ) == 0
    assert seen["genome_id"] == "example"
    assert seen["targets"] == target
    assert seen["genome"] is genome
    output = capsys.readouterr().out  # type: ignore[attr-defined]
    assert '"succeeded":1' in output
