# Pick guides from completed results

The NiceGUI picker opens existing completed guide results and is part of the full NiceGUI site.
The default full site also provides guide submission, Homarm and genome management. All entrypoints use the same image, library and stored results.
No search runs when opening the picker. The compatible picker-only entrypoint still opens `/`;
the full site opens Home at `/` and the picker at `/picker`, preserving the same draft namespace.

For fast access on network shares (user ruling, 2026-10-23), discovery reads guide-job metadata only
and ignores Homarm payloads. Open, restore, save, reopen and export check only consumed metadata,
target FASTA, guides, warnings and declared optional annotation; they do not walk the bundle or
decompress its JBrowse ZIP. A job with valid metadata can appear before a consumed-data error is
reported on open. Publication still audits the complete bundle, and the library exposes an explicit
full audit. Exact metadata identity, consumed-file checksums, guide geometry and saved-record
concurrency checks remain. Parsed annotation is reused when switching targets; no cache is added.

## Launch

The standalone console entrypoint defaults to `127.0.0.1:8502`. In an environment
with CRISPR Drawer installed, launch it with the following command.

```bash
crispr-drawer-picker
```

Plain `docker compose up -d --build` starts the full site, with picking at `/picker`.
To run only the picker in the existing Compose service, use the same project and
existing mounts. These commands explicitly choose host port `8502`.

```bash
CRISPR_DRAWER_PORT=8502 docker compose -f compose.yaml -f compose.picker.yaml config
CRISPR_DRAWER_PORT=8502 docker compose -f compose.yaml -f compose.picker.yaml up --build -d app
```

The override launches the picker directly, bypasses startup genome/staging cleanup, makes genomes
and results read-only, and checks `/healthz`. It retains the existing nonroot user, read-only root,
dropped capabilities, no-new-privileges and tmpfs settings. The container listens on 8501 and the
host defaults to `127.0.0.1:8501` through Compose. The picker override does not change
that host default. The commands above publish on `127.0.0.1:8502` unless your deployment
changes the bind address. Use the existing `.env` mounts and project name to retain
access to stored results.

For **simultaneous** use, leave the full-site Compose service running and launch one separately
named picker container from the same image, with its own scratch root. Choose four distinct existing absolute host directories
below; results/genomes are read-only. For named volumes, replace each corresponding `type=bind,src=`
with `type=volume,src=` and the exact existing volume name. Do not invent new volume names.

```bash
docker compose up -d app
docker run -d --name crispr-guide-picker \
  --user 10001:10001 --read-only --cap-drop ALL --security-opt no-new-privileges:true \
  --tmpfs /tmp:size=64m,uid=10001,gid=10001,mode=1770 \
  --tmpfs /home/crispr:size=16m,uid=10001,gid=10001,mode=0700 \
  --mount type=bind,src="$PICKER_SCRATCH",dst=/scratch \
  --mount type=bind,src="$PICKER_GENOMES",dst=/genomes,readonly \
  --mount type=bind,src="$PICKER_RESULTS",dst=/results,readonly \
  --mount type=bind,src="$PICKER_SELECTIONS",dst=/selections \
  --env CRISPR_DRAWER_SELECTIONS=/selections --env NICEGUI_STORAGE_PATH=/tmp/nicegui \
  -p 127.0.0.1:8502:8501 --entrypoint crispr-drawer-picker \
  --health-cmd 'python3 -c "import urllib.request; urllib.request.urlopen(\"http://127.0.0.1:8501/healthz\", timeout=3)"' \
  "$(docker compose config --images app)" --host 0.0.0.0 --port 8501
```

Writable bind directories must belong to the runtime UID/GID. For verification, using the host
UID/GID is supported; adjust both tmpfs owners too. No storage root is served as a static directory.

## Choose, save and export

The collapsible sidebar links all full-site workflows. **Result sources and saved selections**
holds result and shared-record controls. The sticky selection toolbar shows saved/unsaved state,
guide count, Save and Save as new. Expand **Edit selection name and guide count** to apply changes
explicitly. **Pick guides**, **Review & export** and **Build constructs** keep their contents alive
while switching local tabs. Review contains the cross-target tray and table downloads; Locate
returns to the picking view without changing selection. Grid scrolling keeps readable column widths.

Refresh completed results, choose one, and enter a selection name and positive common guide count
(default 3). This count caps each target independently. Target buttons show selected/count, total
guides and status. Failed and successful empty targets remain visible with diagnostics. Current
target warnings are shown above the track.

