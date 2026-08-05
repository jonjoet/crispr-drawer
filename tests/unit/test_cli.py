import pytest

from crispr_drawer.cli import main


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
