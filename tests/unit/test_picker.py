"""Small controller models and real library boundaries; JavaScript is tested in a browser."""

import asyncio
import json
import shutil
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from test_guide_selections import make_bundle

import crispr_drawer.picker_io as picker_io_module
from crispr_drawer.constructs import Scaffold
from crispr_drawer.errors import InputValidationError, ManifestValidationError, PublicationError
from crispr_drawer.gff import annotation_intervals
from crispr_drawer.guide_results import load_guide_result
from crispr_drawer.models import SequenceRecord
from crispr_drawer.picker import (
    PickerController,
    guide_rows,
    guide_tracks,
    pack_lanes,
    track_options,
)
from crispr_drawer.picker_app import PickerPage, StalePage
from crispr_drawer.picker_io import (
    ASSEMBLED_BASE_LIMIT,
    assembly_summary,
    construct_download,
    expire_workspaces,
    fresh_saved,
    new_workspace,
    saved_table,
    snapshot_bytes,
)
from crispr_drawer.selection_exports import SelectionTable, import_selection_table, table_bytes
from crispr_drawer.selections import GuideSelection, SelectionStore


async def immediate(function, *args, **kwargs):
    return function(*args, **kwargs)


def controller(tmp_path):
    storage, bundle = make_bundle(tmp_path)
    return PickerController({}, SelectionStore(storage), immediate), load_guide_result(bundle)


def test_lanes_stable_touching_and_strands(tmp_path):
    intervals = [("b", 1, 5), ("a", 0, 3), ("c", 3, 6), ("d", 6, 9)]
    assert (
        pack_lanes(intervals) == pack_lanes(reversed(intervals)) == {"a": 0, "b": 1, "c": 0, "d": 0}
    )
    _, result = controller(tmp_path)
    data, labels = guide_tracks(result.guides)
    plus = {d["value"][2] for d in data if d["value"][5] == "+"}
    minus = {d["value"][2] for d in data if d["value"][5] == "-"}
    assert not plus & minus
    assert labels[0] == "Reference"
    by_id = {guide.guide_id: guide for guide in result.guides}
    assert all(d["value"][6] == by_id[d["guide_id"]].row.rank for d in data)
    assert all(f"Rank {by_id[d['guide_id']].row.rank}" in d["label"] for d in data)


def test_annotation_projection_plain_labels_and_validation(tmp_path):
    path = tmp_path / "annotations.gff3"
    path.write_text(
        "##gff-version 3\nalpha\tx\tgene\t1\t8\t.\t-\t.\tID=x;Name=%3Cscript%3E%26\n"
        "alpha\tx\tCDS\t9\t10\t.\t+\t.\tID=decoded%20id\n"
        "alpha\tx\tgene\t2\t4\t.\t+\t.\tName=;ID=fallback\n"
    )
    sequences = (SequenceRecord("alpha", "", 10, "0" * 64),)
    features = annotation_intervals(path, sequences, 1000)
    assert (features[0].start, features[0].end, features[0].label) == (0, 8, "<script>&")
    assert features[1].label == "decoded id"
    assert features[2].label == "fallback"
    path.write_text(path.read_text().replace("\t9\t10\t", "\t9\t11\t"))
    with pytest.raises(InputValidationError, match="outside"):
        annotation_intervals(path, sequences, 1000)


def test_circular_annotation_projects_two_fragments_on_same_reserved_lane(tmp_path):
    _, result = controller(tmp_path)
    target = result.targets[0]
    length = len(target.sequence)
    path = tmp_path / "circular.gff3"
    original = (
        f"##gff-version 3\n{target.target_id}\tx\tgene\t{length - 3}\t{length + 5}"
        f"\t.\t+\t.\tID=wrapped\n{target.target_id}\tx\tregion\t1\t{length}"
        "\t.\t+\t.\tIs_circular=true\n"
    ).encode()
    path.write_bytes(original)
    features = annotation_intervals(
        path, (SequenceRecord(target.target_id, "", length, "0" * 64),), 1000
    )
    assert len(features) == 2
    options = track_options(result, target, features)
    data = next(s["data"] for s in options["series"] if s["id"] == "annotations")
    wrapped = [d for d in data if "crosses origin" in d["label"]]
    assert len(wrapped) == 2
    assert [d["value"][:2] for d in wrapped] == [[length - 4, length], [0, 5]]
    assert wrapped[0]["value"][2] == wrapped[1]["value"][2]
    assert wrapped[0]["value"][2] != next(
        d["value"][2] for d in data if "crosses origin" not in d["label"]
    )
    assert path.read_bytes() == original


