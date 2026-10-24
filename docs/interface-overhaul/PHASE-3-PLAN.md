# Phase 3: a unified NiceGUI interface

Date: 2026-10-23

Author model: gpt-6-astra. Design advisor: claude-opus-5-5, high.

Base examined: `3aba4603020953aed1dab8d59c18be4bb471bbd7`, branch `interface-overhaul`.

Status: **Phase 3 complete; both independent code reviews cleared and coordinator intent check passed**
(2026-10-23). Implementation by gpt-6.1-sol; closure documentation by gpt-6-astra.
The accepted plan's SHA-256 was `2fc1c12ae275b9b965a77729a1f0ae353854fd6ae8c4b434f0cb541090eababd`.
The shared shell, all workflow pages, picker regrouping, upload/operation boundaries and full-site
deployment are implemented. Fresh verification records commands, images, source hashes, outcomes
and limitations in `/home/qbk/qbk-code/tmp/p3-impl-20261023/implementation/HANDOFF.md`.
Both original reviewers cleared the corrected code and final layout; the coordinator's fresh
browser and deployment check also passed. Streamlit retirement remains Phase 4.
Both original reviewers examined implementation `0a2ff77c0c9eb19b390a1ed9311f57b3448ac394`.
Sol required transport-start replacement exclusion and exclusion through asynchronous result
rendering. Opus recommended consumed-uploader clearing, picker-only link path preservation and
accurate spool-lock errors. These corrections and the small stale-reset/results-warning fixes
are implemented; fresh correction evidence and exact limits are recorded separately in
`/home/qbk/qbk-code/tmp/p3-impl-20261023/review-fixes/HANDOFF.md`.
Both reviewers cleared corrections at `90fe37889ebbcfd516780de45bf4ae0e1b2b9cfd`.
The coordinator then requested a narrower toolbar/spacing correction to fulfill the compact-picker
intent. Both reviewers cleared that delta at `96f641e891f62dceee51b7e3ffaf0892af8ac239`,
and the coordinator repeated the final visual and functional check on that exact packaged image.
The [brief](BRIEF.md) governs, supplemented by the
[Phase 3 handoff](HANDOFF-2026-10-23-phase3.md). Phase 3 ports the remaining workflows;
Phase 4 retires Streamlit. The user's additional question is whether the picker can be
redesigned during this work to make the whole site resemble the existing Streamlit interface.
**Recommendation: yes. Include the picker's presentation and navigation in Phase 3, while
preserving its library contracts and interaction semantics.** The user accepted this scope.

## Implementation closure and verification scope

Opus 5.5 high (`7ff71230-90fe-4a67-942c-d39724a0ba4f`) and Sol 6.1 xhigh fast
(`11a29fc5-15fa-4683-8fe8-7d5701032e14`) independently reviewed code and evidence, made
no edits, and returned **cleared**. No provider restriction occurred. Initial findings covered
replacement uploads before multipart completion, asynchronous summary exclusion, consumed-upload
display, picker-only query paths and spool-lock diagnostics; all were corrected with regressions.
The final layout moves the desktop track from Y≈788 to Y≈498, with the full initial 330 px track
visible at 1440/1024/768 widths. Accessible status/cap/actions and chart/selection state remain.

Verification is deliberately scoped to each tested snapshot; these overlapping counts are not added:

| Snapshot | Recorded checks |
|---|---|
| `0a2ff77` initial implementation | 249 passed, one opt-in live NCBI skip; real engines, all new workflows, original picker regressions, restart and deployment checks |
| `90fe378` review corrections | 240 passed; nine affected browser recipes, including paused raw-HTTP replacement, delayed summaries, actual uploader clearing and picker-only reload; static/source/pin checks |
| `96f641e` final layout | 48 focused tests; five picker/accessibility/zoom/selection browser suites; static/source/pin checks; both reviewers cleared the four-file delta |
| `96f641e` coordinator check | Fresh packaged full-site browser and one-service Compose check; all 454 recorded source hashes matched; visual inspection at desktop/narrow widths |

The coordinator checked all six routes, unsaved draft retention through Picker → Genomes → Picker,
workflow scalar restoration, one scaffold editor and retained local state, unchanged chart
instance/viewport, Locate without changing picks, mixed results/actions and no page overflow at
1440/1024/768/720 CSS pixels. The final browser console was empty. One healthy service provides
search and picking with four writable roots and the existing nonroot/read-only-root/cap-drop/
loopback deployment controls. Scientific engines, library result/selection/export contracts and
the chart renderer remain unchanged from the Phase 3 base. Only isolated copied test data was used;
previews were stopped and retained. No deployment or merge is implied by this closure.

