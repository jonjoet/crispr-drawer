"""Prove picker reads are bounded to consumed files, without timing a filesystem."""

import json
from collections import Counter
from pathlib import Path
from unittest.mock import Mock

import pytest
from test_guide_selections import make_bundle, reseal

import crispr_drawer.guide_exports as guide_exports
import crispr_drawer.ui as result_ui
from crispr_drawer.errors import CrisprDrawerError
from crispr_drawer.files import artifact_record
from crispr_drawer.guide_results import load_guide_result
from crispr_drawer.homarm import HOMARM_RUN_SCHEMA
from crispr_drawer.picker import PickerController, track_options
from crispr_drawer.picker_io import read_annotations, saved_table, table_download
from crispr_drawer.selections import SelectionStore


def add_annotation(bundle):
    path = bundle / "annotation.gff3"
    path.write_text("##gff-version 3\nalpha\tx\tgene\t1\t8\t.\t+\t.\tName=example\n")
    record = artifact_record(bundle, path.name, "annotation_gff3")
    metadata = json.loads((bundle / "run_metadata.json").read_bytes())
    metadata["artifacts"].append(record.to_json())
    metadata["annotation"] = {
        "path": path.name, "sha256": record.sha256, "feature_count": 1, "source_name": path.name
    }
    reseal(bundle, metadata)


async def immediate(function, *args, **kwargs):
    return function(*args, **kwargs)


def test_circular_annotation_load_preserves_count_and_renders_both_ends(tmp_path):
    _, bundle = make_bundle(tmp_path)
    target = load_guide_result(bundle).targets[0]
    length = len(target.sequence)
    path = bundle / "annotation.gff3"
    path.write_text(
        "##gff-version 3\n"
        f"alpha\tx\tregion\t1\t{length}\t.\t+\t.\tIs_circular=true\n"
        f"alpha\tx\tgene\t{length - 9}\t{length + 18}\t.\t-\t.\tName=wrapped\n"
        "alpha\tx\tgene\t1\t8\t.\t+\t.\tName=near-origin\n"
    )
    record = artifact_record(bundle, path.name, "annotation_gff3")
    metadata = json.loads((bundle / "run_metadata.json").read_bytes())
    metadata["artifacts"].append(record.to_json())
    metadata["annotation"] = {
        "path": path.name, "sha256": record.sha256, "feature_count": 3, "source_name": path.name
    }
    reseal(bundle, metadata)
    result = load_guide_result(bundle)
    assert len(result.annotations) == 3
    assert (result.annotations[1].start, result.annotations[1].end) == (length - 10, length + 18)
    options = track_options(result, result.targets[0], result.annotations)
    rendered = next(s["data"] for s in options["series"] if s["id"] == "annotations")
    wrapped = [item for item in rendered if item["label"].startswith("wrapped")]
    neighbour = next(item for item in rendered if item["label"].startswith("near-origin"))
    assert [item["value"][:2] for item in wrapped] == [[length - 10, length], [0, 18]]
    assert wrapped[0]["value"][2] == wrapped[1]["value"][2] != neighbour["value"][2]
    assert all("crosses origin" in item["label"] for item in wrapped)


def test_metadata_listing_isolates_bad_entries(tmp_path):
    storage, _ = make_bundle(tmp_path)
    bad = storage.results / "bad"
    bad.mkdir()
    (bad / "run_metadata.json").write_text("{}")
    (storage.results / "alias").symlink_to(storage.results / "example", target_is_directory=True)
    summaries, issues = result_ui.scan_completed_guide_results(storage.results)
    assert [s.result_id for s in summaries] == ["example"]
    assert {issue.entry_name for issue in issues} == {"bad", "alias"}