async def test_individual_cap_targets_stale_events_and_source_order(tmp_path):
    c, result = controller(tmp_path)
    await c.open_result(result.result_id, "draft", 1)
    ctx = c.context()
    assert c.set_selected(ctx, "alpha/2", True)
    with pytest.raises(InputValidationError, match="exceeds"):
        c.set_selected(ctx, "alpha/1", True)
    assert c.selection.guide_ids == ("alpha/2",)
    c.choose_target("beta")
    assert not c.set_selected(ctx, "alpha/1", True)
    c.set_selected(c.context(), "beta/1", True)
    c.choose_target("alpha")
    c.set_selected(c.context(), "alpha/2", False)
    c.set_selected(c.context(), "alpha/1", True)
    assert c.selection.guide_ids == ("alpha/1", "beta/1")
    c.setup("renamed", 2)
    c.set_selected(c.context(), "alpha/2", True)
    before = c.selection
    with pytest.raises(InputValidationError, match="exceeds"):
        c.setup("renamed", 1)
    assert c.selection == before
    assert c.selection.guide_ids == ("alpha/2", "alpha/1", "beta/1")
    rows = guide_rows(result, "alpha", c.selection.guide_ids)
    assert len(rows) == 5  # A presentation filter cannot change the selection.
    assert any(r["score_text"] == "NA" and r["score_value"] is None for r in rows)
    assert any(r["score_text"] != "NA" and r["score_value"] == 0 for r in rows)


async def test_reload_draft_conflict_recovery_and_independence(tmp_path):
    c, result = controller(tmp_path)
    await c.open_result(result.result_id, "draft", 2)
    c.set_selected(c.context(), "alpha/2", True)
    assert await c.save()
    old_checksum = c.checksum
    other = PickerController({}, c.store, immediate)
    await other.reopen(c.selection.selection_id)
    successor = PickerController(c.tab, c.store, immediate)
    assert await successor.restore()
    assert not c.set_selected(c.context(), "alpha/1", True)
    successor.set_selected(successor.context(), "alpha/1", True)
    other.set_selected(other.context(), "alpha/4", True)
    await other.save()
    with pytest.raises(PublicationError, match="changed"):
        await successor.save()
    assert successor.dirty and successor.checksum == old_checksum
    assert successor.selection.guide_ids == ("alpha/2", "alpha/1")
    assert await successor.save(as_new=True)
    assert successor.selection.selection_id != other.selection.selection_id
    assert other.selection.guide_ids == ("alpha/2", "alpha/4")


async def test_old_save_writes_but_cannot_replace_reloaded_draft(tmp_path):
    c, result = controller(tmp_path)
    await c.open_result(result.result_id, "draft", 3)
    c.set_selected(c.context(), "alpha/2", True)
    await c.save()
    checksum = c.checksum
    started, release = asyncio.Event(), asyncio.Event()

    async def paused(function, *args, **kwargs):
        loaded = function(*args, **kwargs)  # The old save really reaches disk.
        started.set()
        await release.wait()
        return loaded

    c.io_bound = paused
    c.set_selected(c.context(), "alpha/1", True)
    task = asyncio.create_task(c.save())
    await started.wait()
    successor = PickerController(c.tab, c.store, immediate)
    assert c.tab["picker_owner"] == successor.token  # Installed before awaited restore.
    await successor.restore()
    successor.set_selected(successor.context(), "alpha/4", True)
    expected = json.loads(json.dumps(c.tab["picker_draft"]))
    release.set()
    assert not await task
    assert c.tab["picker_draft"] == expected
    assert successor.selection.guide_ids == ("alpha/2", "alpha/1", "alpha/4")
    assert successor.dirty and successor.checksum == checksum
    with pytest.raises(PublicationError, match="changed"):
        await successor.save()
    await successor.save(as_new=True)


async def test_late_load_and_restore_ownership_and_newer_generation(tmp_path):
    c, result = controller(tmp_path)
    started, release = asyncio.Event(), asyncio.Event()

    async def paused(function, *args, **kwargs):
        value = function(*args, **kwargs)
        started.set()
        await release.wait()
        return value

    c.io_bound = paused
    task = asyncio.create_task(c.open_result(result.result_id, "old", 1))
    await started.wait()
    newer = PickerController(c.tab, c.store, immediate)
    await newer.open_result(result.result_id, "new", 2)
    release.set()
    assert not await task
    assert newer.tab["picker_draft"]["selection"]["name"] == "new"
    newer.discard()
    assert "picker_draft" not in newer.tab


async def test_changed_source_preserves_draft_and_blocks_edits(tmp_path):
    c, result = controller(tmp_path)
    await c.open_result(result.result_id, "draft", 2)
    c.set_selected(c.context(), "alpha/2", True)
    before = json.loads(json.dumps(c.tab["picker_draft"]))
    (result.directory / "guides.tsv").write_text("corrupt\n")
    successor = PickerController(c.tab, c.store, immediate)
    with pytest.raises(ManifestValidationError):
        await successor.restore()
    assert successor.selection is None and successor.result is None
    assert successor.tab["picker_draft"] == before
    assert not await successor.save()


def test_discovery_summaries_do_not_load_sources_and_bad_records_are_issues(tmp_path, monkeypatch):
    c, result = controller(tmp_path)
    loaded = c.store.save(GuideSelection.create(result, "name", 1))
    root = c.store.storage.selection_root()
    (root / "broken.json").write_text("{}")
    (root / "symlink.json").symlink_to(root / (loaded.selection.selection_id + ".json"))
    monkeypatch.setattr(SelectionStore, "result", Mock(side_effect=AssertionError("must not load")))
    records, issues = c.store.discover()
    assert [r.name for r in records] == ["name"]
    assert {i.filename for i in issues} == {"broken.json", "symlink.json"}
    with pytest.raises(ManifestValidationError):
        c.store.load("../unsafe")