Exact evidence and reproduction paths:

- Initial implementation: `/home/qbk/qbk-code/tmp/p3-impl-20261023/implementation/handoff-final/HANDOFF.md`.
- Corrections and old-fail/new-pass mapping: `/home/qbk/qbk-code/tmp/p3-impl-20261023/review-fixes/final/HANDOFF.md`.
- Compact layout: `/home/qbk/qbk-code/tmp/p3-impl-20261023/compact-picker/final/HANDOFF.md`.
- Code closure reviews: `/home/qbk/qbk-code/tmp/p3-impl-20261023/reviews/closure/OPUS-CLOSURE.json`
  and `/home/qbk/qbk-code/tmp/p3-impl-20261023/reviews/closure/SOL-CLOSURE.json`.
- Final delta reviews: `/home/qbk/qbk-code/tmp/p3-impl-20261023/reviews/layout/OPUS-FINAL.json`
  and `/home/qbk/qbk-code/tmp/p3-impl-20261023/reviews/layout/SOL-FINAL.json`.
- Coordinator: `/home/qbk/qbk-code/tmp/p3-impl-20261023/coordinator-final/VERIFICATION.md`,
  with `RUN.txt`, `intent.mjs`, `intent.json`, `deployment-check.json`, `source-parity.json`,
  `picker-1440.png` and `picker-768-responsive.png` in that same directory.

Final tested runtime: `sha256:cc62c151cd87dbae6ea57c089f49926978dd52f3daff44f9cf96f989f4946c32`.
Documentation-only closure commits after `96f641e` do not change the tested application.
Live NCBI fetching, deployment/network-share timing and legacy KIM precision reruns were not
performed. The deferred intermittent checkbox report is not claimed fixed. Optional disconnect
upload retention, explicit-audit metadata-scan optimization and neutral target-button coloring
remain nonblocking refinements; current behavior is documented and state is explicit in text.

## Observed starting point

Inspected the actual Streamlit Home, Genomes (all three tabs), Guide Design (including
Advanced scoring), Homarm and Completed Results pages in a browser. Also inspected the
current NiceGUI picker before and after opening a multi-target result, and its table-import
view. These were isolated containers using the retained fast-open v3 runtime and current
checkout mounted read-only; no user deployment or data volume was modified.

Streamlit uses a pale left navigation rail, white wide content, large dark headings, muted
captions, light filled form fields, red primary buttons, understated secondary buttons,
horizontal tabs and expandable advanced settings. Guide Design groups three short parameter
fields on one row. Homarm has a deliberately short form. Genome onboarding uses three local
tabs. Carry these recognizable features forward, with accessible contrast and focus states;
do not reproduce Streamlit's Deploy menu or framework decoration.

The picker currently has no application sidebar. Several equally prominent blue button rows
precede the target view; saved-record controls, table export and scaffold assembly compete
with picking. Its target navigation is verbose, grid headings are compressed, and scaffold
controls remain visible even when unrelated to the immediate task. Improve these presentation
issues without replacing ECharts, AG Grid or the existing controller.

This was a design inventory, not acceptance testing: no search, Homarm run, genome upload or
accession fetch was submitted. Streamlit storage had no ready genomes; its results page was
also observed with a deliberately incomplete picker-only input fixture, which it rejected.
The picker fixture contains consumed files copied from preserved data, freshly hashed here;
it is not evidence of archive health. No historical screenshot is cited as current proof.

## Proposed navigation and visual structure

Use one small shared shell: application name, collapsible left sidebar, active-page indication,
consistent heading/caption spacing and a wide main area. Keep the original page names/order,
inserting **Guide Picker** directly after **Guide Design**. This makes the new capability
discoverable without requiring a search first. Proposed routes:

| Page | Route | Main content |
|---|---|---|
| Home | `/` | Brief introduction and links to workflows; synchronous-run and durability guidance |
| Genomes | `/genomes` | Ready inventory; Upload genome / Fetch accession / Inspect ready genome tabs |
| Guide Design | `/guides` | Existing form groups, run status, result summary, Open in picker |
| Guide Picker | `/picker` | Existing completed-result picker, reorganized as below |
| Homarm | `/homarm` | Existing complete-donor form, run status and evidence |
| Completed Results | `/results` | Guide and Homarm metadata, selected result actions and ZIP download |

