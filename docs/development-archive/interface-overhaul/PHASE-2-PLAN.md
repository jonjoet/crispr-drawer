# Phase 2: interactive picker on completed results

Date: 2026-10-23

Author model: gpt-6-astra

Base examined: `34c3acf2ce6398b9f4deee51d571e6b692c39ef8`, branch `interface-overhaul`.

Status: implemented and independently reviewed; both implementation findings are fixed and
closed. Astra returned **Ship Phase 2**. See the completion
record below for exact evidence, source identity, and verification limits.
The [brief](BRIEF.md) governs. Phase 1 is committed and reviewed; its C1–C6 library
contracts are the starting point, not proposals to redesign. Choices below are implementation
proposals unless explicitly identified as user decisions.

## Outcome and scope

An operator can open an existing completed guide result, inspect one target at a time, choose
individual guides in a zoomable track or linked table, keep a selection across targets and page
reloads, save/reopen it, and download selected tables or assembled constructs. A separate assembly
view can reuse an exported long/wide table with new scaffolds without loading the source result.

Keep Streamlit working. Guide searches, Homarm, genome management, and removing Streamlit remain
Phases 3–4. Do not add automation, minimum-spacing rules, box/range selection, databases, accounts,
queues, a service API, or a frontend build. The picker reads results; only named selections and
scratch exports/uploads are writable. This is not a read-only selection store.

Assume the existing small shared deployment, one Python process per UI, light concurrent use.
Saved records are shared; unsaved drafts belong to one browser tab. Keep the established
per-target cap, source-order export, unavailable scores/cuts, and scaffold slot semantics.

## User flow

1. **Completed guides.** Refresh using metadata-only `ui.scan_completed_guide_results` in an I/O worker.
   **User ruling, 2026-10-23:** do not repeat publication's tree/archive audit while browsing.
   Show guide results, dates, profile, target counts, and metadata issues; exclude Homarm from
   picker choices without calling it invalid. Only load paths discovered under configured results.
   A corrupt entry must not hide usable results. Open through `SelectionStore.result` so directory
   identity and consumed-data C1–C3 validation remain authoritative. Read only metadata, targets,
   guides, warnings and declared annotation; check consumed hashes from those same bytes. Reuse
   parsed annotation during target navigation. Full audits remain at publication/explicit audit;
   this supersedes earlier runtime audit language, not historical verification records. Save,
   restore, reopen and export use the same normal loader. No arbitrary server-path field.
2. **Selection setup.** Enter a name and positive integer "Guides per target" before picking.
   Default the count to 3, visibly editable. Creating a draft does not save a record. Changing the
   count calls `with_cap`; an invalid decrease leaves both count and picks unchanged with an error.
   Show each target's `selected / limit`, guide count, status, and original FASTA ID when different.
3. **Inspect and choose.** A target navigator sits beside the track, with the active-target table
   below. A persistent tray groups selected guides by target and supports individual removal and
   explicit removal of all guides for one target. Show target and run warnings and failure details.
   Failed and successful zero-guide targets stay navigable, with an empty track/table explanation.
4. **Save/reopen.** Save uses `SelectionStore.save` and the loaded record checksum. Provide a named
   record chooser displaying name, result ID, update time, and short record ID (names need not be
   unique). Reopen uses `SelectionStore.load`, never a partial load. Offer "Save as new" through
   `GuideSelection.create` with a fresh ID. No silent overwrite on conflict: retain the draft and
   offer reopen or save as new. Replacing an unsaved draft by another result/record requires a
   local discard confirmation; switching targets never discards picks.
5. **Download tables.** Explicitly save changes first. Export buttons require a clean saved
   selection; show "Save changes to export" while dirty. Choose original, long, or wide. Call
   `export_selection`, package its TSV and provenance together as a ZIP, and download it. Partial
   and empty selections remain valid. Table sorting/filtering never changes membership or order.