@pytest.mark.parametrize("imported", [False, True])
@pytest.mark.parametrize("over", [False, True])
def test_assembly_budget_exact_boundary_before_assembler(tmp_path, monkeypatch, imported, over):
    c, result = controller(tmp_path)
    loaded = c.store.save(GuideSelection.create(result, "name", 1, ("alpha/2",)))
    table = saved_table(c.store, loaded.selection.selection_id, loaded.record_sha256)
    if imported:
        path = tmp_path / "selection.tsv"
        path.write_bytes(table_bytes(table, "long"))
        table = import_selection_table(path)
        shutil.move(c.store.storage.results, tmp_path / "unavailable")
    spacer_length = len(table.rows[0]["spacer_sequence"])

    # String lengths model large fragments without constructing an assembled output.
    class LengthOnly:
        def __len__(self):
            return ASSEMBLED_BASE_LIMIT - spacer_length + int(over)

    scaffold = Scaffold("model", "0" * 64, (("a", LengthOnly()),), leading_slot=True)
    assembler = Mock(return_value=tmp_path / "output")
    monkeypatch.setattr(picker_io_module, "assemble_constructs", assembler)
    monkeypatch.setattr(picker_io_module, "zip_outputs", lambda *_: tmp_path / "zip")
    assert assembly_summary(table, (scaffold,)).total_bases == ASSEMBLED_BASE_LIMIT + int(over)
    if over:
        with pytest.raises(InputValidationError, match="10,000,001"):
            construct_download(table, (scaffold,), tmp_path, c.store.storage)
        assembler.assert_not_called()
    else:
        construct_download(table, (scaffold,), tmp_path, c.store.storage)
        assembler.assert_called_once()


def test_many_target_small_inputs_expand_over_budget_before_assembly(tmp_path, monkeypatch):
    c, _ = controller(tmp_path)
    table = SelectionTable(
        tuple({"target_id": str(i), "spacer_sequence": "A" * 21} for i in range(1000)), {}, 1
    )
    scaffold = Scaffold("small", "0" * 64, (("a", "A" * 10000),), leading_slot=True)
    assembler = Mock()
    monkeypatch.setattr(picker_io_module, "assemble_constructs", assembler)
    with pytest.raises(InputValidationError, match="10,021,000"):
        construct_download(table, (scaffold,), tmp_path, c.store.storage)
    assembler.assert_not_called()


def test_fresh_export_checksum_and_owned_transient_expiry(tmp_path):
    c, result = controller(tmp_path)
    loaded = c.store.save(GuideSelection.create(result, "name", 1))
    c.store.save(loaded.selection, expected_sha256=loaded.record_sha256)
    with pytest.raises(PublicationError, match="changed"):
        fresh_saved(c.store, loaded.selection.selection_id, loaded.record_sha256)
    workspace = new_workspace(c.store.storage)
    marker = workspace / "lease.json"
    lease = json.loads(marker.read_text())
    lease["expires"] = 0
    marker.write_text(json.dumps(lease))
    unowned = workspace.parent / "unowned"
    unowned.mkdir()
    expire_workspaces(c.store.storage)
    assert not workspace.exists() and unowned.exists()
    with pytest.raises(InputValidationError, match="exceeds"):
        snapshot_bytes(b"1234", 3, c.store.storage)


async def test_upload_server_limits_before_read_and_scaffold_count(tmp_path, monkeypatch):
    monkeypatch.setattr(PickerPage, "warn_inputs", Mock())
    c, _ = controller(tmp_path)
    page = PickerPage(c)
    messages = []
    page.restriction_choice = Mock()
    page.message = messages.append
    file = SimpleNamespace(size=lambda: 20_000_001, read=Mock(side_effect=AssertionError("read")))
    with pytest.raises(InputValidationError, match="20,000,000"):
        await page.read_upload(SimpleNamespace(file=file), 20_000_000)
    file.read.assert_not_called()
    file.size = lambda: 2_000_001
    with pytest.raises(InputValidationError, match="2,000,000"):
        await page.read_upload(SimpleNamespace(file=file), 2_000_000)
    scaffold = Scaffold("model", "0" * 64, (("a", "A"),))
    page.scaffolds = [(scaffold, 1)] * 10
    await page.upload_scaffold(SimpleNamespace(file=file))
    assert messages[-1] == "UI limit is 10 scaffolds"


async def test_stale_page_completion_cannot_apply_ui_results(tmp_path, monkeypatch):
    c, _ = controller(tmp_path)
    page = PickerPage(c)
    started, release = asyncio.Event(), asyncio.Event()

    async def paused(*_):
        started.set()
        await release.wait()
        return "old download"

    monkeypatch.setattr("crispr_drawer.picker_app.run.io_bound", paused)
    task = asyncio.create_task(page.io(lambda: None))
    await started.wait()
    PickerController(c.tab, c.store, immediate)
    release.set()
    with pytest.raises(StalePage):
        await task
