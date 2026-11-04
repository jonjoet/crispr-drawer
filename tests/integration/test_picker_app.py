"""NiceGUI user simulation covers Python page flow, never chart JavaScript."""

import asyncio
import json
import zipfile
from unittest.mock import Mock

import pytest
from nicegui import ui
from nicegui.elements.upload_files import SmallFileUpload
from test_guide_selections import make_bundle, reseal

from crispr_drawer.picker_io import table_download
from crispr_drawer.selection_exports import import_selection_table, selection_table, table_bytes
from crispr_drawer.selections import GuideSelection, SelectionStore

pytest_plugins = ["nicegui.testing.user_plugin"]
pytestmark = pytest.mark.nicegui_main_file("tests/browser/user_app.py")


@pytest.fixture(autouse=True)
def picker_storage(tmp_path, monkeypatch):
    storage, bundle = make_bundle(tmp_path)
    for name in ("scratch", "genomes", "results", "selections"):
        monkeypatch.setenv("CRISPR_DRAWER_" + name.upper(), str(getattr(storage, name)))
    return storage, bundle


async def open_fixture(user, picker_storage):
    await user.open("/")
    await user.should_see("1 completed guide results")
    choice = next(iter(user.find("Completed guide result").elements))
    with user.client:
        choice.set_value(picker_storage[1].name)
    user.find("Open result").click()
    await user.should_see("Choose individual guides")


async def test_open_select_cap_failed_target_save_and_exports(user, picker_storage, monkeypatch):
    await open_fixture(user, picker_storage)
    grid = next(iter(user.find(ui.aggrid).elements))
    fields = [column.get("field") for column in grid.options["columnDefs"]]
    assert "spacer_sequence" in fields and "pam_sequence" in fields
    assert "guide_sequence" not in fields
    assert grid.options["rowData"][0]["spacer_sequence"] == "ACGTCAGATCGTACGATCAGT"
    assert grid.options["rowData"][0]["pam_sequence"] == "TTTA"
    user.find(ui.aggrid).trigger("cellEditRequest", {"guide_id": "alpha/2", "selected": True})
    await user.should_see("1 selected")
    user.find(content="Save", kind=ui.button).click()
    await user.should_see("Selection saved")
    exports = Mock(wraps=table_download)
    monkeypatch.setattr("crispr_drawer.picker_app.table_download", exports)
    for layout in ("original", "long", "wide"):
        select = next(iter(user.find("Selected-table layout").elements))
        with user.client:
            select.set_value(layout)
        user.find("Download selected table ZIP").click()
        expected = ("original", "long", "wide").index(layout) + 1
        for _ in range(100):
            if exports.call_count == expected:
                break
            await asyncio.sleep(0.01)
        await user.should_see("Table and provenance ZIP ready")
        assert exports.call_args.args[3] == layout
        assert exports.call_args.args[2]  # The displayed saved checksum is passed.
    user.find("failed · 0/3 · 0 guides · failed").click()
    await user.should_see("Target failed; no guides available")
    await user.should_see("alpha/2")  # Tray membership survives target navigation.


async def test_invalid_upload_preserves_picker_and_import_assembly_calls(
    user, picker_storage, monkeypatch
):
    await open_fixture(user, picker_storage)
    user.find(ui.aggrid).trigger("cellEditRequest", {"guide_id": "alpha/2", "selected": True})
    await user.should_see("1 selected")
    with user.client:
        next(iter(user.find(ui.radio).elements)).set_value("Imported table")
    uploads = user.find(ui.upload).elements
    table_upload = next(e for e in uploads if e.label.startswith("Selection table"))
    await table_upload.handle_uploads(
        [SmallFileUpload(name="../../evil.tsv", content_type="text/plain", _data=b"broken")]
    )
    await user.should_see("table")
    await user.should_see("1 selected")
    assert not (picker_storage[0].scratch / "evil.tsv").exists()


async def test_empty_save_missing_source_and_bad_result_are_actionable(user, picker_storage):
    await open_fixture(user, picker_storage)
    user.find(content="Save", kind=ui.button).click()
    await user.should_see("Selection saved")
    user.find("Build constructs ZIP").click()
    await user.should_see("select at least one complete target")
    (picker_storage[1] / "guides.tsv").write_text("corrupt\n")
    user.find(content="Save", kind=ui.button).click()
    await user.should_see("cannot load completed guide result")
    user.find("Refresh results and records").click()
    # Discovery deliberately checks metadata only; consumed corruption is reported on open/save.
    await user.should_see("1 completed guide results")