Click one guide body or gold PAM, or edit its Selected checkbox. Blue and purple indicate strand;
a dark outline indicates selection. The axis uses target-local zero-based boundaries; table and
tooltips show `[start, end)`. Each feature shows its source rank when the label fits inside it;
zoom in to read ranks in dense regions. Tooltips retain ranks at every zoom level.
Wheel/slider zoom and drag pan expose overlapping alternatives and
reference base letters. Row/tray Locate zooms to one guide without selecting it. Reset view restores
the full target. Optional GFF3 annotations have a separate aligned interval track. Cut positions
remain unavailable. Scores are model outputs; `NA` remains distinct from numeric zero.

Table sorting and filtering do not change picks or export order. The tray spans every target.
Selecting a checkbox preserves the current zoom. If that guide lies outside the visible window,
use Locate to see its outline. Clicking an ordinary row cell does not select the guide.
Individual additions obey the cap; a rejected addition leaves every view unchanged. Removal and
explicit removal of a target's picks are supported. Apply name and count validates any count decrease.

Unsaved drafts survive same-tab reload/reconnect within the running server's 24-hour tab lifetime.
Save to retain them after server restart. Reload revalidates the source; a missing or changed source
blocks editing and preserves the draft until explicit discard. Replacing dirty work asks for local
discard confirmation. A duplicated tab has an independent draft.

Saved records are shared by everyone with access. Names can repeat; choose by result, timestamp
and short ID. Saving checks the revision originally opened. If another tab saved first, your draft
remains intact: reopen to adopt that record, or Save as new to keep your work. A save already writing
during reload may finish on disk; its completion cannot replace the new draft. The next stale save
still reports a conflict.

Save changes before downloading. Original, long and wide table ZIPs each contain `selected-guides.tsv`
and `provenance.json`. Partial and empty selections are valid. Exports always use original source
order and revalidate both the saved revision and immutable source.

## Assemble with scaffolds or reuse a table

Expand **Restriction site screening** to choose named enzymes from Biopython's catalogue (none
by default). The **Spacer restriction sites** column shows enzyme, zero-based half-open interval,
strand and definite/possible status. It screens guide-oriented `spacer_sequence` only, excluding
the PAM. Choice and flags preserve membership and source rankings. **Remove matching selected
guides** removes both definite and possible spacer matches across every target in the current
selection; Save is required to make removal durable. This may leave incomplete targets.

When enzymes are chosen, both saved-selection and imported-table builds scan spacers and the
complete assembled construct, including scaffold fragments and boundary-spanning motifs. The
build shows a hit summary and adds `restriction-sites.tsv` to the ZIP. Construct rows use forward
construct coordinates even for reverse matches; spacer rows use guide-oriented spacer coordinates.
The report identifies construct, target, scaffold, guide (spacer rows), enzyme, interval, strand,
recognition motif, observed sequence and certainty. No construct is dropped or changed. Provenance
records Biopython version, selected enzyme motifs, scan semantics and the report's output hash.
With no enzymes selected, output files and provenance retain the existing format.

All screening paths allow at most **100,000 unique hits per sequence**. An assembly report also
allows at most **100,000 rows in total**, counting construct and spacer hits across all targets
and scaffolds. The summary's spacer count is **spacer hits across constructs**: the same spacer
is counted again for each scaffold. Exceeding a limit rejects the scan/build with advice to
choose fewer enzymes or a smaller input; no report is truncated and no partial assembly is
published. Enzyme choices remain unrestricted, including short recognition motifs.

Screening counts full recognition motifs at either sequence end, overlaps and both orientations;
palindromes count once on `+`. It is linear (no circular wrap), independent of cut positions, so
Type IIS sites count even when cuts would lie outside the sequence. Biopython supplies recognition
motifs, reverse complementation and IUPAC base definitions. For ambiguous scaffold DNA, a hit is
**definite** when all represented bases satisfy one motif alternative, or **possible** when at least one
represented sequence satisfies it. Possible matches are flagged rather than called clean. Motif
screening does not model methylation or predict actual digestion.

Upload independently named ordered FASTAs. Each has one or more nonempty fragments. N fragments
give N−1 internal slots; leading and trailing slots are independently off by default. One fragment
supports either end (one spacer) or both ends (two spacers). The view shows fragment/slot counts and
reports incomplete targets before export. Changing scaffolds never changes picks. Every included
target needs exactly the common count and every scaffold needs that many effective slots.

In **Build constructs**, choose **Current saved selection** or **Imported table**, then upload a library-format
long/wide TSV. The latter works with no results available and leaves the picker draft alone. Imported
tables show a read-only preview grouped by target: explicit ordinal, canonical guide ID and spacer.
The preview follows validated ordinals even when uploaded rows are physically shuffled. Imported
provenance remains an unverified claim, never a saved C4 selection. Scaffold controls pause during
I/O; changes arriving while busy restore the authoritative slot settings. A construct contains one target's
already oriented, profile-derived spacers in source-table order, applied to every supplied scaffold.
Downloads contain `constructs.csv`, `constructs.fasta` and `provenance.json` together.

