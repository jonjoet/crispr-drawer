# Handoff: Phase 4 — retire Streamlit

Written 2026-10-24 by gpt-6-astra. This is a saved briefing for a fresh session, not an
instruction to launch an agent. Phase 4 implementation has not started.

## Start here

Read `BRIEF.md`, this handoff, then the implementation closure in `PHASE-3-PLAN.md`.
Prepare a focused `PHASE-4-PLAN.md` and obtain independent plan review before implementation,
as required by the governing brief. Phases 0–3 are complete; do not repeat their implementation.

Phase 4 retires Streamlit now that the full NiceGUI site has workflow parity. Make plain
`docker compose up -d --build` launch the unified site. Update the README, project brief,
architecture/operations documentation and browser/container tests in the same change.
Search and picking must remain in one service/container.

Latest user feedback: **"the new design is much better."** Preserve that design; this is not a
request for another visual overhaul. The user also confirmed **"the smb fix works"** on
2026-10-24 after the merge described below. That is deployment feedback, not a new host benchmark.

## Repository, authorization and ownership

- Checkout: `/home/qbk/qbk-code/crispr-drawer`; branch `interface-overhaul`.
- Application HEAD examined: **`34139ec37bc91fd0a823c6e8da6cc71450b25878`**, pushed.
  This handoff is a subsequent documentation-only commit; check actual HEAD on arrival.
- At handoff, the original interface-overhaul pull request targeting `main` was open.
  The user chose to keep the unified interface work on that branch.
- `origin/main` at handoff is `a849a256807c0534e740538f10998260317248d1`, now merged into
  this branch. Local `main` is stale; do not use it as the current integration baseline.
- The tree was clean before these handoff docs. Only the coordinator was running. Check current
  Paseo status before editing and establish one writer; old labels are not current ownership.
- That session authorized commits and pushes to the feature branch only. Merging, deploying,
  deleting volumes or branches, force-pushing and rewriting published history were excluded.
- This request is for a handoff. It does not bypass Phase 4 planning/review or start implementation.

## What is already implemented

One NiceGUI app provides Home, Genomes, Guide Design, Guide Picker, Homarm and Completed Results:
`/`, `/genomes`, `/guides`, `/picker`, `/homarm`, `/results`. Entry point: `crispr-drawer-ui`.
The picker-only `crispr-drawer-picker` entrypoint still serves its picker at `/` for compatibility.

The shared sidebar and workflow forms follow the familiar Streamlit organization. The picker
has Pick guides, Review & export and Build constructs views, with a single scaffold editor and
explicit saved-selection/imported-table source choice. Its compact sticky toolbar leaves the
full initial 330 px track visible at 1440/1024/768 widths. Chart identity, zoom, draft state and
scaffold inputs survive local tab switches. Sidebar navigation preserves unsaved picker drafts.

Submission uses the existing synchronous library workflows in worker threads, with polling for
progress, duplicate-submission protection and tab-bound operation records. Uploads have counted
HTTP bounds before multipart parsing, request-specific reservations, bounded snapshots and
worker-owned leases. A replacement upload invalidates the old snapshot when transfer starts;
submission stays blocked through snapshot completion and asynchronous result rendering.
Python's private upload spool lives on scratch without changing subprocess `TMPDIR`.

Keep these settled contracts:

- No scoring/engine/profile changes, new queue, database, authentication, frontend framework,
  automated selection, box-select or spacing enforcement.
- Guide IDs are result-scoped target/rank; coordinates are zero-based half-open in the picker.
  Missing scores remain unavailable. Source order, not click order, determines selected exports.
- A common positive cap applies separately to each target. Partial selections may be saved or
  exported; constructs require the exact cap per included target and one target per construct.
- Named records retain checksum-based concurrency protection, atomic save and separate selections
  storage. Do not confuse saved-record revision guards with tab/page ownership guards.
- Scaffold/import contracts and budgets remain unchanged. Imported tables are unverified source
  claims; they do not become verified saved results. One editor handles the chosen build source.