Keep ordinary forms comfortably wide and let the picker use all remaining width. Prefer a
single modest stylesheet and existing NiceGUI controls to a new component library or design
system. Use sentence-case buttons. Give only the main action in the current section filled
primary styling; use neutral outlined/text buttons for secondary actions and explicit wording
for discard. Retain separate, legible scientific chart colors and selected outlines.
Use a darker Streamlit-like red (proposed `#C7362F`) and measure text contrast, rather than
copying the lighter red exactly. Keep system fonts and existing accessible element markers.
Use separate NiceGUI pages for the main routes, reusing the existing reload/restore boundary.

On narrow windows, collapse the application sidebar and let the same target rail wrap above
the viewer; do not add a second navigator to synchronize. Keep grid horizontal scrolling inside
the grid. At desktop widths the target rail, viewer and important columns must remain usable together. Test at
1440 and 1024 CSS pixels for full use; at 768 require reachable controls and no page-level
horizontal overflow rather than promising a phone-optimized chart.

### Picker layout

1. **Header/context.** Title, active result ID, compact source summary, and an expandable
   Open result / Reopen saved selection area. With no result open, this area is expanded and
   explains how to start. Preserve refresh, duplicate-name disambiguation and discard guards.
2. **Selection toolbar.** A compact sticky summary shows name, selected count, common
   guides-per-target count, saved/unsaved/conflict state, Save and Save as new. Move name/count
   editing into an expansion/dialog with the existing explicit Apply action. Keep the count visible.
   Keep Discard separate from Save. Use the existing validations; do not silently apply a
   cap reduction, autosave, or overwrite a shared record.
3. **Pick guides view.** Compact target rail (ID, status, total guides, selected/count), with
   selected target details, diagnostics, track and linked table on the right. Keep failed and
   zero-guide targets visible. Put long diagnostics in an expansion with a visible warning
   count; failures must still be obvious. Keep Selected, source rank, position/strand and
   Locate readable; give sequence/score columns reasonable widths and horizontal scrolling.
   Pin Selected and Locate; use readable minimum widths/tooltips for headers and a taller grid.
   Mark the active target visually and programmatically. Prefer two-line target entries (ID/status,
   then selected/count and guide total); very long IDs retain their full accessible text/tooltip.
   Table sorting/filtering never changes export order. Preserve all columns and score meaning.
4. **Review & export tab.** Show the existing cross-target tray, removals/Locate and
   original/long/wide table export. A visible selection summary stays on the picking tab with
   a link to review. Locate switches to Pick guides, opens the target, waits for layout/resize
   and locates the guide without changing selection. Dirty-state guidance explains why export
   requires Save. Incomplete targets still permit table export.
5. **Build constructs tab.** Choose explicitly between Current saved selection and Imported
   table, then show the relevant source summary or source-free long/wide upload/ordering preview.
   Retain unverified-source wording for imports; this mode works without a results root or active
   selection. Changing source never overwrites picks or silently falls back to the other source.
6. **Scaffolds and build.** One scaffold editor lives in Build constructs, below source choice,
   followed by one Build constructs ZIP action using the chosen source. Switching local tabs or
   source keeps the scaffold state. Retain independent end-slot choices, all upload/count/expansion
   bounds and the re-upload-after-reload explanation. Incomplete targets block constructs until
   completed or explicitly removed; show the reason beside Build. Output remains CSV plus
   multi-FASTA plus provenance in a ZIP.

Local tabs/expansions organize existing operations; they must not destroy controller state.
Keep tab panels alive when hidden, and create the chart/grid once per loaded target rather
than per tab switch. Leaving the picker page or reloading clears page-local scaffolds and
imported tables; explain this and enable the leave warning while those inputs are loaded.
Saved/unsaved picker selections retain their existing restore behavior.
When the track becomes visible again or the sidebar changes width, resize the existing chart
and grid after layout. Preserve viewport and selections rather than recreating the chart.
Initial saved highlights, partial pick updates, source-rank labels and base-letter behavior
are explicit regression requirements. The deferred intermittent visible-guide checkbox issue
remains unresolved; do not label this redesign as its fix.

## Workflow parity and library boundaries