UI limits: 20 MB per table, 2 MB per scaffold, 10 scaffolds/20 MB combined, and **10,000,000 total
assembled bases** across target/scaffold pairs. The last limit is calculated before assembly as
`target_count * total_fragment_bases + scaffold_count * total_selected_spacer_bases`. It also applies
to imported tables; it bounds sequence expansion, not exact memory or ZIP bytes. Library/CLI limits
are unchanged. Leaving or reloading clears page-local scaffolds and imports; re-upload them.
Switching local tabs or assembly source retains them. An active operation or loaded local input
enables a browser leave warning. Upload paths use unique owned workspaces and sanitized basenames.
Upload snapshots are removed after parsing; download ZIPs expire after 24 hours on an hourly/startup
pass. Active worker inputs are exempt from expiry until actual completion. No shared scratch or
evidence directories are swept.

## Reproduce verification

The original picker checks below use external fixtures. See [testing](testing.md) for
the distinction between portable checks and historical runs.

Use a fresh directory outside the checkout. Write `RUN.txt` with commit, dirty state, UTC start and purpose
before other evidence. Preserve every attempt. Snapshot the actual dirty source, then build it:

```bash
python3 scripts/snapshot-source.py "$PICKER_RUN" final-source
docker build --target test --build-arg VCS_REF="$(git rev-parse HEAD)-dirty" \
  -t crispr-drawer:picker-test . > "$PICKER_RUN/build.log" 2>&1
docker image inspect crispr-drawer:picker-test > "$PICKER_RUN/image.json"
docker run --rm --user "$(id -u):$(id -g)" --entrypoint pytest \
  --mount type=bind,src="$PICKER_RUN",dst=/evidence \
  crispr-drawer:picker-test -q -p no:cacheprovider \
  --basetemp /evidence/pytest-final --junitxml /evidence/pytest-final.xml
```

Use a different basetemp for every pytest invocation. The ordinary full suite skips the opt-in live
NCBI test; run the default-UID container test separately when using host UID for output ownership.
Run Ruff, strict mypy, `pip check` and a packaged-JS hash check in that image. The two established
legacy KIM precision assertions are a separate baseline issue; no science tolerance is changed here.