6. **Build constructs.** Use the clean saved selection, or upload one library-format long/wide TSV
   in a separate "Assemble from table" view. Imported tables retain their unverified source claims;
   they do not become saved selections. Upload one or more named scaffold FASTAs, each with separate
   leading/trailing slot checkboxes, both initially off. Display fragment count, effective slots,
   configured count, and incomplete targets before assembly. One or more nonempty fragments are
   accepted. Changing scaffolds never changes picks. Call `read_scaffold` and `assemble_constructs`;
   require every included target to have exactly the configured count, with no truncation or
   silent dropping of incomplete targets. Download CSV, multi-FASTA, and provenance together as ZIP.
   Show source-table spacer order; provide no manual PAM stripping or reordering control.

The assembly-from-table view remains usable with no results directory available. It has its own
input state and does not replace the picker's selection. Its existing 20 MB table and 2 MB per
scaffold limits apply server-side as well as in upload widgets. Limit one assembly request to
10 scaffolds (20 MB total scaffold content) initially, report this visible UI limit, and keep the
library's existing limits unchanged. Retain uploaded bytes only in unique scratch snapshots; no
client filenames become server destinations. A browser reload may require scaffold re-upload;
selection persistence does not imply persisting uploads.

Before calling the in-memory assembler, enforce a UI limit of **10,000,000 total assembled bases**
per request, across all target/scaffold pairs. Calculate it from the validated selection table and
scaffolds without constructing sequences: `target_count * sum(scaffold fragment lengths) +
scaffold_count * sum(selected spacer lengths)`. Count each target once and every selected spacer
once in those sums; slot/completeness validation still applies. Apply this check to both saved
selections and imported tables, reject over-budget requests before assembly/publication, and show
the calculated total and limit. This bounds sequence expansion before CSV/FASTA duplication; it is
not a claim that output bytes or process memory equal the base count. Keep the Phase 1 library
limits unchanged. Test the exact boundary and one base over with the assembler spied or stubbed,
including a small-input/many-target expansion case, without allocating oversized output.

## Presentation and chart contract

Use `ui.echart(renderer='canvas')` and `ui.aggrid(modules='community')`. No Enterprise features.
The table is the keyboard-accessible selection alternative to the canvas. Give controls labels,
visible focus, text selection counts, and selected outlines as well as color.

### Coordinates and layout

- All chart positions are target-local zero-based boundaries. Label the axis "Target position
  (0-based)"; tooltips/table show explicit `[start, end)` and strand. At base zoom place sequence
  character `i` at `i + 0.5`. Do not mix one-based labels into that axis.
- Pack guide intervals deterministically, separately for `+` and `-`, sorted by start, end, and
  canonical ID. Reuse the first lane whose previous end is `<= start`; adjacent intervals can
  share a lane. Pack once per loaded target, not on every click or zoom. Label strand groups;
  show direction and the library-provided spacer/PAM subintervals, without reverse-complementing
  the already oriented guide sequence. The reference sequence letters follow the target FASTA.
- Guides are custom-series graphics with canonical IDs in their data. Body and PAM clicks map to
  the same guide exactly once. No inferred cut marks: show "Cut positions unavailable" in the
  geometry legend. Show PAM styling separately from selection styling.
- Provide slider and inside zoom/pan, a reset-view button, and "Locate" from a table row or tray
  item to zoom to that guide with flanks. Locating does not toggle selection or erase filters.
  Preserve viewport on selection updates. Target changes may reset viewport to the full target.
- Draw letters only when the visible base width is readable (initial threshold 12 CSS px/base),
  and only for the visible interval plus a small margin. Do not send 40,000 text graphics for a
  whole target. Send sequence once per target; derive the visible letters in the browser or send
  a throttled viewport slice. The early proof chooses the smaller working implementation.
- A validated `annotation.gff3`, when present, appears in its own simple interval track, aligned
  with the same axis. Reuse `gff.py` validation; add only a typed projection for presentation,
  converting `[start, end]` to `[start - 1, end)` once. Retain type, strand, and plain-text label
  (`Name`, then `ID`, then type), decode GFF attribute values, and pack overlapping annotations.
  Do not infer gene models, splice relationships, or genome coordinates. No annotation is a
  normal state. Rendering unusual optional labels must not execute HTML or JavaScript.

### Linked state and events

