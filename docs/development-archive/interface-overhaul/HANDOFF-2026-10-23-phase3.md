# Handoff: plan Phase 3 of the interface overhaul

Written 2026-10-23 by gpt-6-astra. This is a saved briefing for a fresh session, not a launch
instruction for a new subagent. No Phase 3 implementation has begun.

## Start here

Read `BRIEF.md` first, then this file. Plan Phase 3: port guide search submission, Homarm and
genome management into NiceGUI, using the existing library. Inventory the current Streamlit
workflows and prepare `PHASE-3-PLAN.md` for independent review before implementation.
Each phase requires its own plan and review. Do not retire Streamlit yet: that is Phase 4,
after functional parity. The detailed Phase 3 plan does not exist yet.

**Latest design direction, verbatim:** “the new nicegui site should try to match the design of
the streamlit one.” This is also decision D17 in the governing brief. Inspect the running
Streamlit site, not only its Python source. Use its navigation, page organization, form groups,
labels and visual hierarchy as the starting point. Adapt the interaction mechanics to NiceGUI;
the user has not requested a separate visual redesign or pixel-perfect reproduction.

The user deliberately wanted this session to finish the picker fixes before handing Phase 3
to a fresh session. Do not spend the new session recreating completed Phases 0–2.

## Repository and ownership

- Checkout: `/home/qbk/qbk-code/crispr-drawer`, branch `interface-overhaul`.
- Latest application commit: **`e11cc26971fc5a2e5284468c67a4ac332afc4ded`**, pushed.
  This handoff and D17 are a subsequent documentation-only change; check actual HEAD on arrival.
- At handoff, the original interface-overhaul pull request targeting `main` was open.
  It covered Phases 0–2 and the follow-up fixes.
- The checkout was clean at the start of this handoff. Implementer and reviewers have stopped
  writing. Check current Paseo status and establish one writer before editing; do not infer
  ownership from stale agent labels.
- No force-push, main push, branch deletion or merge is authorized by this handoff.
- The original approval covered the overhaul branch and opening that pull request. Keep
  model names in commit message bodies. Preserve tracked and untracked changes by others.

Recent commits:

| Commit | Change |
|---|---|
| `34c3acf` | Phase 1 library contracts C1–C6 |
| `777fbf5` | Reviewed Phase 2 plan |
| `a0be529` | Reviewed Phase 2 NiceGUI picker |
| `c518029` | Remove stale sequence lettering after zoom-out/reset/resize |
| `b6ebd4d` | Display source-rank labels inside guide features when they fit |
| `e11cc26` | Minimal picker reads and initial saved-selection highlight correction |

## What works now

Phase 1 provides completed-result models, canonical guide IDs, both-strand geometry, named saved
selections, original/long/wide selection exports and multi-scaffold construct assembly. Phase 2
provides a NiceGUI picker for existing completed results: linked canvas track/table/tray,
per-target limits, tab drafts, guarded shared saves, downloads and source-free table reassembly.

NiceGUI is pinned at 3.18.0. The track uses ECharts custom canvas renderers; the table uses AG Grid
Community. The browser feasibility gate passed. Preserve partial selection updates and viewport
state instead of replacing the whole track on each pick.

The NiceGUI interface currently has **no guide-submission, Homarm or genome-management pages**.
Those remain in Streamlit. The user initially expected the full interface when launching the
picker; make the Phase 3 navigation and deployment transition clear.

Settled contracts, not questions to reopen:

- One common positive limit applies separately to each target. Partial/empty selections may be
  saved or exported as tables. Constructs require the exact configured count for each included target.
- One target per construct. Apply the same selected guides to each requested compatible scaffold.
- Named records, checksum-based concurrent save protection, persistent lock and atomic replacement.
  Selections live in a fourth root, separate from immutable results. Its default is resolved lazily
  to preserve existing three-root configuration compatibility.
- Guide IDs are result-scoped `target/rank`; coordinates are zero-based, half-open. Source rank is
  not row index, lane number or click order. Export uses source order, independent of UI sorting.
- PAM/spacer semantics come from supported engine paths; cut coordinates remain explicitly
  unavailable. Missing scores stay unavailable, not zero; scores are not probabilities.
- No automatic guide selection, box-select or minimum-spacing enforcement. Ordinary row clicks
  do not select; the Selected checkbox does. Locate changes the view without changing selection.
- N scaffold fragments give N−1 internal slots; independent leading/trailing slots default off.
  A single nonempty fragment is valid. Multiple scaffolds and source-free long/wide imports work.