- D16 remains mandatory: discovery reads metadata; normal open/restore/save/export reads only
  consumed files. Whole-tree/archive audits run at publication or explicit Validate and download
  ZIP. No background audit or network-share benchmark project.
- Full-site and picker-only result links are one-shot, processed after draft restoration, and
  preserve the correct pathname when removing the query. Dirty drafts require replacement consent.
- Retain nonroot execution, read-only container root, dropped capabilities, loopback binding,
  four storage mounts, startup cleanup, and exact downloaded sequence/provenance contracts.
- Only one writable interface may own a genomes/results pair: startup cleanup removes staging.
  Concurrent writable test previews need isolated scratch, genomes, results and selections.

## Follow-up fixes after Phase 3 review

### Circular GFF — `6516236acb248372824e23e9bb7d1782d6be2e00`

User reported `GFF3 line 6950 coordinates fall outside NZ_JCCDTC010000002.1` while onboarding
**GCF_060345015.1**. The downloaded plasmid is 202399 bp and explicitly has `Is_circular=true`;
the pseudogene at 201782..202417 crosses the origin by 18 bp. The old validator reproduced the
exact failure.

`gff.py` now accepts origin-spanning coordinates for explicitly circular sequence records or a
whole-sequence GFF landmark declaring circularity. Start must lie within the reference; a feature
may span at most one circumference. Linear/undeclared sequences retain strict bounds. Landmark
order is irrelevant. Original GFF bytes and feature counts are preserved. `picker.py` draws both
fragments on the same reserved lane and labels the origin crossing. Do not split stored feature
rows or change the result metadata count. Registry topology metadata/Homarm semantics were not
changed by this fix.

235 unit tests, Ruff and strict mypy passed. Real NCBI accession onboarding of this exact assembly
published a ready genome, six Bowtie indexes and the byte-identical GFF; 6940 features include two
wrapped features. Browser suites and independent reviewers were not rerun for this follow-up.

### SMB read-back retry — merge `34139ec37bc91fd0a823c6e8da6cc71450b25878`

User then reported `guide result artifact mismatch: README.html` and identified an existing
share-drive retry fix on another branch. Fetched `origin/main`; its only missing commit was
**`a849a256807c0534e740538f10998260317248d1`**, "retry publication validation for SMB read-back lag".
Merged it without conflicts, preserving its publication implementation/tests exactly.

After copying to staging, `publish_tree` retries full validation on `CrisprDrawerError` or
`OSError`, with delays 0.5, 1, 2, 4, 8 and 15 seconds (30.5 seconds total), then a final attempt.
Persistent corruption still fails, staging is cleaned, and invalid data is never published.
This is a staging-read retry, not an automatic rerun of a scientific workflow or a bypass of
integrity checks. Preserve it during Phase 4.

35 publication/genome/guide-export/Homarm unit tests and Ruff passed at the merge. No real SMB
mount was used by the coordinator. **The user subsequently confirmed that the SMB fix works.**

## Phase 4 planning scope and acceptance

Inventory the remaining Streamlit references and decide the smallest coherent retirement change:

1. Switch the Docker runtime command to `crispr-drawer-ui` and default health check to `/healthz`.
   Ensure default Compose has the full-site storage environment, particularly writable NiceGUI
   storage on scratch. Do not accidentally drop it when folding in `compose.nicegui.yaml`.
2. Remove the Streamlit application/dependency and genuinely orphaned dependency pins. Inspect
   actual consumers before removing transitive packages. Keep NiceGUI 3.18 and scientific/runtime
   pins stable; no incidental framework or legacy engine upgrade.
3. Decide compatibility for the already documented `compose.nicegui.yaml` command. Prefer keeping
   a harmless compatible override if inexpensive. Do not silently remove the separate picker-only
   entrypoint/override; assess its documented compatibility contract in the plan.