One server-side `GuideSelection` is authoritative. Both views send an explicit guide ID and desired
selected boolean through the same controller operation using `add`/`remove`. Validate the result
identity and active target generation on every event; ignore delayed events from a previous chart.
Keep result/checksum, target ID, and guide ID distinct from row/series indices.

The table shows an explicit per-row selected checkbox, canonical ID, rank, start/end, strand,
guide/spacer sequence, raw score label/value, GC, and available off-target columns. Prefer a
boolean cell editor over AG Grid's range-capable row-selection machinery. Disable select-all,
range/shift selection, bulk clipboard edits, and other paths that could submit multiple additions.
Sorting/filtering applies to table presentation only; filtered-out picks stay in the tray and chart.
Numeric score sorting/filtering uses `None` for unavailable values while displaying `NA`; never
coerce missing scores to zero or describe scores as editing probabilities.

After acceptance, update the draft and counts, the affected table row, and a small selection-overlay
series or equivalent ECharts action. Do not rebuild the main chart or resend sequence/guide arrays.
The overlay is silent to pointer events. On cap rejection, restore any optimistic table checkbox
and show the reason; chart/table/tray must converge to the unchanged server selection. Programmatic
table changes must not feed back as new user commands. Retain sort/filter and zoom on toggles.

## State, concurrency, and I/O

- Build each page in a client context; access `app.storage.tab` only after `await client.connected()`.
  Store one current picker draft: version, selection JSON, active target, saved-record checksum (or
  none), and dirty state. Do not store widget objects, uploaded file paths, or shared mutable global
  selections there. A per-client controller owns widgets and its loaded immutable result.
  On every page reconstruction, install a fresh random controller ownership token in tab storage
  immediately after connection and before awaited restoration work. Every handler captures that
  token; check it against the current tab token before any draft mutation, and again after every
  await before applying a completion. Check and update without yielding between them. A replaced
  controller must not replace the draft, clear its dirty flag, change its saved checksum, or apply
  stale UI/download results. Keep result/target generation checks too; a per-controller generation
  alone does not protect the tab from an older page's still-running asynchronous handlers.
- On reload, reconstruct with `GuideSelection.from_json`, reload/validate the source, then validate
  the draft. Invalid/missing/changed sources show an error and block edits/saves/exports, preserving
  the draft until explicit discard. Saved-record checksum still protects against a concurrent save.
  A saved record changed elsewhere does not silently replace unsaved work.
- Unsaved state survives same-tab reload and reconnect within the running server's tab lifetime.
  It does not survive server restart; say "Save to keep this selection after server restart".
  Use a finite tab age (initially 24 hours); no Redis or filesystem-backed browser session layer.
  Duplicated tabs become independent drafts and conflict through the existing checksum guard.
- Serialize mutations per page/controller. In-memory add/remove operations do not yield between
  read and replacement. Disable affected commands during awaited saves/exports and use a load
  generation token so a late worker result cannot overwrite a newer result/target selection.
  Do not assume reload cancels I/O. An old save may already have written its captured snapshot to
  disk; its stale completion must leave the newer tab draft untouched. The filesystem checksum
  guard still detects that changed revision on a later save; offer reopen or save as new rather
  than silently adopting the old completion's checksum. Ownership tokens protect tab state, not
  cancellation or rollback of a committed file write.
  A separate browser remains responsive while one browser loads or exports.
- Run scan/load/validation, record discovery/save, upload snapshotting/parsing, annotation reads,
  export assembly and ZIP work with `await run.io_bound(...)`. No widgets are created in workers.
  Show progress and handle domain exceptions as actionable errors. Preserve draft on failure.
- Record discovery is a small library helper next to `SelectionStore`: enumerate regular JSON
  records, parse/validate their structural summaries, return issues per bad file, and fully validate
  source bindings on reopen. Never make listing every saved name reload the same large bundle many
  times. Missing selections root means an empty list; unreadable roots are reported. Symlinks and
  malformed names are refused using existing safeguards.
- Export from a fresh loaded saved record matching the displayed checksum; if it changed, require
  reopening rather than exporting someone else's revision. Use unique directories under scratch,
  outside immutable roots, through the existing publication functions. ZIP only the known output
  filenames. Serve through NiceGUI's download facility; never expose a storage root as static files.
  Retain a generated ZIP until its download can finish; dispose of owned transient uploads and
  exports on replacement/session expiry using a bounded lifecycle. Do not delete shared scratch or
  audit evidence, and do not rely on immediate unlink after triggering a download.