async def test_save_conflict_retains_draft_and_save_as_new_recovers(user, picker_storage):
    await open_fixture(user, picker_storage)
    user.find(ui.aggrid).trigger("cellEditRequest", {"guide_id": "alpha/2", "selected": True})
    user.find(content="Save", kind=ui.button).click()
    await user.should_see("Selection saved")
    store = SelectionStore(picker_storage[0])
    summaries, _ = store.discover()
    loaded = store.load(summaries[0].selection_id)
    store.save(loaded.selection.add(loaded.result, "alpha/4"), expected_sha256=loaded.record_sha256)
    user.find(ui.aggrid).trigger("cellEditRequest", {"guide_id": "alpha/1", "selected": True})
    user.find(content="Save", kind=ui.button).click()
    await user.should_see("selection changed since it was loaded")
    await user.should_see("2 selected")
    await user.should_see("Unsaved changes")
    user.find(content="Save as new", kind=ui.button).click()
    await user.should_see("Saved as a new shared record")
    assert len(store.discover()[0]) == 2


async def test_successful_zero_target_and_warning_are_visible(user, picker_storage):
    bundle = picker_storage[1]
    metadata = json.loads((bundle / "run_metadata.json").read_bytes())
    metadata["targets"][-1]["status"] = "succeeded"
    metadata["targets"][-1]["error"] = None
    reseal(bundle, metadata)
    await open_fixture(user, picker_storage)
    await user.should_see("engine_warning")
    user.find("failed · 0/3 · 0 guides · succeeded").click()
    await user.should_see("Successful target with zero guides")


@pytest.fixture
def pages(monkeypatch):
    import crispr_drawer.picker_app as picker_app

    captured = []
    original = picker_app.PickerPage.__init__

    def capture(self, *args, **kwargs):
        original(self, *args, **kwargs)
        captured.append(self)

    monkeypatch.setattr(picker_app.PickerPage, "__init__", capture)
    return captured


async def test_reopened_picks_are_in_initial_chart_options(user, picker_storage, pages):
    await open_fixture(user, picker_storage)
    user.find(ui.aggrid).trigger("cellEditRequest", {"guide_id": "alpha/2", "selected": True})
    user.find(content="Save", kind=ui.button).click()
    await user.should_see("Selection saved")
    page = pages[-1]
    previous_chart = page.chart.id
    with user.client:
        page.record_choice.set_value(page.controller.selection.selection_id)
    user.find("Reopen record").click()
    for _ in range(100):
        if page.chart.id != previous_chart:
            break
        await asyncio.sleep(0.01)
    assert page.chart.id != previous_chart
    overlay = next(s for s in page.chart.options["series"] if s["id"] == "selection")
    assert [guide["guide_id"] for guide in overlay["data"]] == ["alpha/2"]


async def test_restriction_flags_keep_picks_until_explicit_removal(user, picker_storage, pages):
    await open_fixture(user, picker_storage)
    user.find(ui.aggrid).trigger("cellEditRequest", {"guide_id": "alpha/2", "selected": True})
    await user.should_see("1 selected")
    user.find(content="Save", kind=ui.button).click()
    await user.should_see("Selection saved")
    page = pages[-1]
    with user.client:
        page.restriction_choice.set_value(["MboI"])
    await user.should_see("Screening enzymes: MboI. Picks unchanged.")
    assert page.controller.selection.guide_ids == ("alpha/2",)
    assert not page.controller.dirty
    assert "MboI" in page.rows["alpha/2"]["restriction_sites"]
    user.find("Remove matching selected guides").click()
    await user.should_see("Removed 1 matching selected guides across all targets.")
    assert page.controller.selection.guide_ids == () and page.controller.dirty


async def test_equal_canonical_enzyme_choice_does_not_render_again(user, picker_storage, pages):
    await open_fixture(user, picker_storage)
    page = pages[-1]
    with user.client:
        page.restriction_choice.set_value(["MboI", "EcoRI"])
    await user.should_see("Screening enzymes: EcoRI, MboI. Picks unchanged.")
    generation, chart_id = page.controller.generation, page.chart.id
    selection, dirty = page.controller.selection, page.controller.dirty
    with user.client:
        page.restriction_choice.set_value(["MboI", "EcoRI", "MboI"])
    for _ in range(100):
        if page.restriction_choice.value == ["EcoRI", "MboI"]:
            break
        await asyncio.sleep(0.01)
    assert page.restriction_choice.value == ["EcoRI", "MboI"]
    assert page.controller.generation == generation and page.chart.id == chart_id
    assert page.controller.selection == selection and page.controller.dirty == dirty
    await user.should_see("Screening enzymes: EcoRI, MboI. Picks unchanged.")