async def test_listing_open_restore_save_reopen_export_never_audit_or_read_unrelated(
    tmp_path, monkeypatch
):
    storage, bundle = make_bundle(tmp_path)
    add_annotation(bundle)
    homarm = storage.results / "homarm"
    homarm.mkdir()
    (homarm / "run_metadata.json").write_text(json.dumps({"schema_version": HOMARM_RUN_SCHEMA}))
    audit = Mock(side_effect=AssertionError("whole-bundle audit is forbidden during picking"))
    monkeypatch.setattr(guide_exports, "validate_guide_result_tree", audit)
    monkeypatch.setattr(result_ui, "validate_guide_result_tree", audit)
    monkeypatch.setattr(result_ui, "validate_homarm_result_tree", audit)
    original_open, original_walk = Path.open, Path.rglob
    reads = []
    allowed = {
        "run_metadata.json", "targets.fasta", "guides.tsv", "warnings.tsv", "annotation.gff3"
    }

    def open_file(path, mode="r", *args, **kwargs):
        if path.is_relative_to(bundle):
            name = path.relative_to(bundle).as_posix()
            assert name in allowed, f"unrelated source read: {name}"
            assert mode in {"r", "rb"}
            reads.append(name)
        return original_open(path, mode, *args, **kwargs)

    def walk(path, *args, **kwargs):
        assert not path.is_relative_to(bundle), "source inventory walk"
        return original_walk(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", open_file)
    monkeypatch.setattr(Path, "rglob", walk)
    summaries, issues = result_ui.scan_completed_guide_results(storage.results)
    assert not issues and [s.result_id for s in summaries] == ["example"]
    assert reads == ["run_metadata.json"]
    reads.clear()
    result = load_guide_result(bundle)
    assert Counter(reads) == Counter(dict.fromkeys(allowed, 1))
    reads.clear()
    assert read_annotations(result)[0].label == "example"
    assert read_annotations(result) == result.annotations
    assert not reads  # Navigating targets reuses the parsed annotation.
    store = SelectionStore(storage)
    controller = PickerController({}, store, immediate)
    assert await controller.open_result("example", "fast", 1)
    controller.set_selected(controller.context(), "alpha/2", True)
    assert await controller.save()
    selection_id, checksum = controller.selection.selection_id, controller.checksum
    restored = PickerController(controller.tab, store, immediate)
    assert await restored.restore()
    assert await restored.reopen(selection_id)
    table = saved_table(store, selection_id, checksum)
    assert [row["guide_id"] for row in table.rows] == ["alpha/2"]
    archive = table_download(store, selection_id, checksum, "long", tmp_path / "export")
    assert archive.is_file()
    assert set(reads) == allowed
    audit.assert_not_called()


@pytest.mark.parametrize("name", ["config.json", "raw/alpha/stderr.log", "example.jbrowse.zip"])
def test_unconsumed_corruption_is_left_to_explicit_publication_audit(tmp_path, name):
    _, bundle = make_bundle(tmp_path)
    (bundle / name).write_bytes(b"corrupt unrelated payload\n")
    assert load_guide_result(bundle).guides
    with pytest.raises(CrisprDrawerError):
        guide_exports.validate_guide_result_tree(bundle)


@pytest.mark.parametrize(
    "change", ["schema", "identity", "timestamp", "targets", "status", "warnings",
               "fasta", "artifact-path", "annotation-path", "annotation-count"]
)
def test_consumed_malformed_data_remains_a_domain_error(tmp_path, change):
    _, bundle = make_bundle(tmp_path)
    add_annotation(bundle)
    metadata = json.loads((bundle / "run_metadata.json").read_bytes())
    if change == "schema":
        metadata["schema_version"] = "unknown"
    elif change == "identity":
        metadata["result_id"] = "../outside"
    elif change == "timestamp":
        metadata["created_at"] = 1
    elif change == "targets":
        metadata["targets"] = [1]
    elif change == "status":
        metadata["targets"][0]["status"] = "unknown"
    elif change == "warnings":
        (bundle / "warnings.tsv").write_text("wrong\theader\n")
    elif change == "fasta":
        (bundle / "targets.fasta").write_text(">alpha\nNOT DNA!\n")
    elif change == "artifact-path":
        metadata["artifacts"][0]["path"] = "../outside"
        (bundle / "run_metadata.json").write_text(json.dumps(metadata))
        with pytest.raises(CrisprDrawerError):
            load_guide_result(bundle)
        return
    elif change == "annotation-path":
        metadata["annotation"]["path"] = "../outside.gff3"
    elif change == "annotation-count":
        metadata["annotation"]["feature_count"] = True
    reseal(bundle, metadata)
    with pytest.raises(CrisprDrawerError):
        load_guide_result(bundle)


@pytest.mark.parametrize(
    "name", ["run_metadata.json", "targets.fasta", "guides.tsv", "warnings.tsv", "annotation.gff3"]
)
def test_consumed_symlink_is_rejected(tmp_path, name):
    _, bundle = make_bundle(tmp_path)
    add_annotation(bundle)
    path = bundle / name
    outside = tmp_path / name
    path.rename(outside)
    path.symlink_to(outside)
    with pytest.raises(CrisprDrawerError, match="symlink"):
        load_guide_result(bundle)


def test_valid_looking_changed_guide_score_still_fails_consumed_checksum(tmp_path):
    _, bundle = make_bundle(tmp_path)
    path = bundle / "guides.tsv"
    path.write_text(path.read_text().replace("\tNA\t", "\t1.0\t", 1))
    with pytest.raises(CrisprDrawerError, match="artifact mismatch"):
        load_guide_result(bundle)
