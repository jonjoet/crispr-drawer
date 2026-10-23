"""NiceGUI adapter for completed results; importing the CLI never starts this server."""

from __future__ import annotations

import argparse
import json
import logging
import math
from collections.abc import Awaitable, Callable
from dataclasses import replace
from itertools import groupby
from pathlib import Path
from typing import Any, cast

from nicegui import app, events, run, ui

from crispr_drawer.config import ConfigurationError, StorageConfig
from crispr_drawer.constructs import Scaffold, read_scaffold
from crispr_drawer.errors import CrisprDrawerError, InputValidationError
from crispr_drawer.picker import PickerController, guide_rows, selection_overlay, track_options
from crispr_drawer.picker_io import (
    ASSEMBLED_BASE_LIMIT,
    SCAFFOLD_BYTE_LIMIT,
    SCAFFOLD_COUNT_LIMIT,
    TABLE_BYTE_LIMIT,
    assembly_summary,
    construct_download,
    expire_workspaces,
    new_workspace,
    read_annotations,
    saved_table,
    snapshot_bytes,
    table_download,
)
from crispr_drawer.selection_exports import SelectionTable, import_selection_table
from crispr_drawer.selections import SelectionStore
from crispr_drawer.ui import scan_completed_guide_results


class StalePage(Exception):
    """An awaited completion belongs to a replaced page or target."""


def positive_count(value: object) -> int:
    if (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or not math.isfinite(value)
        or value < 1
    ):
        raise InputValidationError("Guides per target must be a positive integer")
    if value != int(value):
        raise InputValidationError("Guides per target must be a positive integer")
    return int(value)