- Imported tables carry unverified source claims; they never become verified saved result records.
- UI assembly has a 10,000,000-base expansion budget before materializing output. Upload limits
  are 20 MB/table, 2 MB/scaffold and ten scaffolds/20 MB total. Keep existing limits and provenance.
- Tab-wide ownership guards prevent older page handlers from overwriting newer drafts after reload.
  Saved-record revision checks remain separate from UI generation/ownership checks.

The old “Open questions” section in BRIEF still contains historical selection-schema questions:
named records and Phase 1 table/scaffold details were resolved by `PHASE-1-PLAN.md` and implementation.
Also, its original “three storage roots” wording predates the fourth selections root. Use current
contracts/configuration rather than resurrecting either ambiguity. Direct selected-guide input to
later tools remains a separate unresolved product question; do not silently expand Phase 3 scope.

## Live-test fixes and remaining reports

1. **Zoom lettering — fixed, `c518029`.** The chart range reset correctly, but an empty custom
   group retained its old letters. Return no element below 12 px/base. Browser regression covers
   zoom/reset/wheel/pan/resize and retained selection. Rank-label tests extend this coverage.
2. **Source ranks — implemented, `b6ebd4d`.** Numbers are drawn beside strand arrows when they
   fit inside the clipped guide feature; tooltips always include rank. Exact rank-label click
   identity and near-identical guides on separate lanes were verified in Chromium.
3. **Intermittent checkbox highlight — unresolved and explicitly user-deferred.** User says the
   guide is already visible when its Selected checkbox sometimes fails to highlight the track.
   Twenty-four browser consistency observations passed on both original and modified code.
   Do not dismiss this as an offscreen selection or claim it fixed. User will report recurrence.
4. **Slow old-job opening — implemented, `e11cc26`; deployment timing pending.** User reported
   more than ten seconds for a 20-target job on a network share. They explicitly prioritized speed
   and asked not to spend effort benchmarking; they will measure the improvement themselves.
5. **Initial saved highlights — fixed with fast-open work.** A browser test proved restore/reopen
   could retain the correct record/draft/table but lose the initial chart overlay, even after a
   30-second wait. Saved picks now enter initial chart options before widget creation; subsequent
   updates remain partial. This is not proven to explain report 3.

### Preserve the minimal-read policy (D16)

Publication already performs the full inventory/hash/JBrowse/ZIP audit. Repeating it during
browsing caused unnecessary network reads. The user explicitly superseded the old plan's runtime
full-audit requirement:

- Picker discovery uses `scan_completed_guide_results`: metadata-only, guide-only; Homarm payloads
  are ignored. Bad entries are reported individually. A listed job may still fail on opening.
- `load_guide_result` reads only `run_metadata.json`, `targets.fasta`, `guides.tsv`, `warnings.tsv`
  and declared optional `annotation.gff3`. It checks schemas, identity, consumed-file integrity,
  safe paths and semantic geometry. Hashes use bytes already read; parsers reuse those bytes.
- Parsed annotation stays in `CompletedGuideResult` and is reused during target navigation.
- Save/restore/reopen/export use that normal loader. Saved-record concurrency and exact source
  metadata bindings remain. No cache, background validator or new service was introduced.
- `validate_guide_result_tree` and its publication calls remain unchanged for full audit. Corrupt
  unused raw/JBrowse/ZIP payloads are intentionally not detected by normal picker browsing.
- Streamlit's existing general `scan_completed_results` still fully audits results. Do not copy
  that heavy scanner into the new NiceGUI workflow as part of Phase 3 without addressing D16.

Tests directly assert the allowed file-read set and absence of audits/tree walks. There is no
measured network-share speedup claim. The historical ~0.63-second browser figure was a different
fixture/image and included opening plus target navigation; it does not characterize this deployment.

## Files to inspect for Phase 3

- `streamlit_app/Home.py`, `streamlit_app/pages/1_Genomes.py`, `2_Guide_Design.py`, `3_Homarm.py`,
  `4_Completed_Results.py`: existing navigation and page entrypoints.
- `streamlit_app/ui_pages.py`: existing forms, uploads, workflow calls, progress/status and downloads;
  renderers `render_genomes`, `render_guides`, `render_homarm`, `render_results`.
- `src/crispr_drawer/genomes.py`, `guides.py`, `guide_exports.py`, `homarm.py`, `cli.py`, `config.py`:
  existing domain/workflow/config contracts. NiceGUI should be a thin adapter, not duplicate them.
