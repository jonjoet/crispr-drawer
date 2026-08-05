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