@pytest.mark.parametrize("source", ["Current saved selection", "Imported table"])
async def test_assembly_restriction_report_for_both_sources(
    user, picker_storage, pages, source, monkeypatch, tmp_path
):
    from crispr_drawer.constructs import Scaffold

    await open_fixture(user, picker_storage)
    page = pages[-1]
    with user.client:
        page.cap.set_value(1)
    user.find("Apply name and count").click()
    await user.should_see("Name and per-target count updated")
    user.find(ui.aggrid).trigger("cellEditRequest", {"guide_id": "alpha/2", "selected": True})
    user.find(content="Save", kind=ui.button).click()
    await user.should_see("Selection saved")
    with user.client:
        page.restriction_choice.set_value(["MboI"])
    await user.should_see("Screening enzymes: MboI. Picks unchanged.")
    loaded = page.controller.store.load(page.controller.selection.selection_id)
    table_path = tmp_path / "import.tsv"
    table_path.write_bytes(table_bytes(selection_table(loaded), "long"))
    page.imported = import_selection_table(table_path)
    page.scaffolds = [(Scaffold("body", "0" * 64, (("part", "GATTACA"),), leading_slot=True), 7)]
    download = Mock()
    monkeypatch.setattr("crispr_drawer.picker_app.ui.download.file", download)
    with user.client:
        page.assembly_source.set_value(source)
    user.find("Build constructs ZIP").click()
    await user.should_see("1/1 constructs flagged")
    with zipfile.ZipFile(download.call_args.args[0]) as archive:
        assert b"MboI" in archive.read("restriction-sites.tsv")
        provenance = json.loads(archive.read("provenance.json"))
        assert provenance["input_kind"] == (
            "saved_selection" if source == "Current saved selection" else "imported_selection_table"
        )
    assert page.controller.selection.guide_ids == ("alpha/2",)
    assert not page.controller.dirty


async def test_busy_scaffold_edits_restore_state_and_stale_page_cannot_render(user, pages):
    await user.open("/")
    await user.should_see("1 completed guide results")
    page = pages[-1]
    upload = next(e for e in user.find(ui.upload).elements if e.label == "Scaffold FASTA")
    await upload.handle_uploads(
        [SmallFileUpload(name="single.fa", content_type="text/plain", _data=b">body\nGATTACA\n")]
    )
    await user.should_see("Scaffold ready")
    with user.client:
        page.scaffold_slot(0, "leading_slot", True)
    reached, release = asyncio.Event(), asyncio.Event()

    async def delayed():
        reached.set()
        await release.wait()

    with user.client:
        task = asyncio.create_task(page.perform("Delayed I/O", delayed))
    await asyncio.wait_for(reached.wait(), 2)
    try:
        assert all(not e.enabled for e in user.find(ui.checkbox).elements)
        with user.client:
            leading = next(
                e for e in user.find(ui.checkbox).elements if e.text.startswith("Leading")
            )
            leading.set_value(False)
            trailing = next(
                e for e in user.find(ui.checkbox).elements if e.text.startswith("Trailing")
            )
            trailing.set_value(True)
        assert {e.text: e.value for e in user.find(ui.checkbox).elements} == {
            "Leading slot scaffold-1": True,
            "Trailing slot scaffold-1": False,
        }
        assert page.scaffolds[0][0].leading_slot
        assert not page.scaffolds[0][0].trailing_slot
    finally:
        release.set()
        await task
    assert all(e.enabled for e in user.find(ui.checkbox).elements)
    with user.client:
        page.scaffold_slot(0, "leading_slot", False)
        page.scaffold_slot(0, "trailing_slot", True)
    assert not page.scaffolds[0][0].leading_slot
    assert page.scaffolds[0][0].trailing_slot
    page.controller.tab["picker_owner"] = "replacement page"
    before = tuple(page.scaffold_view.descendants())
    with user.client:
        page.working = True
        page.scaffold_slot(0, "leading_slot", True)
        page.render_scaffolds()
    assert tuple(page.scaffold_view.descendants()) == before
    assert not page.scaffolds[0][0].leading_slot


