import pytest

from crispr_drawer.cli import GenomeRegistry, main
from crispr_drawer.genomes import RegistryIssue


def test_root_help_names_all_domains(capsys: object) -> None:
    assert main([]) == 0
    output = capsys.readouterr().out  # type: ignore[attr-defined]
    assert "genome" in output
    assert "guides" in output
    assert "homarm" in output


def test_pending_command_fails_explicitly(capsys: object) -> None:
    assert main(["guides", "design"]) == 2
    error = capsys.readouterr().err  # type: ignore[attr-defined]
    assert "not available until Milestone 2" in error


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