| Surface | Required behavior | Existing authority |
|---|---|---|
| Genome inventory | List ready IDs, display names, sequence/base counts and workflow capabilities; isolate invalid-entry warnings | `GenomeRegistry.scan_ready` |
| Upload genome | FASTA plus optional plain GFF3, ID and display name; prepare then atomically publish; actionable invalid/duplicate errors; refresh inventory after success | `GenomeRegistry.add_upload` |
| Fetch accession | Exact versioned accession, optional ID/name overrides; visible running/success/failure state; no editable download URL | `GenomeRegistry.add_accession` |
| Inspect genome | Choose a ready entry and inspect its verified manifest | `GenomeRegistry.inspect` |
| Guide form | Capability-filtered genome, target FASTA, optional target GFF3, profile/reset, existing parameter row, advanced scoring, editable derived output name | `ui.py` form helpers, `GuideParameters`, `PROFILES` |
| Guide execution | Resolve genome at use; sequential target progress; retain successful siblings, failed/zero-guide states and warnings; show rows and archive action after publication | `resolve_for_guide_design`, `GuideWorkflow.run` |
| Homarm | Capability-filtered genome, complete-donor FASTA, editable derived name; stage progress, statuses, alternatives, ambiguity/no-pair warnings and archive | `resolve_for_homarm`, `HomarmWorkflow.run` |
| Results | Both workflow types, newest first, metadata and per-entry issues; open guide results in picker; explicit ZIP action | Existing metadata schemas and validators; new lightweight mixed discovery adapter |

Preserve all existing profile defaults and reset behavior, user-edited output names when uploads
change, bounds, point-of-use genome verification, publication rules and scientific interpretation.
Homarm's descriptive aligned fraction remains descriptive evidence, never confidence or ranking.
Genome management does not acquire deletion/overwrite controls. Invalid uploads must not leave
an older upload silently active under a newly displayed filename.

After guide publication, stay on a success summary with warnings and **Open in Guide Picker**. Use
that label consistently on both entry pages. Pass only the published result ID as a one-shot
query parameter. Restore the draft and complete guide discovery first; accept only an ID in
the picker's own `scan_completed_guide_results` set, then use its existing open path and loader.
If the restored draft already belongs to that result, retain it, including its saved revision.
If replacing another dirty draft, Keep draft leaves it intact and Discard is explicit. Once
handled, replace the URL with `/picker` (also after Keep draft, an invalid ID or a failed open),
so reload/Back does not replay the request. Do not rerun, republish, add a second resolver, or
accept a browser-provided filesystem path. Completed Results uses the same entry path.

After Homarm publication, show the current status/pair tables and ZIP action. Reopening an old
Homarm result needs metadata and download parity with Streamlit, not a new interactive evidence
viewer. Direct selected-guide input to Homarm or another tool remains outside this plan.

### Discovery and download policy

Do not call Streamlit's `scan_completed_results` from the NiceGUI shell or page navigation.
It audits every payload/archive. Keep the existing picker guide-only scanner contract/tests.
Add a small mixed-result metadata scanner alongside it, reusing guide metadata identity checks
and adding explicit Homarm schema/ID/directory/timestamp/archive-name checks. It reads only
each visible directory's regular `run_metadata.json`, skips hidden staging entries, rejects
symlinks/unsafe identity, reports bad entries separately and performs no recursive payload walk.
Listing means metadata is recognizable, not that an entire bundle has just been revalidated;
change the Streamlit caption accordingly on the NiceGUI page.

Guide open/restore/save/reopen/selected export continue using D16's consumed-file loader unchanged.
Homarm metadata display consumes metadata only. Avoid introducing a general cache or new result
format. Publication validators remain full audits.

For full-result archives, propose **Validate and download ZIP** as an explicit operation on
the selected result only. Run the existing workflow-specific full validator off the event loop,
then pass that result's fixed validated archive to NiceGUI's built-in file download, as picker
exports already do; add no bespoke download route. Show
that this requested audit may take time; never trigger it on listing, page load, target change,
ordinary picker save or selected-table export. This preserves validated-archive behavior without
the old discovery penalty. A missing/corrupt archive prevents that download but does not prevent
opening otherwise intact consumed guide files. Do not preload every archive into memory or
expose a general results-directory static mount. This archive policy is a review item, not a
new benchmark claim.

## Session state, uploads and long operations

Keep synchronous library calls, awaited via `run.io_bound`; the event loop must remain responsive
for another browser. No queue, worker service, scheduler, database or resumable job system.
Keep library logic out of page renderers. Share only the small shell, upload/operation handling
and status widgets actually needed across these pages.

- Access `app.storage.tab` after connection. Namespace workflow form state separately from the
  existing picker draft. Page changes/back/reload preserve picker picks and scalar form values;
  uploaded bytes are scratch data, never serialized into browser/tab storage. Server restart
  may lose drafts/uploads; saved selections and published bundles remain durable.