## Code and deployment changes

Keep the CLI and library importable without starting a web server. Proposed layout:

| Surface | Work |
|---|---|
| `src/crispr_drawer/picker_app.py` | Entrypoint and pages, thin adapters, progress/errors/downloads. |
| `src/crispr_drawer/picker.py` | Small controller/state and deterministic track projection; no engine logic. |
| `src/crispr_drawer/picker_track.js` | Only custom render/event helpers that ECharts needs; packaged with Python. |
| `selections.py`, `gff.py` | Narrow record discovery and annotation projection helpers with tests. |
| `pyproject.toml`, runtime/dev requirements | NiceGUI `>=3.18,<4`; image resolves and pins exact 3.18.0 plus compatible transitives; test tools only in verification target. |
| `Dockerfile`, Compose override, `.env.example` | Package JS, picker launch/health and port configuration, preserve default Streamlit. |
| `tests/unit`, `tests/integration`, `tests/browser` | State/projection tests, NiceGUI user tests, browser acceptance recipe and fixtures. |
| README, architecture, operations, guide-selections, examples | Launch, draft lifetime, download contents, shared saves, scaffold/reimport flow, verification instructions. |

The exact file split may shrink if no helper merits its own module. Do not refactor existing
Streamlit pages or unrelated CLI contracts to fit this structure. Check the installed NiceGUI and
bundled ECharts/AG Grid APIs rather than assuming latest upstream examples match the pinned image.

Expose `crispr-drawer-picker` as a separate console entrypoint, default host `127.0.0.1`, port 8502;
use explicit container host `0.0.0.0`, disable reload/browser launch, and one process. Keep the
default Docker command and Compose `app` service on Streamlit. Add `compose.picker.yaml` as a
command/entrypoint/health override for that same service, using container port 8501 and existing
`CRISPR_DRAWER_PORT=8502` host mapping. The override bypasses the current genome-cleanup entrypoint
and directly launches the picker. Use a small `/healthz` endpoint for its healthcheck.

For simultaneous acceptance, run the picker as a separately named container from the same image
beside the unchanged Streamlit Compose service, sharing explicitly selected storage mounts and
binding host 8502 to loopback. Document this exact recipe; do not introduce a process supervisor or
permanent second Compose service. Mount results/genomes read-only for that picker container,
selections/scratch writable, and retain nonroot UID, read-only root filesystem, dropped capabilities,
tmpfs, and no-new-privileges. Verify the Compose override and simultaneous recipe both start with
these policies; use appropriate read-only mounts in the override too. Existing Compose volume/bind
configuration and three-root CLI compatibility remain supported. Do not create new empty volume
sets accidentally when demonstrating the existing results.

## Ordered implementation and acceptance

1. **Browser feasibility gate.** Build the pinned image with a minimal target track, using a fresh
   validated copy of the real Phase 0 TTTN result. Prove custom `:renderItem`, visible base lettering,
   click identity on body/PAM, both strands, zoom/pan, and a partial selection update that leaves
   viewport intact. Include the one-base-offset group in `CGL_RS03670` (historically starts
   5731–5734; derive IDs from the fresh loader). Capture screenshots, console, actual clicks and
   chart update/payload observations. No fabricated passing interaction from Python-only tests.
   If NiceGUI custom-series behavior prevents this, try the brief's small custom JavaScript element
   fallback and document it. Stop for review if that would require a framework/build-system change.
2. **State and layout.** Implement controller, record discovery, annotation projection, target/tray
   flow and linked table. Tests cover lane determinism/nonoverlap/touching bounds and both strands,
   annotation conversion/labels, NA versus zero, stale events, individual cap rejection, removal,
   count decrease rejection, preserved hidden picks, and independent targets/drafts.
3. **Persistence and exports.** NiceGUI user tests cover open/bad result, failed/empty targets,
   warnings, source mismatch, save/reopen/save-as-new, save conflict preserving draft, invalid uploads,
   and exact long/wide/construct export calls. Check the total-base budget on saved and imported
   assembly sources, including boundary acceptance and rejection before invoking the assembler.
   Browser tests cover real downloads and reload; do not
   pretend the user fixture executes ECharts or proves JavaScript behavior.
