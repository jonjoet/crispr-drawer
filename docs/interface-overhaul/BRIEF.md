# Interface overhaul: approach and decisions

Date: 2026-10-19; updated 2026-10-24

Branch: `interface-overhaul`, from `main` at `e74c1e302b571b6a6e507c27a894e26ffe192fc7`

Status: Phases 0–4 complete. NiceGUI is now the image and plain Compose default; Streamlit
is retired. Astra high planned Phase 4, Opus 5.5 high approved the corrected plan, Sol 6.1
xhigh fast implemented it, and the same Opus reviewer returned **Ship** at `15aaec7`.
The coordinator independently cleared the code, default deployment and browser intent checks.
The [Phase 4 closure](PHASE-4-PLAN.md#implementation-closure-and-verification-scope) records
exact source identities, evidence and limits. Existing full-site and picker-only overrides remain
compatible. Run `CRISPR_DRAWER_PORT=8601 docker compose up -d --build` using the existing
project, deployment settings and mounts. No merge or deployment is implied.

The [Phase 1 plan](PHASE-1-PLAN.md) records implementation,
verification, and independent review closure. Sol implemented C1–C6; Astra reviewed the code and
closed both findings after fixes. Opus review was blocked by a provider safeguard.
The [Phase 2 plan](PHASE-2-PLAN.md) records the completed picker, real-browser acceptance,
and independent implementation review. Sol implemented it; Astra closed both findings after fixes
and returned **Ship Phase 2**. Phase 3 covers the port of
search submission, Homarm, and genome management. The [Phase 3 plan](PHASE-3-PLAN.md)
also includes redesigning the picker's presentation alongside those pages, following the user's
2026-10-23 question and D17. It is grounded in a fresh browser inspection of Streamlit;
Opus 5.5 supplied design advice without a provider safeguard. Fresh Opus 5.5 and Sol 6.1 xhigh
fast reviews prompted targeted plan corrections. Sol cleared the revision; Opus closed its
findings with one final spool-isolation wording change, now applied. The user accepted the plan
on 2026-10-23; gpt-6.1-sol implemented the full site and picker presentation. Fresh verification is
recorded in the Phase 3 plan's implementation handoff. Both original reviewers examined the initial
implementation; their upload/lifecycle and small compatibility/display findings are corrected.
Both reviewers cleared the corrected implementation at `90fe378` and the compact-picker layout
at `96f641e`. The coordinator's fresh visual, navigation/state and single-container deployment
check passed on that final application snapshot. Exact evidence and its commit-specific limits
are recorded in the [Phase 3 plan's closure](PHASE-3-PLAN.md#implementation-closure-and-verification-scope).
At Phase 3 closure, the full NiceGUI site ran search and picking in one container while Streamlit
remained the default. The historical [Phase 4 handoff](HANDOFF-2026-10-24-phase4.md)
records that transition and the subsequent circular-GFF
correction and merged SMB publication retry. On 2026-10-24 the user said the new design is
"much better" and confirmed the SMB fix works in their deployment.
The earlier [Phase 3 handoff](HANDOFF-2026-10-23-phase3.md) remains historical planning context.
This brief is the governing summary for the overhaul, including the user decisions recorded in
handoff sections 3a–3c and the subsequent rulings below. It is not an implementation plan.
Where it conflicts with the UI sections of `PROJECT_BRIEF.md` or `docs/architecture.md`, this brief
is newer and governs the overhaul branch.
Those documents should be updated when the corresponding implementation lands, not before.

## Goal

Replace the Streamlit interface with an interactive one whose first new capability is graphical
guide picking:

1. Open a completed guide result (and later, run a new search) for a FASTA or multi-FASTA.
2. View each target's sequence, designed guides, and any supplied annotation.
3. Click individual guides in a viewer that stays linked to a sortable, filterable table.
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
| D11 | Defer automated guide selection; Phase 1 covers manual selection contracts. | User ruling, 2026-10-22. |
| D12 | Set one guide count for all targets, enforced as a hard cap separately per target. Partial selections may be saved and exported as tables; constructs require that count for each included target. | Latest user ruling, 2026-10-22, supersedes the earlier global-cap decision. Reopening an over-limit record may simply fail validation. |
| D13 | No box-select. Pick individual guides in the track or linked table. | The user primarily wants well-separated guides; automatic selection remains deferred. |
| D14 | One target per array/construct; every construct has the same spacer count. | User ruling, 2026-10-22. Apply each target's guides to every requested compatible scaffold. |
| D15 | N ordered scaffold FASTA sequences default to N−1 internal guide slots; independently allow a leading slot and a trailing slot. | User ruling, 2026-10-22: four sequences default to three guides, or four/five with one/both end slots. |
| D16 | Picker discovery reads guide metadata only. Normal open/restore/reopen/save/export check only consumed result files; whole-tree/archive audits remain at publication or explicit audit. | User ruling, 2026-10-23: speed on network shares takes precedence over repeated audits of published bundles. Preserve consumed-file integrity, geometry, source identity and record concurrency; no cache or background validator. Supersedes earlier runtime full-audit wording in Phases 1–2. |
| D17 | The new NiceGUI site should try to match the design of the existing Streamlit site. | User ruling, 2026-10-23. Inspect the running Streamlit pages when planning Phase 3; preserve familiar navigation, page organization, form grouping and visual hierarchy where practical. |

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
  like the CLI and the former Streamlit pages: no domain logic in UI code.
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
- A horizontal coordinate track: overlapping guides stacked in separate lanes, genome-browser
  style, with strands packed separately. Mark PAM and cut site once their semantics are settled
  (see C3). Near-identical guides offset by one base must remain individually selectable using
  zoom and the linked table; stacking alone does not make them distinguishable at low zoom.
- Zoom and pan; base letters shown as text at high zoom.
- Click individual guides to add or remove them; a linked AG Grid Community table with sorting
  and filtering. Positions should make separation easy to judge; no automatic spacing constraint
  is implied by the user's preference for well-separated guides.
- The operator specifies one guide count up front, enforced as a hard cap separately per target;
  selecting fewer is allowed while building the selection or exporting tables. Track and table
  additions obey the same cap; exceeding it on one target leaves the selection unchanged and
  does not prevent additions to other targets below the cap.
- A selection tray spanning targets; save, reopen, and export.
- Export selected-guide tables per submitted gene in the operator's choice of long or wide form,
  and actual guide constructs as CSV and multi-FASTA (see C6).
- Optional annotation track when the result includes `annotation.gff3`.

Dense-track readability and correct selection identity matter more than polish.

## Data contracts to settle before UI work

These live in the library, are tested there, and do not depend on the UI:

- **C1 Canonical guide ID.** The proposal is `<target_id>/<rank>`, scoped to a result. Both columns
  already exist in `guides.tsv`; the guide GFF3 `Name` is `<target_id> guide <rank>`, not the
  canonical ID string. The GFF3 `ID` (`guide-000001`) is a positional index after sorting, so it
  cannot be the canonical ID. The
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
  root, distinct from the three existing roots) is decided in the implementation plan. Record the
  common per-target hard cap and reject records exceeding it on any target on load; special
  recovery behavior is unnecessary. Automated selection is deferred.
- **C5 Scores.** Preserve current semantics: model scores, not calibrated editing probabilities;
  unavailable values stay unavailable (`NA`), distinct from a numeric zero.
- **C6 Export.** Two required export families: selected-guide tables per submitted gene, in the
  operator's choice of long or wide form; and CSV plus multi-FASTA of actual guide constructs,
  with the selected guide inserted into an operator-supplied construct, not a hard-coded cassette
  or a spacer-only export. Retain selected `guides.tsv` rows in original file order as a baseline
  export, independent of the active target, table sorting, or filters, with provenance (result ID,
  metadata checksum, selection name). The supplied HTML prototype interleaves ordered FASTA
  fragments with selected sequences in original table order, one array per target; N fragments
  create N−1 guide slots by default. The user now requires optional leading and trailing slots,
  independently selectable per scaffold. A single nonempty fragment is permitted with one or
  both end slots; the effective slot count must match the configured guide count. Every exported construct contains one target's guides
  and the configured common spacer count; incomplete targets must be completed or explicitly
  removed from the selection before construct export. The prototype is a behavioral reference,
  not an implementation requirement.
  The Phase 1 plan should address the user's proposed improvements: apply the same selected
  guides to multiple scaffolds and reuse a previously exported selection table with new
  scaffolds without repeating selection. Keep scaffold input independent of selection state.
  Derive inserted spacers through C3. The corrected prototype has optional PAM stripping
  (enabled by default), an IUPAC pattern, and a 5′/3′ position choice; unmatched sequences are
  left untrimmed with a warning. It supersedes the first uploaded copy. See the Phase 1 plan
  for the source reference and proposed table, scaffold, ordering, and slot-count contracts.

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
  interactions (click, zoom, pan) need a real browser (NiceGUI's `screen` fixture or
  Playwright), because the `user` fixture does not execute JavaScript.
- **Verify the base-letter track first.** It probably needs an ECharts custom-series `renderItem`
  written in JavaScript, which NiceGUI accepts through `:`-prefixed option keys. Prove it early on a
  real result. If it fails, the fallback is a small custom JavaScript element inside NiceGUI, not a
  framework change.

## Phases

0. **Prerequisites — complete.** Completion and historical evidence paths are recorded in
   `HANDOFF-2026-10-22-astra.md` sections 2 and 4; those runs predate the current commit and are
   not fresh verification of it.
   - Refresh the NiceGUI reference (`~/qbk-code/ag-api-ref/nicegui`) to 3.18.
   - Produce at least one real completed Cas12a guide result on this host to develop and test
     against, and record its guide density per target.
1. **Library contracts** C1–C6, with unit tests and a CLI command to export a saved selection.
2. **Picker on completed results.** A read-only NiceGUI application with a results browser,
   target navigator, track, table, and selection save/reopen/export, served alongside Streamlit
   (separate port or Compose profile). Browser acceptance test:
   > Open a real multi-target result; select individual guides on both strands by clicking;
   > confirm the table stays in sync; switch targets; save; reload the page; reopen; export exactly
   > the selected guides. Include near-identical guides offset by one base, using zoom and the
   > linked table to distinguish them, and verify the agreed guide-count behavior.
3. **Port the remaining workflows:** guide search submission, Homarm, and genome management.
4. **Retire Streamlit — complete.** NiceGUI is the default. `README.md`, `PROJECT_BRIEF.md`,
   `docs/architecture.md`, operations guidance and browser/container tests were updated together.
   See the [Phase 4 plan and closure](PHASE-4-PLAN.md).

Each phase gets its own implementation plan and review before implementation starts.

## Open questions

- Selections: one default set per result, named sets, or both? (Without authentication, all
  selections are shared by everyone who can reach the application.)
- Review the Phase 1 proposals for long/wide table columns, scaffold input, guide ordering,
  slot-count validation, multiple scaffolds, and reuse of exported selection tables.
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