4. Update all user-facing launch instructions, project/architecture descriptions and tests that
   assume Streamlit or `/_stcore/health`. Replace needed workflow coverage before deleting old
   tests. Preserve historical handoffs as history, rather than rewriting all past references.
5. Prove plain Compose builds/starts one healthy NiceGUI service at a configurable port, with
   existing mounts and security controls preserved. Test the standalone image command too.
6. Exercise the new default's complete path: genome readiness → guide search → result → picker →
   save/reload → selected export/constructs, plus Homarm and mixed Completed Results. Reuse the
   existing browser recipes and relevant library/container tests; do not weaken assertions to
   accommodate a packaging change.
7. Verify existing published results and saved selections still open after container replacement;
   use copied fixtures and record durable hashes. No migration, re-search or second container
   should be required. Include circular-GFF and SMB retry regression coverage.
8. Obtain independent implementation review and coordinator intent/deployment check against the
   accepted Phase 4 plan. Report exact commit/evidence scopes and any checks not run.

This is a planning checklist, not an already reviewed Phase 4 implementation plan.

Files to start with:

- `Dockerfile`, `compose.yaml`, `compose.nicegui.yaml`, `compose.picker.yaml`, `.env.example`,
  `scripts/container-entrypoint.sh`, `pyproject.toml`, `requirements-runtime.txt`, `requirements-dev.txt`.
- `src/crispr_drawer/web_app.py`, `web_shell.py`, `web_pages.py`, `web_io.py`, `picker_app.py`,
  `ui.py`, `publication.py`, `gff.py`; preserve library boundaries and ownership/lease behavior.
- `streamlit_app/`, `tests/container/test_runtime.py`, `compose_contract.py`, `security_smoke.py`,
  `picker_security_smoke.py`; `tests/browser/streamlit_*` and the current NiceGUI browser recipes.
- `README.md`, `PROJECT_BRIEF.md`, `docs/architecture.md`, `docs/operations.md`, `docs/guide-picker.md`,
  `docs/genome-registry.md`. Use `rg` to find additional active references before removal.

## Current user launch; desired Phase 4 outcome

At this handoff, plain Compose still starts Streamlit. Port **8501 is taken** in the user's
environment; we provided 8601, configurable through `CRISPR_DRAWER_PORT` or `.env`:

```bash
CRISPR_DRAWER_PORT=8601 docker compose -f compose.yaml -f compose.nicegui.yaml up -d --build app
```

Phase 4 should make this sufficient:

```bash
CRISPR_DRAWER_PORT=8601 docker compose up -d --build
```

Preserve the user's Compose project name, `.env`, deployment overrides and volume mounts.
Explicit `-f` lists bypass automatic override discovery. Do not stop their running app or touch
their volumes during agent verification. Rebuild/recreate adopts code; merely restarting an old
container does not. No `down -v`.

## Reviews, evidence and limits

Phase 3 was implemented by Sol 6.1 xhigh fast. Original plan reviewers Opus 5.5 high and Sol 6.1
xhigh fast independently reviewed code, required fixes, and cleared `90fe378`; both cleared the
compact-layout delta `96f641e`. Coordinator fresh visual/state/single-service checks also passed
at `96f641e`. **No Opus provider restriction occurred in Phase 3.** Earlier Phase 1/2 safeguard
failures are historical; do not try to evade a provider restriction if one occurs in a new task.

Historical checks, not cumulative counts or assertions about every later HEAD:

| Snapshot | Evidence scope |
|---|---|
| `0a2ff77` | 249 passing tests, one opt-in NCBI skip; broad workflow/engine/browser/restart checks |
| `90fe378` | 240 tests; nine affected browser recipes; upload/lifecycle/compatibility corrections |
| `96f641e` | 48 focused tests, five layout/picker browser recipes; independent closure and fresh coordinator check |
| `6516236` | 235 unit tests, lint/types; real NCBI onboarding of the reported circular assembly |
| `34139ec` | 35 publication/workflow unit tests, lint; existing SMB retry merged, user confirms deployment success |