@pytest.mark.parametrize("layout", ["long", "wide"])
async def test_import_preview_uses_validated_order_without_source(
    user, picker_storage, pages, layout
):
    store = SelectionStore(picker_storage[0])
    result = store.result("example")
    selection = GuideSelection.create(result, "preview", 2)
    for guide_id in ("beta/1", "alpha/1", "beta/2", "alpha/2"):
        selection = selection.add(result, guide_id)
    table = selection_table(store.save(selection))
    lines = table_bytes(table, layout).splitlines(keepends=True)
    content = lines[0] + b"".join(reversed(lines[1:]))
    # The preview must work when the original bundle is unavailable.
    (picker_storage[1] / "run_metadata.json").unlink()
    await user.open("/")
    await user.should_see("0 completed guide results")
    with user.client:
        next(iter(user.find(ui.radio).elements)).set_value("Imported table")
    upload = next(e for e in user.find(ui.upload).elements if e.label.startswith("Selection table"))
    await upload.handle_uploads(
        [SmallFileUpload(name=f"{layout}.tsv", content_type="text/plain", _data=content)]
    )
    await user.should_see("Selection table ready")
    page = pages[-1]
    previews = [e for e in page.import_preview.descendants() if isinstance(e, ui.table)]
    assert len(previews) == 2
    assert [e.text for e in page.import_preview.descendants() if isinstance(e, ui.label)] == [
        "alpha · target 1",
        "beta · target 2",
    ]
    assert [row for preview in previews for row in preview.rows] == [
        {field: row[field] for field in ("guide_order", "guide_id", "spacer_sequence")}
        for row in table.rows
    ]
    assert all(not col.get("sortable", False) for p in previews for col in p.columns)
    assert not (picker_storage[1] / "run_metadata.json").exists()


async def test_result_link_preserves_same_saved_or_dirty_draft_and_always_strips_query(
    user, picker_storage, pages, monkeypatch
):
    await open_fixture(user, picker_storage)
    page = pages[-1]
    user.find(ui.aggrid).trigger("cellEditRequest", {"guide_id": "alpha/2", "selected": True})
    user.find(content="Save", kind=ui.button).click()
    await user.should_see("Selection saved")
    before = (page.controller.selection, page.controller.checksum, page.controller.generation)
    scripts = Mock()
    monkeypatch.setattr(ui, "run_javascript", scripts)
    with user.client:
        await page.open_link("example")
    assert (
        page.controller.selection,
        page.controller.checksum,
        page.controller.generation,
    ) == before
    assert not page.controller.dirty
    with user.client:
        await page.open_target("beta")
        page.pick(page.controller.context(), {"guide_id": "beta/1", "selected": True})
        await page.open_link("example")
    assert page.controller.dirty and page.controller.selection.guide_ids == ("alpha/2", "beta/1")
    with user.client, pytest.raises(ValueError, match="discovered"):
        await page.open_link("../outside")
    assert page.controller.selection.guide_ids == ("alpha/2", "beta/1")
    assert sum("replaceState" in call.args[0] for call in scripts.call_args_list) == 3


async def test_result_link_keep_discard_and_failed_open_preserve_correct_draft(
    user, picker_storage, pages, monkeypatch
):
    import shutil

    await open_fixture(user, picker_storage)
    page = pages[-1]
    clone = picker_storage[1].parent / "other"
    shutil.copytree(picker_storage[1], clone)
    metadata = json.loads((clone / "run_metadata.json").read_bytes())
    metadata["result_id"] = "other"
    metadata["download_archive"] = "other.jbrowse.zip"
    from crispr_drawer.serialization import canonical_json_bytes

    (clone / "run_metadata.json").write_bytes(canonical_json_bytes(metadata))
    with user.client:
        await page.refresh()
        page.pick(page.controller.context(), {"guide_id": "alpha/2", "selected": True})

    async def keep():
        return False

    monkeypatch.setattr(page, "confirm_replacement", keep)
    with user.client:
        await page.open_link("other")
    assert page.controller.result.result_id == "example"
    assert page.controller.selection.guide_ids == ("alpha/2",)

    async def discard():
        return True

    monkeypatch.setattr(page, "confirm_replacement", discard)
    (clone / "guides.tsv").write_text("corrupt")
    with user.client, pytest.raises(ValueError):
        await page.open_link("other")
    assert page.controller.result.result_id == "example"
    assert page.controller.selection.guide_ids == ("alpha/2",)
    (clone / "guides.tsv").write_bytes((picker_storage[1] / "guides.tsv").read_bytes())
    with user.client:
        await page.open_link("other")
    assert page.controller.result.result_id == "other"
    assert page.controller.selection.guide_ids == ()