- Capture immutable form values and upload references before entering a worker. Disable the
  submitting form and duplicate submit while active. Use one best-effort `beforeunload` warning
  while an operation is active or page-local uploads/imports/scaffolds would be lost; separate
  page links already trigger it, so do not add a second sidebar confirmation. Detach it when
  no such state remains. Put the synchronous-run explanation by Submit. Another tab remains
  independent; no process-global selected genome/form. Warnings are not a cleanup guarantee.
- Progress callbacks must not mutate NiceGUI widgets from worker threads. Use a bounded latest
  progress value or thread-safe callback to the event loop, consumed only by the owning current
  page. Ignore stale progress/completion after reload/navigation; preserve the picker's existing
  tab-ownership and generation guards. Do not use percentages for stages that have no measure.
  Genome preparation has no progress callback today: an honest indeterminate status suffices.
- A browser disconnect does not cancel a running `io_bound` thread. Say that work may finish
  while the server lives, but does not resume after restart; check Completed Results before
  resubmitting. Never claim cancellation or launch an automatic retry. Keep input snapshots
  leased until the underlying worker actually exits, including if the UI await is cancelled.
  Put worker-owned cleanup in the worker's `finally`, not only a page-disconnect handler.
  Separately cover scheduling failure and cancellation before execution: a worker that never
  starts cannot run its `finally`. Reconcile accepted/started/finished state and release inputs
  exactly once only when execution is known not to start or has actually finished. An interrupted
  wait, including NiceGUI 3.18's `None` return, is never a success result. A scheduling race must
  not release inputs merely because the worker has not yet marked itself started.
- Keep a small process-local record of accepted/running operations, bound to the owning
  framework tab ID. Tab storage carries only its operation ID, not a standalone busy flag.
  Same-tab reload recognizes its live operation and excludes duplicate submit until true worker
  completion; completion clears only the matching operation, never a newer one. A duplicated
  tab has a different tab ID: discard its copied operation ID, do not adopt or clear the original
  operation, and require fresh uploads for file-based forms before any explicit new submission. No copied upload
  handles or automatic retry. With this non-Redis deployment, restart loses both volatile tab
  storage and live-operation records; test the actual reset rather than inventing a persistent
  token. This is UI exclusion/lifetime bookkeeping, not a queue or durable job system.
- Form uploads use the existing app-owned leased workspace mechanism in `picker_io.py`, with
  unique safe destinations and page-local references. Remove replaced/rejected/unsubmitted
  uploads on page release; abandoned/restart-orphaned snapshots expire via the existing sweep.
  On submit, transfer ownership to the operation before an await. The sweep must skip live-owned
  workspaces until the real worker exits, then ordinary cleanup/expiry resumes. Do not assume
  a 24-hour lease exceeds a multi-target run: current per-target timeouts can add up beyond it.
- For uploads, configure widget limits and inspect `event.file.size()` before reading; stream
  larger files into their snapshot with a counted byte limit rather than `event.file.read()`.
  Preserve picker limits (20 MB table; 2 MB/scaffold, ten/20 MB total; 10 million assembled bases).
  Use genome/target/donor environment limits for the new forms, not Streamlit's displayed 200 MB
  widget default. Library content validation remains authoritative.
- Also bound the HTTP body before it reaches multipart parsing: a small upload-specific receive
  guard counts actual bytes, rejects oversized bodies with 413 even without trustworthy
  Content-Length, and permits only bounded multipart overhead. Single-file upload requests
  simplify this limit; per-workflow/file limits still apply server-side. Do not treat the widget
  limit or a scratch directory as a hard request limit. Confirm rejection/disconnect closes
  partial parser/framework files. This is a local upload boundary, not a proxy/service addition.
  Point the upload spool at a private app-owned directory on writable scratch for the NiceGUI
  Python process only: set `tempfile.tempdir` in the full-site entrypoint before `ui.run`, not
  container-wide `TMPDIR`. Engine subprocesses inherit `os.environ` and keep their existing
  temporary-file environment. 100 MB permitted genomes must not spill into the 64 MiB `/tmp` tmpfs.
  Allow capacity for parser spool, framework copy and application snapshot; keep NiceGUI storage
  separate. Clean only this service's orphan spool files at startup after the previous instance
  has stopped. Never sweep another live process's files. A directory alone is not a disk quota.
- Handle expected domain/configuration/I/O errors visibly and restore controls in every outcome.
  A partial guide result is a published result with target failures, not a whole-run crash.
  Retain diagnostics. Never mark an unpublished result completed.