Freshly copy and validate the retained Phase 0 TTTN bundle before browser work, retaining input
hashes before/after. Fixture recovery instructions are in
[`HANDOFF-2026-10-22-astra.md`](development-archive/interface-overhaul/HANDOFF-2026-10-22-astra.md).
Use the simultaneous launch above with only fresh evidence scratch/selections writable.
See [browser prerequisites](testing.md#browser-prerequisites) for the optional path overrides.

```bash
RUN_DIR="$PICKER_RUN/browser" PICKER_URL=http://127.0.0.1:8502 \
  node tests/browser/acceptance.mjs
# Check ZIP inventory, exact rows, source order, hashes and hand-built sequences inside the image:
python3 tests/browser/verify_downloads.py DOWNLOAD_DIRECTORY TTTN_BUNDLE_DIRECTORY
```

For a focused normal-read smoke check, run `open-save.mjs` with the same environment. It opens one
result, picks, saves, reloads and reopens without collecting benchmark timings.
`tests/unit/test_fast_guide_results.py` asserts the allowed source read set and absence of audits,
alongside consumed-data errors and explicit full-audit corruption checks.

Create the browser subdirectory and its matching `RUN.txt` first. The script saves console logs,
screenshots, actual downloads and state assertions. `reimport.mjs` takes `TABLE_LONG`, `TABLE_WIDE`,
and `ONE_GUIDE_TABLE` paths and runs against a second picker with an explicitly empty results root.
It checks both table layouts and independent single-fragment leading/trailing slots.
`prepare_dense.py WORK_DIRECTORY RESULTS_DIRECTORY` creates a sealed synthetic dense fixture using
test builders (`PYTHONPATH=/app/tests/unit`); `performance.mjs` measures real and synthetic tracks,
toggle round-trips, frame timings and partial-message sizes. It distinguishes synthetic geometry
from biological acceptance. `gate_app.py`/`gate.mjs` retain the original minimal render proof.
`zoom.mjs` uses the same real-result picker and environment variables as `acceptance.mjs`.
It checks that base letters disappear after Reset view, wheel zoom-out and a narrower browser
window, reappear on zoom-in, and leave guide selection unchanged. It retains screenshots and
`zoom.json` with expected and rendered letter/arrow counts for each transition.

For deterministic reload races, launch `python3 tests/browser/race_app.py --host 0.0.0.0 --port 8501`
from the same test image with `PICKER_TEST_CONTROLS=/controls` and a writable fresh control-directory
mount. `races.mjs` uses that host directory as `PICKER_TEST_CONTROLS`; it pauses one real save after
disk replacement and one real load before completion. The product entrypoint never enables these
barriers. The recipe checks newer draft ownership, stale-checksum conflict/recovery, independent
tabs and another browser's responsiveness. Leave logs/control files and stopped containers available
for inspection; never prune shared images, volumes or other users' data.

For the busy scaffold/import preview regression, use that barrier entrypoint with empty results and
fresh control files. Run `review_fixes.mjs` with `RUN_DIR`, `PICKER_URL` and the host
`PICKER_TEST_CONTROLS` path. It sends late slot events during a paused refresh, then verifies ordinary
edits after completion and both imported layouts, including shuffled long rows. Check downloaded
sequences, displayed flags and provenance independently with
`python3 tests/browser/verify_review_fixes.py "$RUN_DIR"`. Preserve its expanded CSV/FASTA/provenance,
screenshots and observations alongside the browser console log. If Chromium's Unix socket
exceeds the path length limit, use a shorter host `TMPDIR` with its own `RUN.txt`.

`selection.mjs` uses real Selected checkbox inputs and checks row values, tab draft, tray, selection
data and actual visible outlines after repeated/rapid toggles, sorting/filtering, cap rejection and
Locate. With fresh `PICKER_TEST_CONTROLS` and the barrier entrypoint it also checks a rejected edit
during delayed refresh and accepted edits afterward. It checks that offscreen picks retain the
viewport and become visible with Locate. Run `zoom.mjs` too: its reset/wheel/pan/resize checks cover
rank labels as well as letters/arrows, including exact source ranks and labels staying inside guides.

`failures.mjs` takes `TABLE_LONG` and a picker whose private verification results root contains a
valid TTTN copy, `broken-result/run_metadata.json` containing `{}`, and a `symlink-result` pointing
to the valid copy. It checks plain-text rendering, rejected uploads/paths, empty and partial exports,
and incomplete construct refusal. It writes the saved record ID to `failures.json`. Restart that
picker and run it again with `REOPEN_SELECTION_ID` to verify durable reopen independently of a tab
draft. Keep these deliberately bad fixtures separate from normal results and hash them before/after.

Full-site verification adds `site.mjs` (real genome/search/picker/Homarm/download flow, retained
local tabs, desktop/narrow layout), `links.mjs` (one-shot result links, saved/dirty draft identity,
Keep/Discard, invalid IDs and browser history), `uploads.mjs` (real HTTP framing and byte limits),
and `lifecycle.mjs` (reload, reconnection, copied-tab ownership, navigation and disconnect).
All require `RUN_DIR` with `RUN.txt`, `SITE_URL`, and the installed browser configuration described
above. `site.mjs` reads synthetic `genome.fa`, `targets.fa`, `annotation.gff3` and `donors.fa` from
`../inputs` relative to its evidence directory; `TEST_SUFFIX` distinguishes repeated publications.
`upload_app.py` instruments the pinned parser/framework spool, and `lifecycle_app.py` delays a
deterministic provider using `/evidence` marker files. These are test-only entrypoints, never
production features. Give each its own scratch/genomes/results/selections and retained `/evidence`.
Run the two NiceGUI user-fixture modules separately from ordinary unit and engine integration tests.


Phase 4 verification uses `prepare_site.py RUN/inputs` to regenerate deterministic synthetic
inputs (write `RUN.txt` in that directory first), then runs `site.mjs` on the plain Compose default.
`verify_site_downloads.py RUN/site RESULTS_ROOT` independently checks source rows/order,
original/long/wide semantics, output hashes, saved-record provenance, literal scaffold/spacer
sequences and both full-result ZIP inventories. The harder historical result remains covered by
`acceptance.mjs`, `zoom.mjs`, `selection.mjs` and `verify_downloads.py`; it is an input fixture,
not evidence from an earlier run.

`replacement.mjs` runs in fresh contexts before and after a real `up -d --force-recreate` on
an isolated test project, or on the picker-only compatibility launch. Set `PICKER_URL` to the
picker route and `RECORD_MANIFEST` to JSON containing records with `selection_id`, `result_id`,
`guide_ids`, `checksum` (saved JSON SHA-256) and `cap`. It reopens/reloads each record and downloads
all layouts and constructs. Optional `SITE_URL` and `HOMARM_ID` also check the Homarm result.
Compare ZIP member bytes before/after and hash durable roots and original records around the
replacement. Keep four private mounts, different container IDs and startup-cleanup evidence;
`restart.mjs` instead tests a delayed fixture worker's process restart and cannot replace this gate.

For exact dependency closure, run `tests/container/installed_contract.py OUTPUT --pip-version VERSION`
inside both fresh images, adding `--dev` for the test target. OUTPUT must have `RUN.txt` first;
retain its expected/installed inventories and empty mismatch diff. VERSION comes from the pinned
Python 3 base's pip, not from a newly resolved dependency set. This complements `pip check`.