- `picker_app.py`, `picker.py`, `picker_io.py`, `picker_track.js`: current NiceGUI app/controller/I/O/
  chart, including state isolation, async boundaries, scratch leases and linked selection.
- `guide_results.py`, `selections.py`, `selection_exports.py`, `constructs.py`, `gff.py`, `ui.py`:
  minimal result reads, persistence, export/assembly, annotation and discovery helpers.
- `docs/guide-picker.md`, `guide-selections.md`, `guide-results.md`, `homarm-results.md`,
  `genome-registry.md`, `operations.md`, `architecture.md`, plus `README.md` and `PROJECT_BRIEF.md`.
- `Dockerfile`, `compose.yaml`, `compose.picker.yaml`, `.env.example`, runtime/dev locks.
- `tests/browser/` contains retained runnable acceptance, race, rank/zoom, checkbox and open/save
  recipes. `tests/unit/test_fast_guide_results.py` proves the minimal I/O boundary.

Phase 3's plan should cover workflow parity, how new completed searches enter the picker, session
state/progress/error handling, bounded uploads, writable roots, deployment and browser acceptance.
The current picker override makes genomes/results read-only and bypasses genome startup cleanup;
search/genome publication needs an intentional configuration change. Preserve nonroot execution,
loopback defaults, capabilities restrictions and the one-image/one-service intended deployment.
Keep inline synchronous workflow execution; no queue, database, scheduler, authentication system,
React/npm frontend, engine/scorer changes or SLS integration. Retire Streamlit only at Phase 4 parity.

## Current launch and updating for user tests

`docker compose up` defaults to Streamlit. `compose.picker.yaml` changes the same `app` service
to the picker; it does not add a second service. Keep existing `.env`, mounts and project name.
For the user's temporary simultaneous testing setup:

```bash
CRISPR_DRAWER_PORT=8501 docker compose -f compose.yaml up -d --build app
docker compose -f compose.yaml -f compose.picker.yaml run \
  -d --no-deps --name crispr-guide-picker \
  -p 127.0.0.1:8502:8501 app
```

Streamlit is on 8501, picker on 8502; remote use needs both ports forwarded. Include any user
override files before `compose.picker.yaml`; explicit file lists bypass automatic overrides.
After pulling a change, build the image, save drafts, stop/remove only the named picker container,
and run the second command again. Restarting an old container does not adopt a rebuilt image.
Never delete volumes. Do not interrupt the user's running deployment during agent verification.

## Exact verification references

These are historical artifacts tied to their RUN files/source manifests, not fresh evidence for
an arbitrary later HEAD. Paths may be absent after migration or sweeping; check existence and
regenerate from repository recipes if necessary. Do not search indiscriminately outside this home.

**Latest fast-open change, based on `b6ebd4d` with final dirty source matching `e11cc26`:**

- `/home/qbk/qbk-code/tmp/crispr-fast-open-20261023T111231Z/final/HANDOFF.md`
- `/home/qbk/qbk-code/tmp/crispr-fast-open-20261023T111231Z/final/VERIFICATION.md`
- `/home/qbk/qbk-code/tmp/crispr-fast-open-20261023T111231Z/final/RUN.txt`
- `/home/qbk/qbk-code/tmp/crispr-fast-open-20261023T111231Z/final/source-v3-hashes.json`
  SHA-256 `bbf0d39ab64db711031f8510d9fd435876f055c3bad3a32b7b39d4aac88c8d97` (432 files).
- `/home/qbk/qbk-code/tmp/crispr-fast-open-20261023T111231Z/final/FINAL.patch`
- `/home/qbk/qbk-code/tmp/crispr-fast-open-20261023T111231Z/corrected-pytest.log`
- `/home/qbk/qbk-code/tmp/crispr-fast-open-20261023T111231Z/final/browser-v3/open-save.json`
- `/home/qbk/qbk-code/tmp/crispr-fast-open-20261023T111231Z/final/browser-v3/open-save.png`

Runtime image: `sha256:de4a7e7a3d7cfe2ca304a1b8092013f85f2f7964bcf4c3ca7c3364b353ab455f`.
Test image: `sha256:dc3bc59efe70db4c98db47917e03891933e01afb0cc6196f62d7d2c93dbadf7c`.
First fast-read snapshot passed 226 tests, one opt-in NCBI skip and one host-UID deselection.
After the initial-chart correction, final image passed 46 affected tests, separate default-UID,
Ruff, strict mypy, source/pin checks and real-browser open/pick/save/reload/reopen. The full suite
was not rerun after that UI-only correction. Coordinator checked all 432 source hashes, dirty
inventory and unchanged publication/record/export code before committing. No new network benchmark.

