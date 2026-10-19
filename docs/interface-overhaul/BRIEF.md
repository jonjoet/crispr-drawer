# Interface overhaul: approach and decisions

Date: 2026-10-19

Branch: `interface-overhaul`, from `main` at `e74c1e302b571b6a6e507c27a894e26ffe192fc7`

Status: decisions recorded; no implementation has started. This brief is the governing summary for
the overhaul. It is not an implementation plan. Where it conflicts with the UI sections of
`PROJECT_BRIEF.md` or `docs/architecture.md`, this brief is newer and governs the overhaul branch.
Those documents should be updated when the corresponding implementation lands, not before.

## Goal

Replace the Streamlit interface with an interactive one whose first new capability is graphical
guide picking:

1. Open a completed guide result (and later, run a new search) for a FASTA or multi-FASTA.
2. View each target's sequence, designed guides, and any supplied annotation.
3. Click or box-select guides in a viewer that stays linked to a sortable, filterable table.
4. Build one selection spanning multiple targets; save it, reopen it, and export exactly those guides.

The application should grow into a small set of closely related, highly interactive tools (guide
design, Homarm, genome management, and later tools that consume selected guides) without becoming
a general tool platform.

## Decisions

| # | Decision | Reason |
|---|---|---|
| D1 | crispr-drawer stays a standalone application, separate from SLS (`jonjoet/cc_SLS`). | It is a set of closely related interactive tools; SLS is a general job launcher and should not be crowded with them. |
| D2 | Searches keep running synchronously, inline, as in v1. No job queue, worker, Prefect dispatch, or scheduler. | Cas12a searches are fast with small outputs and use is light. Dispatch overhead would exceed most search times. |
| D3 | The UI framework is **NiceGUI**, replacing Streamlit. | Per-session live state and targeted updates instead of whole-script reruns. Shares one framework, testing approach, and deployment pattern with SLS, and keeps later embedding of the picker in SLS possible. |
| D4 | Use a current NiceGUI release (3.18.0 at the time of writing; pin `>=3.18,<4` and lock the exact version in the image). | SLS is a prototype pinned to `>=3.11,<4`; it will be upgraded when SLS work resumes. crispr-drawer does not inherit its pin. |
| D5 | The guide picker is our own track drawn with `ui.echart` (canvas), linked to a `ui.aggrid` table. | The picker needs a narrow feature set. Drawing it ourselves avoids wrapping a third-party React viewer and handles thousands of guides. |
| D6 | No React, Panel, npm, or separate frontend build. | Follows from D3 and D5. |
| D7 | One image, one Compose service. No database, authentication, or internal service API. | v1's operational simplicity is preserved; nothing in the goal requires more. |
| D8 | Saved selections are separate JSON records outside the immutable result bundles. | Published results are immutable and checksummed; mutable user state must not be written into them. |
| D9 | The Streamlit interface keeps working until the NiceGUI interface reaches parity, then is removed. | v1 stays usable throughout the branch. |
| D10 | SLS integration is limited to an optional bulk-search `tool.yaml`, handled separately. | See "Separate tracks". |

### Alternatives considered and rejected

Recorded so they are not reopened without new evidence:

- **FastAPI + React/TypeScript SPA.** Viable, but adds a frontend build, an API contract, and a
  second language. It was favoured only while the plan was to wrap a React viewer; D5 removed that need.
- **Panel.** A good fit for linked plot/table views, but a slightly worse fit for the rest of the
  application, and it would not share a framework with SLS.
- **Streamlit with a custom component.** Every interaction reruns the page script; the linked
  viewer/table/selection/target state would end up inside one large custom component.
- **Embedding SeqViz, Open Vector Editor, JBrowse, Gosling, SODA, or Nightingale as the picker.**
  Each brings features the picker does not need and a bridging cost. The existing JBrowse bundle
  export is unaffected and stays.
- **Running searches through SLS/Prefect, or adding a manifest-driven tool-discovery layer.** See D1
  and D2. Adding a tool here means adding a page and its library function.

## What does not change

- The modern `crispr_drawer` library remains the source of truth. NiceGUI pages are thin adapters,
  like the CLI and the current Streamlit pages: no domain logic in UI code.
- The frozen Python 2.7 CHOPCHOP subprocess runtime, vendored engine, profiles, and scoring semantics.
- The three storage roots (scratch, genomes, results), immutable atomic publication, and the existing
  guide and Homarm result-bundle contracts (`docs/guide-results.md`, `docs/homarm-results.md`).
- Existing completed results must open in the new interface without rerunning searches or
  republishing bundles.
- Binding to loopback by default, the Compose deployment model, and the CLI.

## First useful version of the picker

- One active target at a time, with a target navigator showing guide and selection counts. Failed
  and zero-guide targets stay in the navigator and remain distinguishable, with per-target status,
  failure diagnostics, and warnings.
- A horizontal coordinate track: guides as rectangles packed into lanes, separated by strand, with
  PAM and cut site marked once their semantics are settled (see C3).
- Zoom and pan; base letters shown as text at high zoom.
- Click and box-select to add or remove guides; a linked AG Grid table with sorting and filtering.
- A selection tray spanning targets; save, reopen, and export.
- Optional annotation track when the result includes `annotation.gff3`.

Dense-track readability and correct selection identity matter more than polish.