4. **Full real-data browser acceptance.** Open a real multi-target bundle; select both strands by
   canvas click, distinguish the near-identical group via zoom and table, sort/filter, remove/re-add,
   hit the cap without changing the selection, then add to another target. Switch targets and verify
   the tray. Reload before saving and confirm the unsaved draft survives. Save, reload, reopen and
   download each selected-table layout; verify exact IDs, original source order and provenance.
   With two complete targets and two compatible scaffolds, verify four constructs and hand-computed
   spacer/fragment sequences. Reimport both table layouts with new scaffolds while source results
   are unavailable in the assembly view. Cover both end-slot choices and a single-fragment case.
5. **Failure/concurrency and operational acceptance.** Two tabs save the same record: the loser
   retains its draft and can save as new. Refresh or late load cannot cross result identity. A slow
   save paused before completion, followed by same-tab reload and a new pick, must not replace that
   new draft or clear its dirty flag when the old save completes. Assert selected IDs, dirty state,
   and saved checksum remain those of the new controller, then verify the resulting stale-record
   conflict and save-as-new recovery. Include a late result-load completion from the old page.
   A slow
   mocked load/export in one browser leaves another interactive. Test rejected malicious text,
   symlink/path inputs, upload sizes and corrupt sources without executing markup or changing input
   hashes. Save an empty selection; incomplete targets allow table export but block constructs.
   Restart the app and reopen a durable record. Check Streamlit navigation still works alongside it,
   picker health, default UID, volume/bind startup, no immutable writes, and no public port binding.
6. **Review candidate.** Run relevant full pytest, Ruff, strict mypy, dependency consistency and
   packaged-JS checks in the final image; run browser acceptance on that image. Record bounded
   performance on the real fixture and a synthetic dense fixture (thousands of guides), including
   target load time, selection round-trip, frame responsiveness and message sizes. Initial acceptance
   target: under 250 ms median local toggle round-trip and no full guide/sequence payload on toggles;
   report hardware/browser and investigate failures rather than weakening identity/validation.
   Ask the independent reviewer to inspect connected code and exact fresh evidence, fix findings,
   then obtain closure before committing implementation.

Store each run under `~/qbk-code/tmp` with `RUN.txt` first, commit/dirty state, source hashes, exact
commands, image identity, logs, screenshots, downloads, and input hashes before/after. Preserve a
durable browser/fixture reproduction recipe in the repository. Historical Phase 0 and Phase 1 logs
are context, not test evidence for this phase. Revalidate available fixture files; if missing after
migration, report that and recover the fixture before claiming real-data acceptance. No scientific
engine/scorer changes or tolerance loosening; the two established legacy precision failures stay
explicitly separated from new failures.

## Reference and review record

