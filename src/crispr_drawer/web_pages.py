"""Thin NiceGUI forms and result views backed by the existing library workflows."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any
from urllib.parse import quote

from nicegui import app, events, run, ui

from crispr_drawer.errors import CrisprDrawerError, InputValidationError
from crispr_drawer.genomes import GenomeRegistry
from crispr_drawer.guide_exports import GuideWorkflow, PublishedGuideRun
from crispr_drawer.guides import PROFILES, GuideParameters
from crispr_drawer.homarm import HomarmWorkflow, PublishedHomarmRun
from crispr_drawer.picker_io import release_workspace
from crispr_drawer.ui import (
    apply_selected_profile_defaults,
    initialize_guide_form_state,
    read_tsv_rows,
    scan_result_metadata,
    sync_derived_output_name,
    validated_archive,
)
from crispr_drawer.web_io import (
    UploadRequest,
    accept_operation,
    execute_operation,
    leave_warning,
    live_operation,
    snapshot_file,
    upload_widget,
)
from crispr_drawer.web_shell import shell

RUN_GUIDANCE = (
    "Runs are synchronous. Work may finish after disconnect while the server lives, "
    "but never resumes after server restart. Check Completed Results before resubmitting. "
    "Submission consumes uploads; upload again for another run or after leaving/reloading."
)


class WorkflowPage:
    def __init__(self, namespace: str, registry: GenomeRegistry) -> None:
        self.registry = registry
        self.storage = registry.storage
        self.client = ui.context.client
        self.tab = app.storage.tab
        self.tab_id = str(self.client.tab_id)
        self.namespace = namespace
        self.token = uuid.uuid4().hex
        self.tab["web_owner"] = self.token
        self.state = dict(self.tab.get(namespace, {}))
        self.uploads: dict[str, Any] = {}
        self.upload_clearers: dict[str, Callable[[], None]] = {}
        self.pending_uploads: set[UploadRequest] = set()
        self.upload_resets: set[ui.upload] = set()
        self.controls: list[Any] = []
        self.active = True
        self.local_busy = False
        self.observed_operation: str | None = None
        self.warning_enabled: bool | None = None
        self.status = (
            ui.label("Ready").props("role=status aria-live=polite").mark("workflow-status")
        )
        self.output = ui.column().classes("w-full")
        self.client.on_disconnect(self.release)
        self.client.on_connect(self.reconnect)
        self.client.on_delete(self.release)
        self.timer = ui.timer(0.25, self.poll)
        self.poll()

    def owns(self) -> bool:
        return self.active and self.tab.get("web_owner") == self.token

    def persist(self, key: str, value: Any) -> None:
        if self.owns():
            self.state[key] = value
            self.tab[self.namespace] = dict(self.state)

    def input(self, label: str, key: str, default: str = "") -> ui.input:
        widget = (
            ui.input(
                label,
                value=self.state.get(key, default),
                on_change=lambda e: self.persist(key, e.value),
            )
            .props("filled")
            .classes("w-full")
        )
        self.controls.append(widget)
        return widget

    def select(self, label: str, key: str, options: Any, default: Any = None) -> ui.select:
        value = self.state.get(key, default)
        if value not in options:
            value = next(iter(options), None)
        widget = (
            ui.select(
                options, value=value, label=label, on_change=lambda e: self.persist(key, e.value)
            )
            .props("filled")
            .classes("w-full")
        )
        self.controls.append(widget)
        return widget

    def upload(
        self, label: str, key: str, limit: int, after: Callable[[str], None] | None = None
    ) -> None:
        info = ui.label("No file uploaded").classes("text-gray-600")
        generation = 0
        pending: dict[UploadRequest, int] = {}

        def clear() -> None:
            nonlocal generation
            generation += 1
            old = self.uploads.pop(key, None)
            if old:
                release_workspace(old.parent)
            info.set_text("No file uploaded; choose a new file")
            self.warn()

        def rejected() -> None:
            if self.owns():
                clear()
                self.status.set_text(f"{label}: upload rejected; limit {limit:,} bytes")

        def begin(request: UploadRequest) -> None:
            if not self.owns():
                return
            clear()  # Invalid replacement must not leave the previous file silently active.
            if self.busy():
                self.status.set_text("File not accepted while busy; upload it again when ready")
                return
            accepted_generation = generation
            pending[request] = accepted_generation
            self.pending_uploads.add(request)

            def finish() -> None:
                pending.pop(request, None)
                self.pending_uploads.discard(request)
                if self.owns():
                    if not request.delivered and accepted_generation == generation:
                        self.status.set_text(
                            f"{label}: transfer interrupted or rejected; upload again"
                        )
                    self.poll()

            request.cleanup = finish
            self.poll()

        async def receive(event: events.UploadEventArguments, request: UploadRequest) -> None:
            accepted_generation = pending.get(request)
            if not self.owns() or accepted_generation is None:
                return
            try:
                path = await snapshot_file(event, limit, self.storage)
                if not self.owns() or accepted_generation != generation:
                    release_workspace(path.parent)
                    return
                self.uploads[key] = path
                info.set_text(f"{event.file.name} · {event.file.size():,} bytes")
                if after:
                    after(event.file.name)
            except (CrisprDrawerError, OSError, ValueError) as error:
                if self.owns():
                    self.status.set_text(str(error))
            finally:
                request.finish()

        widget = upload_widget(
            f"{label} ({limit:,} bytes maximum)", limit, receive, rejected, begin=begin
        )
        widget.on("removed", clear)

        def reset() -> None:
            clear()
            self.upload_resets.add(widget)  # Quasar refuses reset while its disable prop is true.

        self.upload_clearers[key] = reset
        self.controls.append(widget)

    def busy(self) -> bool:
        return (
            self.local_busy
            or bool(self.pending_uploads)
            or live_operation(self.tab, self.tab_id) is not None
        )

    def warn(self) -> None:
        if self.owns():
            enabled = bool(self.uploads) or self.busy()
            if enabled != self.warning_enabled:
                self.warning_enabled = enabled
                leave_warning(enabled, self.client)

    def poll(self) -> None:
        if not self.owns():
            return
        operation = live_operation(self.tab, self.tab_id)
        locally_busy = self.local_busy or bool(self.pending_uploads)
        for control in self.controls:
            control.set_enabled(not locally_busy and operation is None)
        if not locally_busy and operation is None:
            for widget in self.upload_resets:
                widget.reset()
            self.upload_resets.clear()
        if operation:
            self.observed_operation = operation.operation_id
            self.status.set_text(operation.progress + " · Work is active in this tab")
        elif self.observed_operation is not None:
            self.observed_operation = None
            self.status.set_text(
                "Operation finished; check inventory or Completed Results before another submission"
            )
        self.warn()

    def reconnect(self) -> None:
        if not self.active:
            # Recreate released page-local inputs and restore the live operation; never resubmit.
            self.client.run_javascript("location.reload()")

    def release(self) -> None:
        if not self.active:
            return
        self.active = False
        self.timer.deactivate()
        for request in tuple(self.pending_uploads):
            request.finish()
        for path in self.uploads.values():
            release_workspace(path.parent)
        self.uploads.clear()
        # Operation-owned snapshots have already been removed from this page's references.

    def button(self, label: str, callback: Callable[..., Any], primary: bool = False) -> ui.button:
        widget = ui.button(label, on_click=callback)
        if not primary:
            widget.props("outline color=dark")
        self.controls.append(widget)
        return widget

    async def perform(
        self, callback: Callable[[Any, dict[str, Any]], Any], success: Callable[[Any], Any]
    ) -> None:
        if not self.owns() or self.busy():
            return
        self.local_busy = True
        self.output.clear()
        paths = dict(self.uploads)
        operation = accept_operation(self.tab, self.tab_id, tuple(paths.values()))
        self.uploads.clear()  # Transfer before the first await; disconnect cannot release inputs.
        for key in paths:
            self.upload_clearers[key]()
        self.poll()
        try:
            result = await execute_operation(operation, lambda: callback(operation, paths))
            if self.owns():
                self.observed_operation = None
                self.status.set_text("Completed and published")
                self.output.clear()
                with self.output:
                    await success(result)
        except (CrisprDrawerError, OSError, ValueError, RuntimeError) as error:
            if self.owns():
                self.observed_operation = None
                self.status.set_text(str(error))
        finally:
            self.local_busy = False
            if self.owns():
                if not operation.live and self.tab.get("web_operation") == operation.operation_id:
                    self.tab.pop("web_operation", None)
                self.poll()

    async def genomes(self, capability: str | None = None) -> dict[str, str]:
        scanned = await run.io_bound(self.registry.scan_ready)
        if scanned is None:
            raise InputValidationError("Genome discovery interrupted")
        manifests, issues = scanned
        for issue in issues:
            ui.label(f"Genome {issue.entry_name}: {issue.message}").classes("text-red-900")
        return {
            m.genome_id: f"{m.genome_id} · {m.display_name}"
            for m in manifests
            if capability is None or getattr(m, capability)
        }


def data_table(rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    ui.table(
        columns=[{"name": key, "field": key, "label": key, "align": "left"} for key in rows[0]],
        rows=rows,
        pagination=20,
    ).classes("w-full").props("wrap-cells")


def archive_action(storage: Any, result_id: str) -> None:
    status = ui.label("Full ZIP validation runs only when requested and may take time.")

    async def download() -> None:
        button.disable()
        status.set_text("Validating selected result and ZIP…")
        try:
            archive = await run.io_bound(validated_archive, storage.results, result_id)
            if archive is None:
                raise ValueError("Validation interrupted; try again")
            ui.download.file(archive)
            status.set_text("Validated ZIP ready")
        except (CrisprDrawerError, OSError, ValueError) as error:
            status.set_text(str(error))
        finally:
            button.enable()

    button = ui.button("Validate and download ZIP", on_click=download).props("outline color=dark")


async def render_genomes(registry: GenomeRegistry | None = None) -> WorkflowPage:
    registry = registry or GenomeRegistry.from_environment()
    shell(
        "/genomes",
        "Genome onboarding and inspection",
        "Only verified, immutable ready genomes are selectable by guide design and Homarm.",
    )
    page = WorkflowPage("genome_form", registry)
    inventory = ui.column().classes("w-full")
    inspect_choice: ui.select

    async def refresh() -> None:
        scanned = await run.io_bound(registry.scan_ready)
        if scanned is None:
            raise InputValidationError("Genome discovery interrupted")
        manifests, issues = scanned
        if not page.owns():
            return
        inventory.clear()
        with inventory:
            data_table(
                [
                    {
                        "Genome ID": m.genome_id,
                        "Display name": m.display_name,
                        "Sequences": len(m.sequences),
                        "Total bases": sum(s.length for s in m.sequences),
                        "Guide design": m.guide_design_available,
                        "Homarm": m.homarm_available,
                    }
                    for m in manifests
                ]
            )
            if not manifests:
                ui.label("No ready genomes are registered yet.")
            for issue in issues:
                ui.label(f"{issue.entry_name}: {issue.message}").classes("text-red-900")
        inspect_choice.set_options(
            {m.genome_id: f"{m.genome_id} · {m.display_name}" for m in manifests}
        )

    async def published(path: Any) -> None:
        ui.label(f"Published ready genome {path.name}")
        await refresh()

    with ui.tabs().classes("w-full") as tabs:
        upload = ui.tab("Upload genome")
        accession = ui.tab("Fetch accession")
        inspect_tab = ui.tab("Inspect ready genome")
    with ui.tab_panels(tabs, value=upload).props("keep-alive").classes("w-full"):
        with ui.tab_panel(upload):
            ui.label("Upload FASTA and optional plain GFF3. GenBank is not supported.")
            page.upload("Genome FASTA", "fasta", registry.limits.max_input_bytes)
            page.upload("Optional genome GFF3", "annotation", registry.limits.max_input_bytes)
            genome_id = page.input("Genome ID", "id")
            name = page.input("Display name", "name")

            async def submit() -> None:
                identity, display = genome_id.value, name.value

                def work(op: Any, paths: dict[str, Any]) -> Any:
                    if "fasta" not in paths:
                        raise InputValidationError("Choose a genome FASTA first")
                    op.report("Preparing indexes and publishing immutable genome…")
                    return registry.add_upload(
                        identity, display, paths["fasta"], paths.get("annotation")
                    )

                await page.perform(work, published)

            page.button("Prepare and publish uploaded genome", submit, True)
        with ui.tab_panel(accession):
            ui.label("Fetch one exact versioned NCBI GCF_ or GCA_ assembly accession.")
            acc = page.input("Versioned assembly accession", "accession")
            fetched_id = page.input("Genome ID override (optional)", "fetch_id")
            fetched_name = page.input("Display name override (optional)", "fetch_name")

            async def fetch() -> None:
                value, identity, display = acc.value, fetched_id.value, fetched_name.value
                await page.perform(
                    lambda op, paths: registry.add_accession(
                        value, genome_id=identity or None, display_name=display or None
                    ),
                    published,
                )

            page.button("Fetch, prepare, and publish accession", fetch, True)
        with ui.tab_panel(inspect_tab):
            inspect_choice = page.select("Ready genome", "inspect", {})
            detail = ui.column().classes("w-full")

            async def inspect() -> None:
                if page.busy():
                    return
                try:
                    if not inspect_choice.value:
                        raise InputValidationError("Choose a ready genome first")
                    manifest = await run.io_bound(registry.inspect, inspect_choice.value)
                    if manifest is None:
                        raise InputValidationError("Inspection interrupted")
                    if page.owns():
                        detail.clear()
                        with detail:
                            ui.json_editor(
                                {"content": {"json": manifest.to_json()}, "readOnly": True}
                            )
                except (CrisprDrawerError, OSError, ValueError) as error:
                    page.status.set_text(str(error))

            page.button("Inspect genome", inspect)
    page.button("Refresh inventory", refresh)
    ui.label(RUN_GUIDANCE).classes("text-gray-600")
    await refresh()
    page.poll()
    return page


async def render_guides(
    registry: GenomeRegistry | None = None, workflow: GuideWorkflow | None = None
) -> WorkflowPage:
    registry = registry or GenomeRegistry.from_environment()
    workflow = workflow or GuideWorkflow.from_environment()
    shell(
        "/guides",
        "Guide design",
        "Each FASTA record runs sequentially; successful siblings survive target failures.",
    )
    page = WorkflowPage("guide_form", registry)
    initialize_guide_form_state(page.state)
    genome = page.select(
        "Ready guide-design genome", "genome", await page.genomes("guide_design_available")
    )
    name: ui.input

    def derived(filename: str) -> None:
        sync_derived_output_name(
            page.state,
            filename,
            workflow="guides",
            value_key="guide_output_name",
            source_key="guide_output_source",
        )
        name.set_value(page.state["guide_output_name"])

    page.upload("Target FASTA", "targets", workflow.designer.limits.max_input_bytes, derived)
    page.upload("Optional target GFF3", "annotation", workflow.designer.limits.max_input_bytes)
    enzyme = page.select("Enzyme", "guide_profile", {key: p.label for key, p in PROFILES.items()})
    with ui.row().classes("form-row"):
        pam = page.input("PAM", "guide_pam")
        length = ui.number(
            "Guide length",
            value=page.state["guide_length"],
            min=1,
            step=1,
            precision=0,
            on_change=lambda e: page.persist("guide_length", e.value),
        ).props("filled")
        mismatches = ui.number(
            "Maximum mismatches",
            value=page.state["guide_max_mismatches"],
            min=0,
            max=3,
            step=1,
            precision=0,
            on_change=lambda e: page.persist("guide_max_mismatches", e.value),
        ).props("filled")
        page.controls.extend([length, mismatches])
    with ui.expansion("Advanced scoring").classes("w-full"):
        scorer = page.select("Scoring method", "guide_scoring_method", ["KIM_2018", "DOENCH_2016"])
        ui.label("Scores are CHOPCHOP model scores, not species-calibrated editing probabilities.")

    def reset() -> None:
        if not page.owns():
            return
        page.persist("guide_profile", enzyme.value)
        apply_selected_profile_defaults(page.state)
        for control, key in (
            (pam, "guide_pam"),
            (length, "guide_length"),
            (mismatches, "guide_max_mismatches"),
            (scorer, "guide_scoring_method"),
        ):
            control.set_value(page.state[key])
            page.persist(key, page.state[key])

    enzyme.on_value_change(reset)
    page.button("Reset selected enzyme defaults", reset)
    name = page.input("Output name", "guide_output_name")
    ui.label(RUN_GUIDANCE).classes("text-gray-600")

    async def submit() -> None:
        selected, output_name = genome.value, name.value
        try:
            guide_length = int(length.value)
            max_mismatches = int(mismatches.value)
            if guide_length != length.value or max_mismatches != mismatches.value:
                raise ValueError
        except (TypeError, ValueError, OverflowError):
            page.status.set_text("Guide length and maximum mismatches must be integers")
            return
        parameters = GuideParameters(
            PROFILES[enzyme.value],
            pam.value,
            guide_length,
            max_mismatches,
            scorer.value,
        )

        def work(op: Any, paths: dict[str, Any]) -> Any:
            if not selected or "targets" not in paths:
                raise InputValidationError("Choose a ready genome and target FASTA first")
            parameters.validate()
            verified = registry.resolve_for_guide_design(selected)
            return workflow.run(
                paths["targets"],
                verified,
                parameters,
                annotation_path=paths.get("annotation"),
                result_id=output_name or None,
                progress=lambda done, total, target, status: op.report(
                    f"Target {target}: {status} ({done}/{total})"
                ),
            )

        async def published(result: PublishedGuideRun) -> None:
            ui.label(f"Completed {result.result_id}").classes("text-xl")
            data_table(
                [
                    {"Target": t.target_id, "Status": t.status, "Failure": t.error or ""}
                    for t in result.targets
                ]
            )
            warnings = await run.io_bound(read_tsv_rows, result.directory / "warnings.tsv")
            if not page.owns():
                return
            guides = await run.io_bound(read_tsv_rows, result.combined_table)
            if not page.owns():
                return
            if warnings is None or guides is None:
                raise InputValidationError("Result summary interrupted; see Completed Results")
            for warning in warnings:
                ui.label(
                    f"{warning['target_id']}: {warning['category']} — {warning['message']}"
                ).classes("text-amber-900")
            data_table(list(guides))
            ui.link("Open in Guide Picker", f"/picker?result={quote(result.result_id)}").classes(
                "text-lg"
            )
            archive_action(page.storage, result.result_id)

        await page.perform(work, published)

    page.button("Design guides", submit, True)
    page.poll()
    return page


async def render_homarm(
    registry: GenomeRegistry | None = None, workflow: HomarmWorkflow | None = None
) -> WorkflowPage:
    registry = registry or GenomeRegistry.from_environment()
    workflow = workflow or HomarmWorkflow.from_environment()
    shell(
        "/homarm",
        "Homarm complete-donor placement",
        "Submit one complete donor design per unique multi-FASTA record.",
    )
    page = WorkflowPage("homarm_form", registry)
    genome = page.select("Ready Homarm genome", "genome", await page.genomes("homarm_available"))
    name: ui.input

    def derived(filename: str) -> None:
        sync_derived_output_name(
            page.state,
            filename,
            workflow="homarm",
            value_key="homarm_output_name",
            source_key="homarm_output_source",
        )
        name.set_value(page.state["homarm_output_name"])

    page.upload("Complete-donor FASTA", "donors", workflow.limits.max_input_bytes, derived)
    name = page.input("Output name", "homarm_output_name")
    ui.label(RUN_GUIDANCE).classes("text-gray-600")

    async def submit() -> None:
        selected, output_name = genome.value, name.value

        def work(op: Any, paths: dict[str, Any]) -> Any:
            if not selected or "donors" not in paths:
                raise InputValidationError("Choose a ready genome and complete-donor FASTA first")
            return workflow.run(
                paths["donors"],
                registry.resolve_for_homarm(selected),
                result_id=output_name or None,
                progress=op.report,
            )

        async def published(result: PublishedHomarmRun) -> None:
            ui.label(f"Completed {result.result_id}").classes("text-xl")
            data_table([dict(status.to_tsv()) for status in result.evidence.statuses])
            for status in result.evidence.statuses:
                if status.compatible_count > 1 or status.repetitive or status.compatible_count == 0:
                    label = (
                        "Ambiguous placement for"
                        if status.compatible_count > 1 or status.repetitive
                        else "No compatible pair for"
                    )
                    ui.label(
                        f"{label} {status.donor_id}: "
                        f"{status.compatible_count} compatible alternatives; "
                        f"{status.diagnostic}"
                    ).classes("text-amber-900")
            ui.label(
                "descriptive_query_union_fraction is descriptive alignment evidence only. "
                "It is not confidence and never determines compatibility, status, "
                "selection, or ranking."
            )
            data_table([dict(pair.to_tsv()) for pair in result.evidence.pairs])
            archive_action(page.storage, result.result_id)

        await page.perform(work, published)

    page.button("Run Homarm", submit, True)
    page.poll()
    return page


async def render_results() -> None:
    from crispr_drawer.config import StorageConfig

    storage = StorageConfig.from_environment()
    shell(
        "/results",
        "Completed results",
        "Recognizable guide-design and Homarm metadata. Listing does not audit payloads or ZIPs.",
    )
    status = ui.label("").props("role=status")
    warnings = ui.column().classes("w-full")
    detail = ui.column().classes("w-full")
    results: dict[str, Any] = {}

    def selected() -> None:
        detail.clear()
        result = results.get(choice.value)
        if result:
            with detail:
                ui.json_editor({"content": {"json": dict(result.metadata)}, "readOnly": True})
                if result.workflow == "Guide design":
                    ui.link("Open in Guide Picker", f"/picker?result={quote(result.result_id)}")
                archive_action(storage, result.result_id)

    choice = ui.select({}, label="Completed result", on_change=selected).classes("w-full")

    async def refresh() -> None:
        try:
            scanned = await run.io_bound(scan_result_metadata, storage.results)
            if scanned is None:
                raise InputValidationError("Result discovery interrupted")
            completed, issues = scanned
            results.clear()
            results.update({r.result_id: r for r in completed})
            choice.set_options(
                {r.result_id: f"{r.result_id} · {r.workflow} · {r.created_at}" for r in completed}
            )
            status.set_text(
                f"{len(completed)} completed results"
                if completed
                else "No completed results available"
            )
            warnings.clear()
            with warnings:
                for issue in issues:
                    ui.label(f"Result {issue.entry_name}: {issue.message}").classes(
                        "text-amber-900"
                    )
            selected()
        except (CrisprDrawerError, OSError, ValueError) as error:
            status.set_text(str(error))

    ui.button("Refresh results", on_click=refresh).props("outline color=dark")
    await refresh()