class PickerPage:
    def __init__(self, controller: PickerController) -> None:
        self.controller = controller
        self.storage = controller.store.storage
        self.working = False
        self.discovered: set[str] = set()
        self.chart: ui.echart | None = None
        self.grid: ui.aggrid | None = None
        self.options: dict[str, Any] = {}
        self.rows: dict[str, dict[str, Any]] = {}
        self.scaffolds: list[tuple[Scaffold, int]] = []
        self.imported: SelectionTable | None = None
        self.command_buttons: list[ui.button] = []
        self.scaffold_controls: list[ui.checkbox | ui.button] = []

    def build(self) -> None:
        ui.add_css(
            "button:focus-visible, input:focus-visible {outline:3px solid #2563eb;} "
            ".picker-track {min-width:450px;}"
        )
        ui.label("The CRISPR Drawer · Guide picker").classes("text-2xl font-bold")
        ui.label(
            "Save to keep this selection after server restart. "
            "Unsaved drafts stay in this tab for up to 24 hours."
        )
        self.status = ui.label("Ready").classes("text-blue-900").mark("status")
        with ui.tabs().classes("w-full") as tabs:
            picker_tab = ui.tab("Completed guides")
            assemble_tab = ui.tab("Assemble from table")
        with ui.tab_panels(tabs, value=picker_tab).classes("w-full"):
            with ui.tab_panel(picker_tab):
                with ui.row().classes("items-end w-full"):
                    self.result_choice = ui.select({}, label="Completed guide result").classes(
                        "w-96"
                    )
                    self.button("Refresh results and records", self.refresh)
                    self.button("Open result", self.open_result)
                self.result_issues = ui.column().classes("w-full")
                with ui.row().classes("items-end"):
                    self.name = ui.input("Selection name", value="My selection").classes("w-80")
                    self.cap = ui.number("Guides per target", value=3, min=1, step=1, precision=0)
                    self.button("Apply name and count", self.apply_setup)
                    self.button("Discard draft", self.discard)
                with ui.row().classes("items-end"):
                    self.record_choice = ui.select({}, label="Shared saved record").classes("w-96")
                    self.button("Reopen record", self.reopen)
                    self.button("Save", self.save)
                    self.button("Save as new", self.save_as_new)
                self.summary = ui.label("Open a completed result to begin.").mark(
                    "selection-summary"
                )
                self.save_hint = ui.label("")
                with ui.row().classes("w-full items-start flex-nowrap"):
                    self.navigator = ui.column().classes("w-64 shrink-0")
                    self.target_view = ui.column().classes("grow min-w-0")
                ui.label("Selection tray · all targets").classes("text-xl")
                self.tray = ui.column().classes("w-full").mark("selection-tray")
                with ui.row().classes("items-center"):
                    self.layout = ui.select(
                        ["original", "long", "wide"], value="long", label="Selected-table layout"
                    )
                    self.button("Download selected table ZIP", self.export_table)
                ui.separator()
                ui.label("Build constructs from saved selection").classes("text-xl")
                self.button("Build saved-selection constructs ZIP", self.assemble_saved)
            with ui.tab_panel(assemble_tab):
                ui.label(
                    "Reuse a library-format long or wide TSV with new scaffolds. "
                    "Source claims remain unverified; no result directory is needed."
                )
                ui.upload(
                    label="Selection table (20 MB)",
                    auto_upload=True,
                    max_file_size=TABLE_BYTE_LIMIT,
                    on_upload=self.upload_table,
                    on_rejected=lambda: self.message("Table upload rejected by size limit"),
                )
                self.import_summary = ui.label("No selection table uploaded").mark("import-summary")
                self.import_preview = ui.column().classes("w-full import-preview")
                self.button("Build imported-table constructs ZIP", self.assemble_imported)
        ui.separator()
        ui.label("Scaffolds · independent of picks; used by either assembly view").classes(
            "text-xl"
        )
        ui.label(
            "1–10 FASTAs, 2 MB each, 20 MB combined. End slots default off. "
            f"UI limit: {ASSEMBLED_BASE_LIMIT:,} total assembled bases per request. "
            "Scaffold uploads may need re-upload after reload."
        )
        self.scaffold_name = ui.input("Name for next scaffold", value="scaffold-1")
        ui.upload(
            label="Scaffold FASTA",
            auto_upload=True,
            max_file_size=SCAFFOLD_BYTE_LIMIT,
            on_upload=self.upload_scaffold,
            on_rejected=lambda: self.message("Scaffold upload rejected by size limit"),
        )
        self.scaffold_view = ui.column().classes("w-full")
        self.budget_label = ui.label(
            "Assembly uses source-table spacer order, one target per construct."
        )

    def button(self, label: str, operation: Callable[[], Awaitable[None]]) -> ui.button:
        button = ui.button(label, on_click=lambda: self.perform(label, operation))
        self.command_buttons.append(button)
        return button

    def message(self, text: str) -> None:
        if self.controller.owns_tab():
            self.status.set_text(text)

    async def io(self, function: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        generation = self.controller.generation
        if not self.controller.owns_tab():
            raise StalePage
        result = await run.io_bound(function, *args, **kwargs)
        if not self.controller.owns_tab() or generation != self.controller.generation:
            raise StalePage
        return result

    async def perform(self, label: str, operation: Callable[[], Awaitable[None]]) -> None:
        if not self.controller.owns_tab():
            return
        if self.working:
            self.message("Finish the current operation, then try again")
            return
        self.working = True
        self.message(label + "…")
        self.update_controls()
        try:
            await operation()
        except StalePage:
            pass
        except (CrisprDrawerError, ConfigurationError, OSError, ValueError) as error:
            self.message(str(error))
        finally:
            self.working = False
            if self.controller.owns_tab():
                self.update_controls()

    def update_controls(self) -> None:
        for control in [*self.command_buttons, *self.scaffold_controls]:
            control.set_enabled(not self.working)

    async def confirm_replacement(self) -> bool:
        if not self.controller.owns_tab():
            return False
        raw = self.controller.tab.get("picker_draft")
        if not isinstance(raw, dict) or not raw.get("dirty"):
            return True
        with ui.dialog() as dialog, ui.card():
            ui.label("Discard unsaved changes in this tab?")
            ui.button("Keep draft", on_click=lambda: dialog.submit(False))
            ui.button("Discard changes", on_click=lambda: dialog.submit(True))
        result = await dialog
        return self.controller.owns_tab() and result is True

    async def refresh(self) -> None:
        completed, issues = await self.io(scan_completed_guide_results, self.storage.results)
        choices = {
            r.result_id: f"{r.result_id} · {r.created_at} · "
            f"{r.enzyme} · {r.target_count} targets"
            for r in completed
        }
        self.discovered = set(choices)
        self.result_choice.set_options(choices)
        self.result_issues.clear()
        with self.result_issues:
            for issue in issues:
                ui.label(f"Result {issue.entry_name}: {issue.message}")
        await self.refresh_records()
        self.message(
            f"{len(choices)} completed guide results. "
            "Saved records are shared by everyone with access."
        )

    async def refresh_records(self) -> None:
        records, issues = await self.io(self.controller.store.discover)
        self.record_choice.set_options(
            {
                r.selection_id: f"{r.name} · {r.result_id} · {r.updated_at} · {r.selection_id[:8]}"
                for r in records
            }
        )
        with self.result_issues:
            for issue in issues:
                ui.label(f"Saved record {issue.filename}: {issue.message}")

    async def open_result(self) -> None:
        result_id = self.result_choice.value
        if result_id not in self.discovered:
            raise InputValidationError("choose a discovered completed guide result")
        if await self.confirm_replacement() and await self.controller.open_result(
            result_id, self.name.value, positive_count(self.cap.value)
        ):
            await self.render_current()

    async def reopen(self) -> None:
        if not self.record_choice.value:
            raise InputValidationError("choose a saved record")
        if await self.confirm_replacement() and await self.controller.reopen(
            self.record_choice.value
        ):
            await self.render_current()

    async def discard(self) -> None:
        if await self.confirm_replacement():
            self.controller.discard()
            self.target_view.clear()
            self.navigator.clear()
            self.tray.clear()
            self.chart, self.grid = None, None
            self.sync_summary()
            self.message("Draft discarded")

    async def apply_setup(self) -> None:
        try:
            self.controller.setup(self.name.value, positive_count(self.cap.value))
        finally:
            if self.controller.selection:
                self.cap.set_value(self.controller.selection.max_guides_per_target)
                self.name.set_value(self.controller.selection.name)
        self.sync_summary()
        self.message("Name and per-target count updated")

    async def save(self) -> None:
        if await self.controller.save():
            self.sync_summary()
            await self.refresh_records()
            self.message("Selection saved")

    async def save_as_new(self) -> None:
        if await self.controller.save(as_new=True):
            self.sync_summary()
            await self.refresh_records()
            self.message("Saved as a new shared record")

    def sync_summary(self) -> None:
        if not self.controller.owns_tab():
            return
        selection = self.controller.selection
        if selection is None:
            self.summary.set_text(
                "No valid selection loaded. Preserved drafts need reopen or discard."
            )
            self.save_hint.set_text("Open a result to begin")
            return
        self.summary.set_text(
            f"{selection.name} · {len(selection.guide_ids)} selected · "
            f"{selection.max_guides_per_target} guides per target · "
            f"{'Unsaved changes' if self.controller.dirty else 'Saved'}"
        )
        self.summary.props(
            "data-draft="
            + json.dumps(
                json.dumps(
                    {
                        "ids": selection.guide_ids,
                        "dirty": self.controller.dirty,
                        "checksum": self.controller.checksum,
                        "selection_id": selection.selection_id,
                    }
                )
            )
        )
        self.save_hint.set_text(
            "Save changes to export"
            if self.controller.dirty
            else "Saved selection is ready for export"
        )
        self.name.set_value(selection.name)
        self.cap.set_value(selection.max_guides_per_target)
        self.render_navigator()
        self.render_tray()

    def render_navigator(self) -> None:
        result, selection = self.controller.result, self.controller.selection
        if result is None or selection is None:
            return
        self.navigator.clear()
        with self.navigator:
            for target in result.targets:
                count = sum(g.startswith(target.target_id + "/") for g in selection.guide_ids)
                label = f"{target.target_id} · {count}/{selection.max_guides_per_target} · "
                label += f"{target.guide_count} guides · {target.status}"
                ui.button(
                    label,
                    on_click=lambda t=target.target_id: self.perform(
                        "Open target", lambda: self.open_target(t)
                    ),
                ).props("flat align=left")
                if target.original_fasta_id != target.target_id:
                    ui.label("FASTA ID: " + target.original_fasta_id)

    async def open_target(self, target_id: str) -> None:
        if self.controller.choose_target(target_id):
            await self.render_current()

    async def render_current(self) -> None:
        result, selection = self.controller.result, self.controller.selection
        if result is None or selection is None or not self.controller.owns_tab():
            return
        target = next(t for t in result.targets if t.target_id == self.controller.active_target)
        annotations = await self.io(read_annotations, result)
        options = await self.io(track_options, result, target, annotations)
        rows = await self.io(guide_rows, result, target.target_id, selection.guide_ids)
        initial_selection = selection_overlay(options, selection.guide_ids)["series"][0]
        for series in options["series"]:
            if series["id"] == initial_selection["id"]:
                series.update(initial_selection)
        self.options, self.rows = options, {r["guide_id"]: r for r in rows}
        context = self.controller.context()
        self.target_view.clear()
        with self.target_view:
            ui.label(f"{target.target_id} · {target.status}").classes("text-xl")
            ui.label(target.description)
            if target.error:
                ui.label(target.error)
            for warning in result.warnings:
                if warning["target_id"] == target.target_id:
                    ui.label(f"{warning['category']}: {warning['message']}")
            ui.label(
                "Blue: + strand · Purple: − strand · Gold: PAM · Outline: selected. "
                "Cut positions unavailable. Coordinates are [start, end)."
            )
            if not annotations:
                ui.label("No annotation supplied")
            if not rows:
                ui.label(
                    "Target failed; no guides available"
                    if target.status == "failed"
                    else "Successful target with zero guides"
                )
            self.chart = ui.echart(options, renderer="canvas").classes("w-full picker-track")
            self.chart.style(f"height:{max(330, len(options['yAxis']['data']) * 27 + 110)}px")
            chart_id = self.chart.id
            self.chart.on(
                "chart:click",
                lambda e: self.pick(context, e.args),
                js_handler="e => {if(e.seriesId === 'guides') {"
                f"const c=getElement({chart_id}).chart;"
                "const selected=c.getOption().series.find(s=>s.id==='selection').data"
                ".some(d=>d.guide_id===e.data.guide_id);"
                "emit({guide_id:e.data.guide_id,selected:!selected});}}",
            )
            ui.button("Reset view", on_click=lambda: self.locate(context, None))
            self.grid = (
                ui.aggrid(
                    {
                        "columnDefs": [
                            {
                                "field": "selected",
                                "headerName": "Selected",
                                "editable": True,
                                "cellDataType": "boolean",
                                "width": 105,
                                "filter": False,
                                ":suppressKeyboardEvent": "p=>p.event.shiftKey",
                            },
                            {"field": "guide_id", "headerName": "Canonical ID", "width": 210},
                            {
                                "field": "locate",
                                "headerName": "Locate",
                                "filter": False,
                                "sortable": False,
                                "width": 90,
                                ":cellRenderer": "p => {"
                                "const b=document.createElement('button');b.textContent='Locate';"
                                "b.setAttribute('aria-label','Locate '+p.data.guide_id);"
                                "b.onclick=()=>p.api.dispatchEvent({type:'locateGuide',"
                                "data:{guide_id:p.data.guide_id}});"
                                "return b;}",
                            },
                            *[
                                {"field": field, "width": 100}
                                for field in ("rank", "start", "end", "strand")
                            ],
                            {
                                "field": "score_value",
                                "headerName": result.parameters.score_label,
                                "filter": "agNumberColumnFilter",
                                ":valueFormatter": "p=>p.data.score_text",
                            },
                            *[
                                {"field": field}
                                for field in ("guide_sequence", "spacer_sequence", "gc")
                            ],
                            *[{"field": f"off_targets_mm{i}"} for i in range(4)],
                        ],
                        "defaultColDef": {"sortable": True, "filter": True, "resizable": True},
                        "rowData": rows,
                        ":getRowId": "p=>p.data.guide_id",
                        "readOnlyEdit": True,
                        "singleClickEdit": True,
                        "stopEditingWhenCellsLoseFocus": True,
                    },
                    modules="community",
                )
                .classes("w-full picker-grid")
                .style("height:350px")
            )
            self.grid.on(
                "cellEditRequest",
                lambda e: self.pick(context, e.args),
                js_handler="e=>{if(e.colId==='selected')"
                "emit({guide_id:e.data.guide_id,selected:e.newValue});}",
            )
            self.grid.on(
                "locateGuide", lambda e: self.locate(context, e.args["data"]["guide_id"]), ["data"]
            )
        self.sync_summary()
        self.message("Choose individual guides in the track or Selected column")

    def pick(self, context: dict[str, Any], data: dict[str, Any]) -> None:
        if self.working or not self.controller.owns_tab() or context != self.controller.context():
            return
        guide_id = data.get("guide_id")
        if not isinstance(guide_id, str):
            return
        try:
            selected = data.get("selected")
            if type(selected) is not bool:
                raise InputValidationError("individual selection state must be boolean")
            self.controller.set_selected(context, guide_id, selected)
            self.message("Selection updated")
        except CrisprDrawerError as error:
            self.message(str(error))
        self.update_pick_views(guide_id)

    def update_pick_views(self, guide_id: str) -> None:
        selection = self.controller.selection
        if selection is None or not self.controller.owns_tab():
            return
        if guide_id in self.rows and self.grid:
            row = self.rows[guide_id]
            row["selected"] = guide_id in selection.guide_ids
            self.grid.run_grid_method("applyTransaction", {"update": [row]})
        if self.chart:
            self.chart.run_chart_method(
                "setOption", selection_overlay(self.options, selection.guide_ids)
            )
        self.sync_summary()

    def locate(self, context: dict[str, Any], guide_id: str | None) -> None:
        if not self.controller.owns_tab() or context != self.controller.context() or not self.chart:
            return
        if guide_id is None:
            self.chart.run_chart_method(
                "dispatchAction", {"type": "dataZoom", "start": 0, "end": 100}
            )
        elif guide_id in self.rows:
            row = self.rows[guide_id]
            self.chart.run_chart_method(
                "dispatchAction",
                {
                    "type": "dataZoom",
                    "startValue": max(0, row["start"] - 20),
                    "endValue": row["end"] + 20,
                },
            )

    def render_tray(self) -> None:
        result, selection = self.controller.result, self.controller.selection
        if result is None or selection is None:
            return
        self.tray.clear()
        context = self.controller.context()
        with self.tray:
            if not selection.guide_ids:
                ui.label("No guides selected")
            for target in result.targets:
                ids = [g for g in selection.guide_ids if g.startswith(target.target_id + "/")]
                if not ids:
                    continue
                with ui.row().classes("items-center"):
                    ui.label(f"{target.target_id}: {len(ids)}/{selection.max_guides_per_target}")
                    ui.button(
                        "Remove target " + target.target_id,
                        on_click=lambda t=target.target_id: self.remove_target(context, t),
                    )
                for guide_id in ids:
                    with ui.row().classes("items-center"):
                        ui.label(guide_id)
                        ui.button(
                            "Locate " + guide_id,
                            on_click=lambda g=guide_id: self.perform(
                                "Locate guide", lambda: self.locate_tray(g)
                            ),
                        )
                        ui.button(
                            "Remove " + guide_id,
                            on_click=lambda g=guide_id: self.pick(
                                context, {"guide_id": g, "selected": False}
                            ),
                        )

    def remove_target(self, context: dict[str, Any], target_id: str) -> None:
        if self.working or not self.controller.owns_tab() or context != self.controller.context():
            return
        before = self.controller.selection
        self.controller.remove_target(target_id)
        if before:
            for guide_id in before.guide_ids:
                if guide_id.startswith(target_id + "/"):
                    self.update_pick_views(guide_id)

    async def locate_tray(self, guide_id: str) -> None:
        await self.open_target(guide_id.split("/")[0])
        self.locate(self.controller.context(), guide_id)

    def clean_record(self) -> tuple[str, str]:
        c = self.controller
        if c.selection is None or c.result is None or c.dirty or c.checksum is None:
            raise InputValidationError("Save changes to export")
        return c.selection.selection_id, c.checksum

    async def export_table(self) -> None:
        selection_id, checksum = self.clean_record()
        layout = self.layout.value
        workspace = await self.io(new_workspace, self.storage)
        archive = await self.io(
            table_download, self.controller.store, selection_id, checksum, layout, workspace
        )
        ui.download.file(archive, filename=f"selection-{layout}.zip")
        self.message("Table and provenance ZIP ready")

    async def upload_table(self, event: events.UploadEventArguments) -> None:
        async def upload() -> None:
            path = await self.read_upload(event, TABLE_BYTE_LIMIT)
            table = await self.io(import_selection_table, path)
            self.imported = table
            self.import_summary.set_text(
                f"{len(table.rows)} guides · "
                f"{table.max_guides_per_target} per target · "
                "Imported source claims are unverified"
            )
            self.import_preview.clear()
            with self.import_preview:
                for target_id, rows in groupby(table.rows, key=lambda row: row["target_id"]):
                    guides = list(rows)
                    ui.label(f"{target_id} · target {guides[0]['target_order']}").classes(
                        "font-bold import-target"
                    )
                    fields = ("guide_order", "guide_id", "spacer_sequence")
                    ui.table(
                        columns=[
                            {"name": field, "field": field, "label": label, "align": "left"}
                            for field, label in zip(
                                fields, ("Ordinal", "Canonical guide ID", "Spacer"), strict=True
                            )
                        ],
                        rows=[{field: row[field] for field in fields} for row in guides],
                        row_key="guide_id",
                    ).props("dense flat bordered hide-bottom wrap-cells").classes("w-full")
            self.message("Selection table ready; picker draft unchanged")

        await self.perform("Read selection table", upload)

    async def read_upload(self, event: events.UploadEventArguments, limit: int) -> Path:
        if not self.controller.owns_tab():
            raise StalePage
        if event.file.size() > limit:
            raise InputValidationError(f"upload exceeds {limit:,} bytes")
        content = await event.file.read()
        if not self.controller.owns_tab():
            raise StalePage
        return cast(Path, await self.io(snapshot_bytes, content, limit, self.storage))

    async def upload_scaffold(self, event: events.UploadEventArguments) -> None:
        async def upload() -> None:
            size = event.file.size()
            if len(self.scaffolds) >= SCAFFOLD_COUNT_LIMIT:
                raise InputValidationError("UI limit is 10 scaffolds")
            if sum(s for _, s in self.scaffolds) + size > 20_000_000:
                raise InputValidationError("combined scaffold limit is 20 MB")
            scaffold_id = self.scaffold_name.value
            path = await self.read_upload(event, SCAFFOLD_BYTE_LIMIT)
            scaffold = await self.io(read_scaffold, path, scaffold_id)
            if scaffold_id in {s.scaffold_id for s, _ in self.scaffolds}:
                raise InputValidationError("scaffold names must be unique")
            self.scaffolds.append((scaffold, size))
            self.scaffold_name.set_value(f"scaffold-{len(self.scaffolds) + 1}")
            self.render_scaffolds()
            self.message("Scaffold ready; picks unchanged")

        await self.perform("Read scaffold FASTA", upload)

    def render_scaffolds(self) -> None:
        if not self.controller.owns_tab():
            return
        self.scaffold_view.clear()
        self.scaffold_controls.clear()
        with self.scaffold_view:
            for index, (scaffold, _) in enumerate(self.scaffolds):
                with ui.row().classes("items-center"):
                    ui.label(
                        f"{scaffold.scaffold_id} · {len(scaffold.fragments)} fragments · "
                        f"{scaffold.slot_count} slots"
                    )
                    leading = ui.checkbox(
                        "Leading slot " + scaffold.scaffold_id,
                        value=scaffold.leading_slot,
                        on_change=lambda e, i=index: self.scaffold_slot(i, "leading_slot", e.value),
                    )
                    trailing = ui.checkbox(
                        "Trailing slot " + scaffold.scaffold_id,
                        value=scaffold.trailing_slot,
                        on_change=lambda e, i=index: self.scaffold_slot(
                            i, "trailing_slot", e.value
                        ),
                    )
                    remove = ui.button(
                        "Remove scaffold " + scaffold.scaffold_id,
                        on_click=lambda i=index: self.remove_scaffold(i),
                    )
                    self.scaffold_controls.extend((leading, trailing, remove))
        self.update_controls()

    def scaffold_slot(self, index: int, field: str, value: bool) -> None:
        if not self.controller.owns_tab():
            return
        if self.working:
            # Restore authoritative values even for events sent before controls were disabled.
            self.render_scaffolds()
            return
        scaffold, size = self.scaffolds[index]
        updated = (
            replace(scaffold, leading_slot=value)
            if field == "leading_slot"
            else replace(scaffold, trailing_slot=value)
        )
        self.scaffolds[index] = (updated, size)
        self.render_scaffolds()

    def remove_scaffold(self, index: int) -> None:
        if not self.working and self.controller.owns_tab():
            self.scaffolds.pop(index)
            self.render_scaffolds()

    async def assemble_saved(self) -> None:
        selection_id, checksum = self.clean_record()
        table = await self.io(saved_table, self.controller.store, selection_id, checksum)
        await self.assemble(table)

    async def assemble_imported(self) -> None:
        if self.imported is None:
            raise InputValidationError("upload a library-format long or wide table first")
        await self.assemble(self.imported)

    async def assemble(self, table: SelectionTable) -> None:
        scaffolds = tuple(s for s, _ in self.scaffolds)
        summary = assembly_summary(table, scaffolds)
        self.budget_label.set_text(
            f"{summary.total_bases:,} / {ASSEMBLED_BASE_LIMIT:,} assembled bases. "
            + "; ".join(summary.issues)
        )
        workspace = await self.io(new_workspace, self.storage)
        archive = await self.io(construct_download, table, scaffolds, workspace, self.storage)
        ui.download.file(archive, filename="constructs.zip")
        self.message(
            f"Construct CSV, multi-FASTA and provenance ready · {summary.total_bases:,} bases"
        )


def register_pages() -> None:
    app.storage.max_tab_storage_age = 24 * 60 * 60
    app.add_static_file(
        url_path="/picker_track.js", local_file=Path(__file__).with_name("picker_track.js")
    )

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @ui.page("/")
    async def index() -> None:
        ui.add_head_html('<script src="/picker_track.js"></script>')
        client = ui.context.client
        ui.label("Loading guide picker…")
        await client.connected()
        controller = PickerController(
            app.storage.tab, SelectionStore(StorageConfig.from_environment()), run.io_bound
        )
        page = PickerPage(controller)
        ui.context.client.content.clear()
        page.build()
        try:
            restored = await controller.restore()
            if controller.owns_tab():
                if restored:
                    await page.perform("Restore draft", page.render_current)
                await page.perform("Refresh results", page.refresh)
        except (CrisprDrawerError, OSError, ValueError) as error:
            await page.perform("Refresh results", page.refresh)
            page.message(f"Draft preserved; editing blocked: {error}. Reopen or discard it.")

    async def expire() -> None:
        try:
            await run.io_bound(expire_workspaces, StorageConfig.from_environment())
        except (OSError, ValueError, CrisprDrawerError):
            logging.exception("Could not expire owned picker transients")

    app.on_startup(expire)
    app.timer(3600, expire)


def main() -> int:
    parser = argparse.ArgumentParser(description="Pick guides from completed results")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8502, type=int)
    args = parser.parse_args()
    register_pages()
    ui.run(host=args.host, port=args.port, show=False, reload=False)
    return 0


if __name__ == "__main__":
    main()