**Earlier completed evidence:**

- Rank labels and deferred-checkbox investigation:
  `/home/qbk/qbk-code/tmp/crispr-picker-selection-ranks-20261023T041620Z/final/HANDOFF.md`
  (24 focused tests plus final real-browser rank/zoom; selection probes passed on earlier snapshots).
- Zoom fix:
  `/home/qbk/qbk-code/tmp/crispr-picker-zoom-20261023T041000Z/final/VERIFICATION.md`
  and `/home/qbk/qbk-code/tmp/crispr-picker-zoom-20261023T041000Z/final/zoom.json`.
- Phase 2 complete implementation and original broad acceptance:
  `/home/qbk/qbk-code/tmp/crispr-phase2-verification-20261023T023642Z/final-corrected/latest-runtime/HANDOFF.md`.
- Phase 2 corrected busy scaffold controls and imported-order preview:
  `/home/qbk/qbk-code/tmp/crispr-phase2-review-fixes-20261023T033740Z/HANDOFF.md`.
- Independent Astra Phase 2 closure, **Ship Phase 2**:
  `/home/qbk/qbk-code/tmp/crispr-phase2-code-review-20261023T032400Z/closure/ASTRA-CLOSURE-REVIEW.md`.
- Phase 1 corrected clock-regression save and oversized integer handling:
  `/home/qbk/qbk-code/tmp/crispr-phase1-review-fixes-20261023T010146Z/HANDOFF.txt`.
- Phase 0 real C. glutamicum fixtures and recovery information:
  `docs/interface-overhaul/HANDOFF-2026-10-22-astra.md`, especially sections 4–5.

The Phase 1/2 independent reviews were completed before the later live-test patches. Those patches
were checked by the coordinator with worker tests/evidence; do not describe them as new independent
Astra subagent reviews. Legacy KIM precision tests have two established failures reproduced on both
unchanged Phase 1 base and implementation; no tolerances, engine or scoring files were changed.

## Paseo agents and working rules

Use current Paseo tools/skills, not legacy agmsg/Omnigent. IDs are references, not proof of live
availability or current ownership; verify before resuming any agent.

| Role | Agent ID | Last configuration/status |
|---|---|---|
| Outgoing coordinator | `46873462-2d99-4401-9c79-9337011fcbfa` | Astra high fast; writing this handoff |
| Implementer | `e9af19ef-3f09-422d-9656-a8874096c77a` | Sol 6.1 xhigh fast; idle, writes returned |
| Independent implementation reviewer | `5c59f426-1638-4180-ab7a-e810e0be0186` | Astra xhigh; idle/read-only |
| Plan reviewer | `5553e6b2-c857-457d-a9cf-650f2d2f4fd3` | Sol 6.1 xhigh fast; idle/read-only |
| Blocked Opus reviewer | `58f5b69e-3c54-42e1-a05d-7b385ccae3f8` | Opus 5.5 high; provider `[bio]` block, no review |

User had requested Opus 5.5 high review, with a fresh Astra xhigh fallback if blocked; the block
occurred and Astra reviewed Phase 1/2. Sol reviewed plans with Ponytail FULL. Use configured profiles
when creating fresh agents. Keep reviews read-only and independent; one implementation writer per
checkout, no worker commits/pushes unless expressly assigned. Old titles/labels can be misleading.

Follow current AGENTS.md and installed skills. Docker verification is preferred; no host package
installs or precious-volume mutation. Evidence goes under `~/qbk-code/tmp` with RUN.txt written
first (commit, dirty state, start time, purpose), never host `/tmp`. Use a short scratch directory
under that root for Chromium's Unix socket paths. Preserve fresh artifacts and stopped test
containers. Exact artifact paths belong in every handoff; historical outputs are not current proof.
Review status/diff/log and reread project-memory documents immediately before targeted edits.

Last quota check: 2026-10-23T11:11:00Z, Codex ordinary usage allowed, 46% weekly used/54% remaining.
This is historical, not a guarantee for the new session. Check once before substantial new agent
work; do not rely on extra/overage usage without authorization.

## First deliverable for the new session

Produce a reviewable Phase 3 plan grounded in the running Streamlit design and the shared library,
with concrete acceptance cases for the remaining workflows and the path from a new search to the
picker. Preserve D16's fast reads and all existing selection/export contracts. Obtain independent
plan review before implementation. Await user deployment feedback on `e11cc26`; no speed number
or resolution of the deferred visible-guide highlight report is established yet.