Local NiceGUI 3.18.0 reference inspected: `~/qbk-code/ag-api-ref/nicegui/INDEX.md` and pages
`echart.md`, `aggrid.md`, `storage.md`, `run.md`, `download.md`. Official source pages:
[ECharts](https://nicegui.io/documentation/echart),
[AG Grid](https://nicegui.io/documentation/aggrid),
[storage](https://nicegui.io/documentation/storage).
The web fetcher could not render those live markdown responses during planning; implementation
had to verify the actual pinned package APIs in its image. Browser feasibility and implementation
verification are now complete; see the completion record below.

Initial independent review: gpt-6.1-sol xhigh fast, Ponytail FULL, returned two findings: a
controller-local guard did not cover saves finishing after page reload, and upload limits did not
bound assembled output expansion. The changes above add tab-wide ownership and a pre-assembly
base budget, with explicit regression acceptance. The same reviewer closed both findings and
returned **ready for Phase 2 implementation** on 2026-10-23. No open plan findings or additional
product rulings remain. This is plan approval, not verification of an implementation.
Full initial report:
`/home/qbk/qbk-code/tmp/crispr-phase2-plan-20261023T014607Z/SOL-REVIEW.md`.
Full closure report:
`/home/qbk/qbk-code/tmp/crispr-phase2-plan-20261023T014607Z/closure/SOL-CLOSURE-REVIEW.md`.
Reviewed plan snapshot SHA-256:
`fa767ebcbc27f3a6dc720cb86ea45b91d0a461fc6b1d1505bba4c820f2d3136c`.
Only status/review-record text changed after that snapshot; implementation requirements are unchanged.

## Implementation completion — 2026-10-23

Implemented by gpt-6.1-sol xhigh fast (Ponytail FULL), agent
`e9af19ef-3f09-422d-9656-a8874096c77a`, on base
`777fbf54b83fbd7341cfeceb5fb09a6d93345a00`. Independent implementation reviewer:
gpt-6-astra xhigh, agent `5c59f426-1638-4180-ab7a-e810e0be0186`.
The reviewed implementation contains 35 changed/new paths; subsequent coordinator changes only
update completion records in this plan and BRIEF.md.

The picker includes the canvas track, linked Community table, target/tray state, guarded named
saves, tab reload ownership, original/long/wide ZIP exports, and bounded saved/imported scaffold
assembly. The browser feasibility gate passed without a framework change. Streamlit and CLI
remain available; Phase 3 workflows remain deferred. See `docs/guide-picker.md` for launch and
durable verification recipes. Picker-owned scratch uses a 24-hour creation lease with startup
and hourly expiry; the reviewer found no separate lifecycle blocker.

The initial code review found two issues: busy scaffold controls could display end slots that
disagreed with exports, and imported-table assembly lacked its ordered spacer preview. Both were
fixed and independently closed. Busy/late edits now restore authoritative controls; the read-only
preview shows target, ordinal, canonical ID and spacer in validated order. The same browser
regression fails the original image and passes the corrected one. The reviewer independently
recomputed corrected downloads and verified displayed ordering and provenance.

Exact evidence:

- Initial implementation handoff and broad acceptance:
  `/home/qbk/qbk-code/tmp/crispr-phase2-verification-20261023T023642Z/final-corrected/latest-runtime/HANDOFF.md`
- Initial independent review:
  `/home/qbk/qbk-code/tmp/crispr-phase2-code-review-20261023T032400Z/ASTRA-REVIEW.md`
- Definitive correction handoff, exact logs/images/download paths and evidence index:
  `/home/qbk/qbk-code/tmp/crispr-phase2-review-fixes-20261023T033740Z/HANDOFF.md`
- Final source manifest:
  `/home/qbk/qbk-code/tmp/crispr-phase2-review-fixes-20261023T033740Z/final-source-v2-hashes.json`
  SHA-256 `ae7b5343898fc8bdb0e324c2ea38487c159a34ef46dcdc87d047997525d9176e`.
- Independent closure verdict, **Ship Phase 2**:
  `/home/qbk/qbk-code/tmp/crispr-phase2-code-review-20261023T032400Z/closure/ASTRA-CLOSURE-REVIEW.md`

Corrected runtime image:
`sha256:11ba59b020103fe7743b780a1153124d5c2b2d82e58337da25fbdb3efa6d7482`.
Final test image:
`sha256:81268e6c69468baf26d50a68702f8b750ca9cf1396e25d3871567de4e566a9a9`.
The corrected application passed 205 tests, with one opt-in live NCBI skip and one host-UID
deselection covered by a separate default-UID pass. That full suite used test image
`sha256:0a81e9daca97426720c3e37599e95f9f6ca3374e75ef93c47076033e6bfea0e2`;
the final snapshot adds only a two-line browser synchronization wait, with identical application
and Python test bytes. The final test image passed 24 affected tests, Ruff, strict mypy and source
checks; corrected runtime browser tests and independent download/provenance comparisons passed.

The initial implementation's broad browser, Compose, Streamlit, geometry and performance evidence
retains its original image scope and was not rerun for the narrow page fixes. The closure reviewer
checked retained artifacts and identities rather than rerunning pytest/browser tests. Legacy KIM
precision checks and live NCBI were not rerun. All 428 source hashes and 56 indexed evidence hashes
matched at closure. No implementation requirement changed in these completion-only doc updates.
