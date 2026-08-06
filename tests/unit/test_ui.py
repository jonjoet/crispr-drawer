from pathlib import Path

import pytest

from crispr_drawer.ui import (
    app_title,
    apply_selected_profile_defaults,
    derive_output_name,
    discard_upload,
    initialize_guide_form_state,
    refresh_upload_snapshot,
    scan_completed_results,
    snapshot_upload,
    sync_derived_output_name,
)


def test_ui_title_is_governed_name() -> None:
    assert app_title() == "The CRISPR Drawer"


def test_uploads_are_copied_to_unique_safe_scratch_directories(tmp_path: Path) -> None:
    first = snapshot_upload("../targets one.fasta", b">one\nACGT\n", tmp_path, max_bytes=100)
    second = snapshot_upload("../targets one.fasta", b">one\nTGCA\n", tmp_path, max_bytes=100)

    assert first.directory != second.directory
    assert first.path.parent == first.directory
    assert first.path.name == "targets one.fasta"
    assert first.path.read_bytes() == b">one\nACGT\n"
    assert second.path.read_bytes() == b">one\nTGCA\n"
    assert refresh_upload_snapshot(
        first,
        "../targets one.fasta",
        b">one\nACGT\n",
        tmp_path,
        max_bytes=100,
    ) is first
    replacement = refresh_upload_snapshot(
        first,
        "changed.fasta",
        b">changed\nAAAA\n",
        tmp_path,
        max_bytes=100,
    )
    assert not first.directory.exists()
    assert replacement.path.read_bytes() == b">changed\nAAAA\n"
    with pytest.raises(ValueError, match="exceeds"):
        snapshot_upload("too-big.fasta", b"123", tmp_path, max_bytes=2)

    discard_upload(replacement)
    discard_upload(second)
    assert not first.directory.exists()
    assert not second.directory.exists()


def test_output_names_are_derived_from_input_but_user_edits_survive() -> None:
    assert derive_output_name("My Targets.FASTA", "guides") == "my-targets-guides"
    assert derive_output_name(r"C:\\data\\Donor design.fa", "homarm") == "donor-design-homarm"
    state: dict[str, object] = {}
    sync_derived_output_name(
        state,
        "first.fa",
        workflow="guides",
        value_key="output",
        source_key="source",
    )
    assert state["output"] == "first-guides"
    state["output"] = "operator-choice"
    sync_derived_output_name(
        state,
        "second.fa",
        workflow="guides",
        value_key="output",
        source_key="source",
    )
    assert state["output"] == "operator-choice"


def test_profile_change_and_reset_touch_only_governed_guide_parameters() -> None:
    state: dict[str, object] = {"unrelated": "keep", "guide_output_name": "custom"}
    initialize_guide_form_state(state)
    state["guide_pam"] = "TTTA"
    initialize_guide_form_state(state)
    assert state["guide_pam"] == "TTTA"

    state["guide_profile"] = "cas9"
    apply_selected_profile_defaults(state)
    assert state["guide_pam"] == "NGG"
    assert state["guide_length"] == 20
    assert state["guide_max_mismatches"] == 3
    assert state["guide_scoring_method"] == "DOENCH_2016"
    assert state["unrelated"] == "keep"
    assert state["guide_output_name"] == "custom"


def test_completed_result_scan_ignores_hidden_and_reports_invalid_entries(tmp_path: Path) -> None:
    (tmp_path / ".staging").mkdir()
    invalid = tmp_path / "invalid"
    invalid.mkdir()
    (invalid / "run_metadata.json").write_text("{}\n", encoding="utf-8")

    completed, issues = scan_completed_results(tmp_path)

    assert completed == ()
    observed = [
        (issue.entry_name, "unsupported result schema" in issue.message) for issue in issues
    ]
    assert observed == [("invalid", True)]