## Data contracts to settle before UI work

These live in the library, are tested there, and do not depend on the UI:

- **C1 Canonical guide ID.** The proposal is `<target_id>/<rank>`, scoped to a result. Both columns
  already exist in `guides.tsv`, and the guide GFF3 `Name` attribute carries the same pair. The GFF3
  `ID` (`guide-000001`) is a positional index after sorting, so it cannot be the canonical ID. The
  uniqueness of `rank` within a target must be verified, against the engine and real results, before
  this is adopted.
- **C2 Coordinates.** `guides.tsv` uses zero-based half-open `target_start_0`/`target_end_0`; GFF3 is
  one-based inclusive. The picker consumes the library's internal half-open intervals; any conversion
  happens in one documented place (`docs/output-conventions.md`).
- **C3 PAM, protospacer, and cut site.** Establish from the engine what each guide interval includes
  for each enzyme profile and strand before drawing any of them. Do not infer it from sequence length.
- **C4 Selection record.** A JSON record that holds a result ID, the SHA-256 of that result's
  `run_metadata.json`, the canonical guide IDs, a name, and timestamps. On load, a checksum mismatch
  or a missing guide ID is an error, not a silent partial load. Storage location (a separate durable
  root, distinct from the three existing roots) is decided in the implementation plan.
- **C5 Scores.** Preserve current semantics: model scores, not calibrated editing probabilities;
  unavailable values stay unavailable (`NA`), distinct from a numeric zero.
- **C6 Export.** At minimum, all selected rows of `guides.tsv` in their original file order, regardless of the
  active target, table sorting, or filters, plus provenance (result
  ID, metadata checksum, selection name). Other formats only on request.

## NiceGUI implementation rules

These are known framework pitfalls; follow them from the first page:

- **Do not block the event loop.** One event loop serves every connected browser. Long or blocking
  calls (searches, genome preparation, bundle validation) run via `await run.io_bound(...)`. The
  user still experiences the search as synchronous.
- **Do not resend the whole chart on each click.** Load a target's guides into the chart once;
  apply highlight and selection changes as partial updates (`run_chart_method`, partial `setOption`,
  or dispatched actions), not by rebuilding options and calling `update()`.
- **Unsaved selection survives a reload.** Keep in-progress selection state in `app.storage.tab`
  (accessed only after `await ui.context.client.connected()`; earlier access raises `RuntimeError`)
  or save it to its selection record; a page reload starts a new client.
- **Test at the right level.** Python-side logic and page flow use NiceGUI's `user` fixture. Chart
  interactions (click, box-select, zoom) need a real browser (NiceGUI's `screen` fixture or
  Playwright), because the `user` fixture does not execute JavaScript.
- **Verify the base-letter track first.** It probably needs an ECharts custom-series `renderItem`
  written in JavaScript, which NiceGUI accepts through `:`-prefixed option keys. Prove it early on a
  real result. If it fails, the fallback is a small custom JavaScript element inside NiceGUI, not a
  framework change.

## Phases

0. **Prerequisites.**
   - Refresh the NiceGUI reference (`~/qbk-code/ag-api-ref/nicegui`) to 3.18.
   - Produce at least one real completed Cas12a guide result on this host to develop and test
     against, and record its guide density per target.
1. **Library contracts** C1–C6, with unit tests and a CLI command to export a saved selection.
2. **Picker on completed results.** A read-only NiceGUI application with a results browser,
   target navigator, track, table, and selection save/reopen/export, served alongside Streamlit
   (separate port or Compose profile). Browser acceptance test:
   > Open a real multi-target result; select overlapping guides on both strands by click and box;
   > confirm the table stays in sync; switch targets; save; reload the page; reopen; export exactly
   > the selected guides.
3. **Port the remaining workflows:** guide search submission, Homarm, and genome management.
4. **Retire Streamlit** once the NiceGUI interface reaches parity. Update `README.md`,
   `PROJECT_BRIEF.md`, `docs/architecture.md`, and the browser tests in the same change.

Each phase gets its own implementation plan and review before implementation starts.

## Open questions

- Selections: one default set per result, named sets, or both? (Without authentication, all
  selections are shared by everyone who can reach the application.)
- Export formats beyond the selected TSV rows (for example FASTA of selected guides or oligo-order
  formats).
- Whether selected guides should feed directly into later tools (for example Homarm or primer design),
  and the shape of that handoff.

## Separate tracks (not part of this branch)

- **SLS bulk-search tool.** A `tool.yaml` in SLS can run `crispr-drawer guides design` with the
  existing image by overriding its command (the entrypoint runs `genome cleanup-staging` and then the
  given command). The CLI needs the genome, results, and scratch roots; SLS currently mounts only
  per-job `inputs/` and `output/` and passes no environment, so SLS needs mount/env support or a
  wrapper. Handle it in the SLS repository.
- **Bundled-component licensing.** The vendored tree includes inDelphi files whose license restricts
  commercial use, though crispr-drawer does not expose inDelphi. Resolve separately, without removing
  files blindly (vendor-integrity and provenance checks apply).
- **Legacy KIM score precision.** Small CPU-dependent float differences in three legacy scoring
  assertions were observed in another environment. Recheck on this host; do not change assertions or
  scientific code as part of the UI work.