Framework checks behind these requirements: NiceGUI 3.18's
[upload route](https://raw.githubusercontent.com/zauberzeug/nicegui/v3.18.0/nicegui/elements/upload.py)
parses/copies files before callbacks; its
[file upload implementation](https://raw.githubusercontent.com/zauberzeug/nicegui/v3.18.0/nicegui/elements/upload_files.py)
uses temporary files; [execution helper](https://raw.githubusercontent.com/zauberzeug/nicegui/v3.18.0/nicegui/run.py)
can return `None` on interruption; and
[tab storage](https://raw.githubusercontent.com/zauberzeug/nicegui/v3.18.0/nicegui/storage.py)
is volatile without Redis and copies data into duplicated tabs. Verify these boundaries in the
pinned runtime during implementation rather than relying only on widget simulation.

## Files and deployment

Use a small application entrypoint/shell and thin pages in `src/crispr_drawer`; split the new
page renderers by workflow if needed. Reuse `PickerPage`/`PickerController`, `picker_io.py`,
`ui.py` helpers and the existing domain classes. Do not turn `picker_app.py` into a second
domain layer or introduce a plugin/page-discovery framework. Keep `picker_track.js` rendering
semantics stable; only modify it if a demonstrated layout issue requires it.

Provide a clearly named full-site entrypoint and Compose override (proposed
`crispr-drawer-ui` and `compose.nicegui.yaml`). Keep the old picker entrypoint/override as a
compatible picker-only launch, and retain Streamlit as the default through Phase 3. Avoid
silently changing the current picker's `/` bookmark into Home: its compatibility entrypoint
should still open the picker, with its existing draft namespace intact.
Separate one-time application setup (health route, static renderer, expiry timer) from page
registration so each entrypoint registers those once. The full-site override must replace
the image's Streamlit healthcheck with `/healthz`.

The full site needs writable scratch, genomes, results and selections. Its override must retain
the normal startup staging cleanup, unlike `compose.picker.yaml`, which bypasses the entrypoint
and mounts genomes/results read-only. Keep one image/one Compose service, nonroot execution,
read-only root filesystem, dropped capabilities, no-new-privileges, loopback defaults and the
NiceGUI health endpoint. Configure NiceGUI storage in permitted scratch/tmp storage. Do not
change engine images, pins or container architecture merely for styling.

Verify resolved Compose mounts/entrypoint/healthcheck. Only one writable interface may serve a
given genomes/results pair at a time: startup cleanup removes all staging children and could
destroy another writer's in-flight publication. Simultaneous writable previews use separate
loopback ports and isolated scratch, genomes, results and selections. The existing picker-only
read-only override may still accompany Streamlit. Switching the writable interface on shared
roots requires first stopping the existing writer; do not interrupt a running user deployment
without that deployment action being authorized. Never remove volumes or assume old containers exist.
The v3 runtime/test images were present at planning time; older images/cache were removed.

Update `docs/guide-picker.md`, `docs/operations.md`, README launch examples and relevant UI sections
in `PROJECT_BRIEF.md`/`docs/architecture.md` when implementation lands, accurately describing the
temporary dual-interface state. Update `.env.example` only if configuration actually changes.
Phase 4 handles final removal/default-switch docs and tests; do not describe Streamlit as retired.

## Implementation slices and acceptance

Each slice should remain reviewable and keep the current working picker available.

| Slice | Deliverable | Acceptance evidence |
|---|---|---|
| P3.1a | Shared shell with current picker content | Navigation and picker regressions; existing picker-only launch still works; leave/return restores draft |
| P3.1b | Picker regrouping | Desktop/narrow screenshots; keyboard navigation; all operations reachable; local tab changes retain scaffold state/viewport; Locate from Review switches and locates correctly |
| P3.2 | Upload/operation handling and Genomes | Fake-provider form tests; real small genome upload/index/publication in Docker; inventory refresh, inspect, duplicate/invalid/oversized failure and no damaged ready entry |
| P3.3 | Guide Design and result-to-picker handoff | Existing defaults/name tests reused; real multi-target publication then Open in picker without rerun; failed/zero-guide siblings, annotation/warnings, cap/save/reload/reopen/exact selected export |
| P3.4 | Homarm and mixed Completed Results | Fixture-backed stage/evidence/ambiguity/no-pair parity; real small Homarm run in Docker; both workflow types discoverable; selected archive audit/download and corruption failures |
| P3.5 | Full-site deployment and parity review | Resolved Compose security/write roots; health/restart smoke; Streamlit compatibility smoke; updated examples/docs; independent implementation review |

Cross-cutting tests required before declaring Phase 3 complete:

- NiceGUI `user` tests for page flow, eligible genomes, profile change/reset, editable names,
  bounded uploads, busy/error recovery and result identity validation. A delayed fake worker
  proves a second browser remains responsive and repeated submit is excluded.
- Real-browser reload/navigation/disconnect tests while an operation is active: no automatic
  resubmit, no stale page/draft writes, no upload deletion while consumed, completion still
  discoverable if published. Cover scheduling failure, cancellation before start and after start,
  and a delayed-start race. Duplicate-tab tests prove no inherited stuck lock, adopted input
  handles or automatic submission, and no clearing of the original tab's operation. Restart
  loses volatile state and never resumes work; completed bundles remain discoverable.
- Upload tests include replacement, abandonment, page release, orphan expiry and a live-owned
  workspace beyond its lease timestamp. Exercise real HTTP, including an accepted file larger
  than 64 MiB within the genome limit, oversize requests without trusted Content-Length,
  bounded multipart overhead, interrupted transfer cleanup and concurrent tab uploads under
  resolved Compose mounts. Verify in the pinned runtime that both the multipart parser and
  NiceGUI's file copy honor `tempfile.tempdir`, and subprocess temporary-file environment is
  unchanged. A widget-only size test is insufficient.
- One-shot result-link tests cover clean saved and dirty drafts, same/different result, Keep
  draft, failed open, invalid ID, reload and Back without resetting picks or saved revision.
- Two-tab isolation and existing saved-record concurrency/race tests. Preserve the distinction
  between tab ownership and saved-record revision checks.
- Browser picker regressions: both strands, one-base-offset guides, source-rank click identity,
  zoom/pan/reset/resize lettering, initial saved highlight, checkbox/track/tray agreement,
  capped multi-target selection, failed/zero targets, ordering independent of filters/sorting,
  save/reopen/export, source-free table import and multi-scaffold bounds. Update selectors for
  intentional label/layout changes; do not weaken the assertions.
- D16 file-read assertions for picker operations; new mixed-discovery tests proving no payload,
  archive reads or recursive audits on listing. Hidden/broken entries cannot hide valid siblings.
  Full ZIP audit occurs only after its explicit action, on one selected result. Validate unsafe
  IDs, path traversal and symlink handling at the result/download boundaries.
- Keyboard-only selection through the linked table/checkboxes and visible focus; active target,
  selected state, warning/error and save state must not depend on color alone. Check controls at
  200% browser zoom and sidebar/target-rail collapse without horizontal page overflow.
- At 1440×900 with setup collapsed, the track starts within the visible viewport. Important
  headers (Selected, rank, start/end, strand) have readable widths, even if other columns scroll.
  Primary-button text contrast is at least 4.5:1. Preserve full accessible target IDs; do not
  require arbitrary-length identifiers to fit a fixed rail. Use text plus swatches for the legend.
- Run the relevant unit/integration/browser/container checks in fresh images of the implementation;
  preserve exact commands, image IDs, source hashes, outputs and RUN.txt under `~/qbk-code/tmp`.
  Keep live NCBI fetching opt-in; deterministic provider tests cover ordinary acceptance. Do not
  change established legacy KIM tolerances or claim deployment/network-share speed measurements.

The acceptance list above specifies requirements; actual implementation results and their tested
snapshots are recorded in the closure section. The original design inventory's empty browser-page-error
log alone does not establish workflow correctness.

## Review and unresolved choices

Requested Opus 5.5 high as a read-only presentation/design advisor through Paseo, with the real
application context and an explicit UI-only assignment. No safeguard bypass is part of this work.
Opus returned advice successfully **without a provider restriction**, then reviewed the draft's
design and agreed with its direction. Its suggested task-based tabs, single scaffold editor,
compact selection toolbar, readable grid, Locate transition and split P3.1 are incorporated above.
The coordinator retains the picker-only compatibility entrypoint; Opus agreed this improves on
its initial suggestion to just change the route. Opus did not approve technical lifecycle,
storage, validation or deployment details in that design assignment.

The user then requested two fresh independent reviewers and explicitly instructed: **make the
planning edits and pause before implementation**. Both reviewed snapshot
`cf61854cff0dba0dca9a21cc4d836870713a355ad1617cb155398ed2d094aedb` on the base above:

| Reviewer | Agent | Initial verdict and disposition |
|---|---|---|
| Opus 5.5 high | `7ff71230-90fe-4a67-942c-d39724a0ba4f` | Closed all five original blockers and six refinements; ready conditional on one final process-only spool wording/check, now applied |
| Sol 6.1 xhigh, fast (`service_tier=priority`) | `11a29fc5-15fa-4683-8fe8-7d5701032e14` | Closed all four findings; **Ready for user review** |

Both found the D16 split and overall scope sound. Changes cover upload transport/spool limits,
single-writer publication roots, one-shot result links, operation ownership/lifetime, abandoned
upload expiry, local-tab retention and one-time app setup. The coordinator corrected two proposed
shortcuts: a spool directory is not a request limit, and a copied operation ID can still exist in
a live-operation set, so the ownership check must also match the framework tab ID. Active workers
are exempted from expiry rather than assuming every multi-target run is shorter than 24 hours.
Opus's independent review also completed without a provider safeguard. No tests or application
edits were made by either reviewer. An earlier Astra review was canceled when the user selected
this pair; it produced no review verdict.

Both closure reviews examined snapshot
`d9783676e85bc4af6fa433d422e5f071c1e08d2b5d0c70d4b6db6ebae116baa5`.
Opus then required restricting spool placement to Python's `tempfile.tempdir`, preserving
subprocess `TMPDIR`, and checking parser/framework behavior in the pinned runtime. Those exact
requirements are applied above. Subsequent edits record closure/evidence, clarify that fresh
uploads apply to file-based forms, and format prose; no implementation is implied. This final
wording adjustment was applied by the coordinator, not a separate implementation review.

The user subsequently accepted the plan and requested complete implementation, both original
reviewers' independent code reviews, and coordinator intent/parity review in the original
interface-overhaul pull request. Runtime
upload behavior, async lifecycle and UI acceptance require fresh implementation checks; planning
evidence below does not establish them. The two planning preview containers are stopped and retained.

The sidebar placement/local picker tabs, the explicit archive-audit action, and the
worker lifetime/reload rules were reviewed before implementation. Selected-guide handoff into later tools,
automatic selection, box-select/spacing enforcement, queues, authentication, SLS and scientific
changes remain out of scope. Do not reopen settled Phase 1/2 selection/export decisions.

## Exact planning evidence

All paths below share prefix `/home/qbk/qbk-code/tmp/p3-20261023/` and the matching `RUN.txt`
records clean base `3aba4603020953aed1dab8d59c18be4bb471bbd7`. Documentation edits made after
capture do not alter the inspected application; `source-hashes.json` records its source bytes.

- Provenance/recipe: `RUN.txt`, `source-hashes.json`, `launch-commands.json`, `inspect.mjs`.
- Streamlit screenshots: `streamlit-home.png`, `streamlit-genomes.png`,
  `streamlit-accession.png`, `streamlit-inspect.png`, `streamlit-guides.png`,
  `streamlit-guides-advanced.png`, `streamlit-homarm.png`, `streamlit-results.png`.
- Picker screenshots: `picker-empty.png` (unopened state), `picker-loaded.png`, `picker-import.png`.
  Each screenshot has matching `.txt` visible page text. `picker-input-hashes.json` records
  the copied consumed-file fixture. `browser-errors.json` records browser page errors.
- Container identities: `p3-streamlit-20261023.json`, `p3-picker-20261023.json`.
- Quota check: `quota.json`, checked 2026-10-23 18:54 UTC; informational only, not a budget.
- Opus advice: `advice/OPUS-DESIGN-ADVICE.md`, `advice/OPUS-FINAL-REVIEW.json` and
  `advice/context.json`, with their own `advice/RUN.txt` recording the later dirty documentation
  state. Advisor agent: `11425e5a-6b10-43a0-9a44-7739760ff205` (Opus 5.5 high).
- Independent reviews: `reviews/RUN.txt`, frozen `reviews/PHASE-3-PLAN.md`,
  `reviews/SOL-INITIAL.json`, `reviews/OPUS-INITIAL.json`, and `reviews/RESUME.json`.
  The review RUN records the dirty documentation state; the application source is unchanged.
- Closure: `reviews/closure/RUN.txt`, reviewed `reviews/closure/PHASE-3-PLAN.md`,
  `reviews/closure/SOL-CLOSURE.json` and `reviews/closure/OPUS-CLOSURE.json`.
  Final local documents, patch and hashes are retained under `final/` with its own `RUN.txt`.
- Stopped preview evidence: `stopped-containers.json`, `p3-streamlit-20261023.log`,
  `p3-picker-20261023.log`.

The input fixture's source was
`/home/qbk/qbk-code/tmp/crispr-fast-open-20261023T111231Z/final/results/`.
Prior verification records remain historical, as described in the handoff; this plan does not
reinterpret them as tests of the Phase 3 work.