Exact paths (existed when this handoff was written; verify RUN/source identity before using):

- `/home/qbk/qbk-code/tmp/p3-impl-20261023/implementation/handoff-final/HANDOFF.md`
- `/home/qbk/qbk-code/tmp/p3-impl-20261023/review-fixes/final/HANDOFF.md`
- `/home/qbk/qbk-code/tmp/p3-impl-20261023/compact-picker/final/HANDOFF.md`
- `/home/qbk/qbk-code/tmp/p3-impl-20261023/reviews/closure/OPUS-CLOSURE.json`
- `/home/qbk/qbk-code/tmp/p3-impl-20261023/reviews/closure/SOL-CLOSURE.json`
- `/home/qbk/qbk-code/tmp/p3-impl-20261023/reviews/layout/OPUS-FINAL.json`
- `/home/qbk/qbk-code/tmp/p3-impl-20261023/reviews/layout/SOL-FINAL.json`
- `/home/qbk/qbk-code/tmp/p3-impl-20261023/coordinator-final/VERIFICATION.md`
- `/home/qbk/qbk-code/tmp/circular-gff-20261024/final/HANDOFF.md` — exact assembly and test paths.
- `/home/qbk/qbk-code/tmp/smb-retry-merge-20261024/HANDOFF.md` — exact merge and test paths.

The later two fixes were coordinator-verified, outside the earlier independent reviews. The
Phase 3 plan's old "live NCBI not performed" statement is scoped to its snapshots; the circular
fix subsequently exercised live download. No measured network-share performance improvement,
legacy KIM precision rerun or fix to the user-deferred intermittent checkbox-highlight report is
claimed. Do not restart that deferred investigation without a new report or request.

Optional Phase 3 refinements remain optional: retaining uploads through brief disconnects,
avoiding an all-metadata scan for explicit single-result audits, and neutral target-button colors.
These are not prerequisites to retirement and must not silently expand its scope.

Historical runtime `crispr-drawer:p3-compact-runtime-final` has image ID
`sha256:cc62c151cd87dbae6ea57c089f49926978dd52f3daff44f9cf96f989f4946c32` and contains `96f641e`,
**not the two latest fixes**. Do not use it unmodified as evidence of current code. The recent
library checks mounted current source read-only into the existing test image. Build fresh images
for Phase 4 default-launch acceptance. Historical images/containers may have been removed;
inspect availability instead of assuming names still exist.

## Coordination and working rules

Use Paseo, not legacy agmsg/Omnigent. Relevant prior agent IDs, if still available:

| Role | Agent ID |
|---|---|
| Coordinator, Astra | `0794344a-0294-45b0-b15d-1e8cb113aea1` |
| Sol 6.1 implementer | `df2666ed-1f47-47bd-8026-c817ec0c7d5d` |
| Sol 6.1 independent reviewer | `11a29fc5-15fa-4683-8fe8-7d5701032e14` |
| Opus 5.5 independent reviewer | `7ff71230-90fe-4a67-942c-d39724a0ba4f` |

These IDs/configurations describe prior work, not running assignments. User previously preferred
Sol 6.1 xhigh fast for implementation and both reviewers above for review. Discover current
profiles and quotas before new substantial delegation; keep reviews read-only and one writer
per checkout. Do not infer that agents' old write-owner labels grant permission now.

Follow current AGENTS.md: Docker verification preferred, no host package installations unless
needed/authorized, and no user-volume mutation. Host evidence belongs under `~/qbk-code/tmp` with
RUN.txt first, exact commit/dirty/time/purpose and retained outputs. Use short Chromium scratch
paths to avoid Unix socket limits. Missing old outputs after migration/sweep are expected;
regenerate from durable repository recipes rather than treating stale artifacts as fresh proof.
Status/diff/log and immediately reread memory documents before targeted edits. Include model
names in commit message bodies. Keep independent-review scope and deployment feedback distinct.
