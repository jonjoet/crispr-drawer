# Phase 4: retire Streamlit and make the unified site the default

Date: 2026-10-24. Author model: gpt-6-astra, high.

Base examined: `86a95449e827faec5bc7a8e1be3455e33b71039f`, clean
`interface-overhaul`. The original interface-overhaul pull request was open at the time.
Status: **complete; independent implementation review and coordinator clearance passed**.

Approved text SHA-256 (before this status annotation):
`62637c7690758c871aa63c093ffc97eb03e8e2c8ce13a8ba932d3438a61f8097`.
Independent reviewer: Opus 5.5 (`claude-opus-5-5`), high, Paseo agent
`c67aad3e-8d5d-4a86-814f-bb7e4695512b`. Both blocking plan findings were closed in
`/home/qbk/qbk-code/tmp/p4-20261024/reviews/plan-closure/OPUS-PLAN-CLOSURE.md`;
original review: `/home/qbk/qbk-code/tmp/p4-20261024/reviews/plan/OPUS-PLAN-REVIEW.md`.
Coordinator authorized implementation on 2026-10-24. Implementation closure is recorded below;
the following planning sections preserve the approved acceptance requirements.

The [brief](BRIEF.md), [Phase 4 handoff](HANDOFF-2026-10-24-phase4.md), and
[Phase 3 closure](PHASE-3-PLAN.md#implementation-closure-and-verification-scope) govern.
Phase 3 supplied workflow parity and the user approved the improved design. This phase removes
the retired adapter and makes that existing unified site the ordinary deployment. It does not
redesign pages or reopen selection, scoring, lifecycle, or result-format decisions.

## Outcome and boundaries

After rebuilding, `CRISPR_DRAWER_PORT=8601 docker compose up -d --build` serves Home, Genomes,
Guide Design, Guide Picker, Homarm and Completed Results in one `app` service/container. The
default remains loopback port 8501 when no port is supplied; 8601 is the documented alternative
for the user's occupied port. The image's own default command also starts the full site, with
`/healthz` and writable NiceGUI storage, without needing a Compose UI override.

Keep the current design, CLI, route names, engines/profiles, Python/base-image pins and result,
selection, construct and publication formats. Keep D16 metadata-only discovery/consumed-file
validation and explicit whole-archive validation. Preserve the circular-GFF fix `6516236` and
SMB publication retry merged at `34139ec`; neither is an excuse to change scientific behavior.
No migration, re-search, second application service, dependency upgrade, authentication, queue,
new frontend, performance project or optional Phase 3 refinement belongs here. The deferred
intermittent checkbox report is not reopened or claimed fixed.

There are no major unresolved product questions. If implementation reveals a required format
change, loss of a supported workflow, scientific-pin change or broader architecture decision,
report it to the coordinator and stop that work for a user ruling.

## Inspected retirement inventory and decisions

| Surface at the examined base | Phase 4 action |
|---|---|
| `streamlit_app/Home.py`, `ui_pages.py`, four page adapters and `__init__.py` | Delete the Streamlit adapter directory after mapping its coverage below. No production module imports it. |
| `Dockerfile` | Remove its Streamlit `COPY`; change runtime `CMD` to `["crispr-drawer-ui", "--host", "0.0.0.0", "--port", "8501"]` and health URL to `/healthz`. Set image `NICEGUI_STORAGE_PATH=/scratch/nicegui-storage`, so standalone image launches work with a read-only root. Keep `container-entrypoint`, user, exposed port and all engine stages/pins. |
| `compose.yaml` | Make the base service carry `NICEGUI_STORAGE_PATH=/scratch/nicegui-storage`. Inherit the full-site image command/healthcheck. Keep the same service/project defaults, port interpolation, four mounts, environment limits and security settings. |
| `compose.nicegui.yaml` | Retain the existing inexpensive explicit command/storage/health override as compatibility for already documented invocations. Explain that it is now redundant. Verify it still resolves to the same full-site behavior; do not turn it into another service. |
| `compose.picker.yaml`, `crispr-drawer-picker` | Retain picker-only compatibility at `/`, with its explicit entrypoint bypassing publication startup cleanup, read-only genomes/results, writable selections, `/healthz` and `/tmp/nicegui` storage. Preserve one-shot query removal at `/` rather than `/picker`. |
| `src/crispr_drawer/ui.py` | Keep this framework-independent library module and its tests. NiceGUI pages use form/default/name/result helpers; the picker uses metadata discovery; `web_io.py` uses safe upload names. Do not delete it because its introductory text says Streamlit. Update that text only; removing unused public helpers is unnecessary API cleanup. |
| `config.py`, `web_app.py` docstrings | Describe the current adapters/default accurately. Leave host CLI listen defaults and application internals unchanged. |
| `tests/container/test_runtime.py` | Replace the Streamlit out-of-workdir import test with installed `web_app`/`picker_app` import and CLI-entrypoint checks from `/`. Add assertions that Streamlit is absent and the packaged picker JS is present. Keep pin, user and storage tests. |
| `tests/container/compose_contract.py` | Admit/assert the new storage environment; support an explicit expected published port for the nondefault-port case. Keep exact one-service, mounts, bind and security checks; verify resolved compatibility modes separately, including picker read-only mounts. |
| `tests/container/security_smoke.py`, `picker_security_smoke.py` | Keep and execute in their respective running modes. These are framework-neutral and must not be deleted. |
| `tests/browser/streamlit_ui_smoke.mjs`, `streamlit_navigation_smoke.mjs`, `streamlit_fixture.py` | Delete only with the replacement coverage mapping and fresh checks below. No remaining test may import the retired fixture. Keep `jbrowse_bundle_smoke.mjs`, which tests a different output contract. |
| `scripts/verify-m0.sh`, README check commands | Remove the nonexistent `streamlit_app` lint operand. Split ordinary pytest from the two NiceGUI user-fixture modules, as required by the existing testing documentation, so the maintained verification entrypoint remains runnable. Replace the README's bare test-image invocation with explicit split commands: the image's default `pytest -q` still combines the modules. No CI/cache/container-system redesign. |
| `.gitignore` | Keep `.streamlit/secrets.toml` ignored: retirement should not expose an operator's old local secrets as new untracked files. This intentional residual reference is not a runtime dependency. |

Search tracked and hidden active files again before completing removal. Historical milestone
descriptions and `docs/interface-overhaul` plans/handoffs remain history, not global replacement
targets. Runtime entrypoints, tests and current launch guidance must contain no active Streamlit
command or `/_stcore/health` assumption.

### Dependencies

Remove `streamlit==1.48.0` from `pyproject.toml` and `requirements-runtime.txt`. Keep the project
NiceGUI constraint `>=3.18,<4`, the exact image pin `3.18.0`, all surviving versions, and the
Python 2.7 engine requirements, reference requirements, vendor patches and binary pins unchanged.

The local metadata inventory used the existing pinned runtime image; every version in the current
runtime requirements matched its installed distributions. Traversing NiceGUI's required extras
(especially `uvicorn[standard]` and `python-socketio[asyncio-client]`) is essential. With NumPy and
pandas deliberately retained under the handoff's stable-pin scope constraint, these are the
removal candidates:

`altair`, `blinker`, `cachetools`, `charset-normalizer`, `gitdb`, `GitPython`,
`jsonschema-specifications`, `jsonschema`, `narwhals`, `pillow`, `protobuf`, `pyarrow`, `pydeck`,
`referencing`, `requests`, `rpds-py`, `smmap`, `tenacity`, `toml`, `tornado`, `urllib3`, `watchdog`.

The application/test import inventory found no direct use of these packages outside the retiring
adapter. Before deleting their pins, confirm the final installed dependency graph and active
framework consumers, including optional imports used by the actual pages. Retain any package with
a surviving consumer and record why. Do not remove everything absent from a naive base-requirement
walk: retain `httptools`, `PyYAML`, `uvloop`, `watchfiles`, `websockets` and the remaining NiceGUI
closure. Keep `packaging==25.0` for verification/build consumers even though it also leaves the
base runtime closure. Keep NumPy/pandas and their existing dependencies to limit lock churn under
that scope constraint, not because the Python 3 application imports them: no direct consumer was
found, and the Python 2.7 engine has its own separate copies. Build/test pins stay stable, without
blanket dependency re-resolution. Fresh `pip check`, exact installed-package-set/version checks
specified below, and production browser execution are required.

Planning probe evidence is under `/home/qbk/qbk-code/tmp/p4-plan-20261024/`:
`RUN.txt`, `image.json`, `metadata-v3.py`, `commands-v3.json`, `dependencies-v3.json`,
`summary-v3.json`. The v3 files supersede two retained incomplete probe attempts. This is a fresh
dependency inventory against base requirements, **not acceptance of current application code**:
the inspected image contains older `96f641e` application code. Phase 4 must build fresh images.

## Storage, startup and compatibility

Keep UID/GID 10001, read-only root, dropped capabilities, no-new-privileges, loopback publishing,
the 64 MiB `/tmp` and 16 MiB `/home/crispr` tmpfs mounts, and four distinct storage mounts.
The image's existing lazy `/selections` fallback need not become a new environment requirement.
Full-site NiceGUI storage belongs at `/scratch/nicegui-storage`; upload spooling remains the
separately locked `/scratch/nicegui-upload-spool`. Keep process-only `tempfile.tempdir` behavior
and unchanged engine subprocess temporary-file environment. Do not enlarge `/tmp` to hide an
incorrect storage default.

The unchanged entrypoint cleans orphan genome/result staging before the full site starts. A
spool lock is not a global publication lock: only one writable app may own a genomes/results
pair. All writable test apps get isolated scratch, genomes, results and selections. The picker
override intentionally bypasses this cleanup and must not erase shared staging. A retained
read-only picker can accompany the full site with separate scratch; named selections remain
shared records governed by existing revision checks.

Update current instructions in `README.md`, `PROJECT_BRIEF.md`, `docs/architecture.md`,
`docs/operations.md`, `docs/guide-picker.md`, and `.env.example`; inspect
`docs/genome-registry.md` and other examples for affected launch references. Describe synchronous
work through existing background threads, tab ownership and restart limits accurately. Replace
the project brief's retained-Streamlit operational section without deleting unrelated decisions.
Update `BRIEF.md` status and this plan's closure only when implementation/review actually finish.
Before every memory-document edit, perform status/diff/log and immediately reread the file.

Migration guidance is rebuild/recreate using the user's existing project, `.env`, deployment
overrides and mounts. The current default invocation and the old explicit NiceGUI invocation
both work. Explicit `-f` lists bypass automatic override loading; preserve deployment overrides
in documented examples. No `down -v`, volume migration, project rename or automatic stopping of
the user's app. Clarify that restarting an old container does not adopt a newly built image.

## Coverage replacement

Record this mapping with actual outcomes before removing the old browser scripts:

| Retired assertion family | Retained/new acceptance |
|---|---|
| Production Home and all workflow navigation | Packaged default `site.mjs`, plus actual sidebar traversal of all six routes; check Guide Picker is also present. |
| Ready-genome filtering, invalid registry sibling, inventory/inspection | Retain inventory/inspection tests; add mandatory NiceGUI user tests in `test_web_pages.py` proving a broken registry sibling is excluded from both Guide Design and Homarm genome choices while the ready sibling remains selectable. |
| Upload/name derivation, edited names, enzyme switch/reset without unrelated reset, recorded scorer, failed-target warning | Retain existing name/default/helper coverage; add the mandatory NiceGUI page assertions below for failed-target/run warnings, form-to-metadata scorer propagation and both enzyme-switch guide lengths. |
| Homarm ambiguity, status/progress, descriptive evidence and download | `test_web_pages.py`, `test_real_homarm.py`, production `site.mjs`, and independent downloaded-byte checks. |
| Guide/Homarm ZIPs and mixed Completed Results | Production `site.mjs`, metadata-only/audit unit tests, and download verifier. |

The following assertions are missing at the examined base and **must be added and pass in
`tests/integration/test_web_pages.py` before deleting `streamlit_ui_smoke.mjs` or
`streamlit_fixture.py`**:

- Submit through Guide Design with a deterministic runner that fails one target and emits a
  warning for the run; assert the failed target/status/diagnostic and warning text in the
  submission summary. Picker-only failed-target coverage is insufficient.
- Choose a nondefault **Scoring method** through the form, submit, and assert the chosen value
  in the published `run_metadata.json` parameters. A helper-only test is insufficient.
- Switch the actual form to Cas9 and assert guide length 20, then to Cpf1 and assert length 21,
  alongside the existing PAM and unrelated-field preservation assertions.
- Place a broken registry entry beside a ready genome; assert it is absent from the genome
  choices on **both Guide Design and Homarm**, with the ready genome still offered.

The modern scripts otherwise cover much of this. `site.mjs` currently
downloads selected tables/constructs without independently verifying their sequences, and
`restart.mjs` tests a delayed fixture process restart, **not** replacement of a production
container with durable selections. Close both gaps explicitly below.

## Efficient acceptance recipe

Run one complete acceptance pass on the final implementation snapshot, then rerun only checks
affected by review fixes. Do not build or repeat Phase 0–3 performance studies. Keep the recipes
in the repository and exact invocation/output manifests in the evidence directory; lost old tmp
files must not make this phase irreproducible.

### 1. Freeze source and build once per final snapshot

Use a new short directory such as `~/qbk-code/tmp/p4-YYYYMMDDTHHMMSSZ`. Write `RUN.txt` first,
with commit, dirty status, ISO time and purpose. Every separately scoped run/browser directory
gets its matching RUN before commands. Use `scripts/snapshot-source.py RUN source` to preserve
the build inputs, patch, untracked inventory and hashes. Prefer a clean implementation commit;
if testing a dirty tree, the final commit must be byte-compared to that snapshot before its
results are attributed to the commit. Record a separate baseline source identity for old-format
fixture generation. Never substitute the old compact-runtime image for current-code acceptance.

Build the snapshot's `python3-runtime` and `test` targets once with `VCS_REF` set to the examined
commit. Use unique test-image tags, retain build logs, `docker image inspect`, image IDs and
installed Python 3 package metadata. Compare installed retained pins against the base and compare
engine requirements/vendor source hashes against `86a95449`; no incidental pin drift is allowed.
Also assert exact equality of installed Python 3 distribution names **and versions**:

- Runtime image: `requirements-runtime.txt` plus only `crispr-drawer` and `pip`.
- Test image: the union of `requirements-runtime.txt` and `requirements-dev.txt`, plus only
  `crispr-drawer` and `pip`; duplicate requirements must agree on version.

Normalize distribution names consistently. Check the application version against the frozen
`pyproject.toml` and `pip` against the recorded pinned-base version; neither exception permits
other packages. Python 2.7 reference/engine requirements are separate and unchanged. Retain
expected and installed inventories and explicit unexpected, missing and version-mismatch diffs
for **both** images, including empty diffs on success. Any difference fails acceptance: `pip check`
alone cannot catch a removed pin silently reinstalled at a newer version by dependency resolution.
Record packaged source/JS hashes against the snapshot, not merely an image label. Save commands
and exit codes, including failures. Containers may use `/tmp`; host browser scratch/evidence uses
the designated home tmp directory. Read the host Playwright skill before browser execution.

### 2. Container and Python checks

In the fresh test image, run these **three separate pytest invocations**, each with
`-p no:cacheprovider`, a distinct retained `/evidence/...` basetemp and JUnit/log outputs:

```text
pytest -q tests/unit tests/integration/test_real_bowtie_registry.py tests/integration/test_real_chopchop_adapter.py tests/integration/test_real_guide_geometry.py tests/integration/test_real_homarm.py tests/integration/test_real_ncbi_fetch.py
pytest -q tests/integration/test_web_pages.py
pytest -q tests/integration/test_picker_app.py
```

Run `pytest -q tests/container` separately as image UID 10001; supply an evidence directory
writable to that UID rather than overriding the identity under test. Run `ruff check src tests`,
`mypy src` with retained cache/output paths, `python3 -m pip check`, and all three CLI `--help`
commands. Container test coverage must include installed imports outside `/app`, absence of the
Streamlit distribution/module and packaged JS availability. Ordinary tests may use the host UID
for evidence ownership, with `/evidence` bind-mounted and distinct basetemps preserved.

The unit pass includes circular landmark ordering/explicit topology/invalid-wrap bounds;
SMB transient success/exhaustion/corruption/staging cleanup; publication, selection revision,
constructs, upload ownership and D16 read-set tests. Add one focused circular picker regression
for the current two-fragment/same-lane projection and origin label, which the existing circular
validator tests do not exercise; preserve original feature counts and bytes. The live NCBI test stays
opt-in and is reported skipped; deterministic accession tests remain mandatory. Real Bowtie,
CHOPCHOP geometry and Homarm checks run against the packaged pins. No legacy KIM tolerance change
or fresh live-NCBI/real-SMB/precision-benchmark claim is required or implied.
Explicitly list `tests/legacy/chopchop_scoring_checks.py` as not rerun in this Phase 4 acceptance
pass, with the established KIM-precision caveat; do not silently count it as passing. Its existing
verification-script command remains intact, and any execution/failure is recorded separately.

### 3. Plain Compose and standalone deployment

Use the frozen source directory without the user's `.env` or override files, an explicit unique
Compose project name, free loopback port (for example 18601), and four new evidence-owned bind
directories. Prepare only those private directories for UID 10001. Set all four
`CRISPR_DRAWER_*_MOUNT` values, `CRISPR_DRAWER_PORT`, and `CRISPR_DRAWER_VCS_REF` explicitly;
clear inherited `COMPOSE_FILE`/`COMPOSE_PROFILES`. Record resolved config. Run:

```text
docker compose --project-directory "$P4_RUN/source" -p "$P4_PROJECT" config --format json
docker compose --project-directory "$P4_RUN/source" -p "$P4_PROJECT" up -d --build
```

There is **no NiceGUI/picker/command/health override** in this gate. Base Compose uses the
`crispr-drawer:local` image tag: record any preexisting tag's image ID and give it a unique retained
backup tag before building, so verification does not discard the user's image. Save the tested image
under a unique Phase 4 tag/ID for later standalone checks; the Compose build should reuse the
already built runtime layers. After the final Compose/replacement check, restore the preexisting
tag with `docker tag "$P4_PREEXISTING_IMAGE_ID" crispr-drawer:local` and verify its ID; also restore
it on an aborted run. Retain the tested image under its Phase 4 tag. Do not restore early and
accidentally recreate a test container from the old image. Do not operate on a preexisting user
project or its containers.

Assert one healthy `app`, `/healthz` success, all six actual routes, configured host port, four
writable roots and every security control above. Run `security_smoke.py` via the running app.
Run it before browser inventory/Completed Results checks and pre-replacement hashing. Record its
known `security-smoke-writable` marker files separately from published bundles and account for
their registry/result warnings; they are test probes, not publication drift or broken user data.
Check resolved named-volume defaults separately without creating/using the user's named volumes;
also check nondefault port/bind configuration. Preserve `docker inspect`, health/config results,
startup logs and source identity. A simple HTTP 200 alone is insufficient UI evidence.

Launch the **same runtime image ID** with `docker run`, no command/entrypoint/health override,
another free loopback port, identical security/tmpfs policy and four other private writable roots.
Do not provide `NICEGUI_STORAGE_PATH`: prove the image default works. Check health, Home/Guide
Design/Picker route rendering and scratch storage placement, then stop and retain that container.
Render and smoke the retained `compose.nicegui.yaml` combination with isolated roots; it must
retain full-site entrypoint cleanup and match the base's effective command, health and storage.

### 4. Browser parity on the plain default

Run `tests/browser/site.mjs` with `RUN_DIR`, `SITE_URL`, `TEST_SUFFIX` and the actual installed
`PLAYWRIGHT_MODULE`/`CHROMIUM_PATH`. Keep synthetic `genome.fa`, `targets.fa`, `annotation.gff3`
and `donors.fa` under `../inputs` relative to that browser run. Add a small durable preparation
recipe under `tests/browser` if the previous generation script exists only in swept tmp: reuse
the deterministic sequences/builders in the existing real-engine tests. It must generate alpha
and beta targets with at least three guides each, both strands in alpha, valid annotation and a
small complete donor/reference case. Retain input hashes and label these as synthetic inputs
processed by real engines. Start this flow with an empty registry so genome onboarding is exercised.

The required path is genome upload/index/readiness → multi-target guide search → direct result
link → both-strand selection across targets → save/reload/reopen → selected tables and constructs,
then Homarm and both kinds of Completed Results/validated ZIP. Add an independent verifier for
the site downloads (or narrowly parameterize the current verifier): compare selected rows and
source order to result files, exact selected identities, original/long/wide table semantics,
provenance/output hashes, and hand-built scaffold/spacer CSV/FASTA sequences. Do not use the
assembly function under test to manufacture expected sequences. Keep result ZIP inventories and
full-bundle validation outcomes too.

Run `links.mjs`, `picker_compact.mjs` and `accessibility.mjs` against this production default,
with explicit fixture result IDs. Exercise sidebar departure/return with an unsaved picker draft.
Retain desktop/1024/768 screenshots, 200% control-reachability evidence, full initial track
visibility, retained chart/viewport/scaffold state, keyboard selection/focus and browser errors.

Run the existing real-result `acceptance.mjs`, `zoom.mjs` and `selection.mjs` against `/picker`
on that same service, then `verify_downloads.py`. Freshly copy and validate the retained Phase 0
TTTN bundle at `/home/qbk/qbk-code/tmp/cglut-cas12a-pam-compare-20261022T150407Z/bundle/cglut-cas12a-tttn-20261022t150407z`
(present during planning) and record its hashes. Sections 4–5 and 7 of
`HANDOFF-2026-10-22-astra.md` identify the inputs and alternate durable volume copy if swept.
Read a confirmed project-owned volume read-only; never launch a writer against it. If all bundle
copies are missing, first check retained genome/input copies for accession `GCF_000011325.1` and
`sampled-10-genes.fasta` (also present). With those inputs, regenerate using the pinned engine and
`guides design --enzyme cpf1 --pam TTTN` in isolated roots. The sampling utility's recovery settings
are `--count 10 --seed 20261022`. If inputs are missing too, report that a fresh NCBI download or
old-host recovery is needed before taking that recovery step; the accession reference does not
make live fetching part of ordinary acceptance. Preserve source
hashes and explicitly verify any regenerated target/rank/geometry assumptions before adapting
fixture IDs; do not silently weaken assertions. A missing input needing fresh download or old-host
recovery must be reported, not converted into a skipped acceptance gate.
Old results are input fixtures, not old test outcomes. Keep their one-base-offset/source-rank,
both-strand, partial chart update, cap,
sort/filter, original/long/wide export and multi-scaffold assertions. Do not silently substitute
the simpler site fixture for these harder geometry checks. Existing unit/user tests cover failed
and zero-guide targets and source-free import; preserve those checks when removing Streamlit tests.

Because the default storage environment and installed closure change, rerun `uploads.mjs` with
`upload_app.py`, `upload_replacement.mjs` with `upload_review_app.py`, and `lifecycle.mjs` followed
by `restart.mjs` with `lifecycle_app.py`, using the new test image and the base Compose security/
storage policy. These instrumented fixtures need their own roots and `/evidence`/control mounts;
they are supplementary tests, not proof of the production default command. Verify >64 MiB
accepted upload spools on scratch, framing/oversize/interruption bounds, replacement exclusion,
worker/page/tab ownership and no automatic resubmission after process restart. Reuse the existing
recipe contracts in `docs/guide-picker.md`; preserve all outputs and fixture launch arguments.

### 5. Existing data and actual container replacement

Use fresh copies only. In addition to the historical real result, make one named saved selection
with the pre-retirement library at base `86a95449` (read-only baseline source mounted into the
test image, its own RUN/source manifest). Put the baseline mount's `src` first on `PYTHONPATH`
(and its `tests/unit` before current helpers if using baseline builders); run outside `/app` so
the installed current package cannot shadow it. Before creating the record, assert and record
`crispr_drawer.__file__` and the loaded library/helper module paths, checking they resolve inside
the baseline mount and their file hashes match `86a95449`. Then copy its immutable bundle and
selection JSON into the acceptance roots. Record its result metadata checksum, record revision
and selected IDs.
Existing unit builders provide a sealed synthetic bundle if no old saved record survives; mark
that fixture origin honestly. Do not edit metadata IDs or checksums in copied published bundles.

After the production flow and before replacement, hash all ready-genome files, all published
guide/Homarm result files and the chosen old/new named selection records. Keep original records
untouched during reopen checks. Stop **only the isolated test app**, seed disposable orphan
genome/result staging entries, an orphan spool file and an expired unowned upload workspace,
then `up -d --force-recreate` that same test project using the tested image and same four mounts.
Record different container IDs and health recovery. This is replacement, not `docker restart`.

In a fresh browser context, open the old result and old saved record, the new guide result and
new saved record, and the Homarm result. Re-export the saved selection and compare semantic
content/sequence/provenance to the pre-replacement outputs. Assert durable-file hashes unchanged,
no extra result publication or resumed workflow, staging/spool/expired workspace removed, and
valid durable records retained. Do not require volatile unsaved drafts/uploads to survive.
Add a small replacement browser/check recipe to the repository, rather than conflating this
with the existing delayed-worker `restart.mjs`.

Finally launch the retained picker override on read-only copies of these results/genomes,
isolated scratch and writable selections. Run `picker_security_smoke.py`, `picker_only_link.mjs`
and a normal save/reload/reopen/export check. Seed a harmless hidden staging marker in the copied
read-only inputs and prove it remains: picker startup must still bypass publication cleanup.
Record compatibility config, health, root-path query behavior and hashes. Stop verification
containers when done; retain mounts, logs, images and evidence. Never remove user volumes.

## Review and completion

The coordinator obtains independent Opus 5.5 high plan review before Sol implementation. Only
an actual provider safeguard permits the user-authorized Sol 6.1 xhigh fast review fallback;
do not evade a restriction. Implement on `interface-overhaul` with one writer and no new
parallel agents. The original independent plan reviewer reviews the implementation and evidence
read-only, then the coordinator checks intent, plain-default deployment, compatibility and
documentation. Resolve findings and state the exact reviewed SHA. Commit messages identify the
authoring model in the body. The original approval covered a feature-branch push after these
checks. It excluded merge, deployment, force-push and branch or volume deletion.

The implementation handoff must list **absolute paths** to its `RUN.txt`, source/pin/image
manifests, build/check logs and JUnit reports, resolved Compose/inspect/security evidence,
browser scripts/results/screenshots/download verification, pre/post replacement hashes and
review records. Record which tests were skipped and why; do not sum historical phase counts or
claim an old run verifies the new default. Append actual closure here and update the governing
brief after review. This planning pass ran no application acceptance tests and made no code change.

## Implementation closure and verification scope

Completed 2026-10-24. Sol 6.1 xhigh fast implemented Phase 4; original plan reviewer Opus 5.5
high (`c67aad3e-8d5d-4a86-814f-bb7e4695512b`) independently reviewed the full diff from
`86a95449e827faec5bc7a8e1be3455e33b71039f` to clean implementation
**`15aaec76ebfb64f9ba01cf724394f6cff98c0187`** and returned **Ship**, with no blocking
findings. No provider safeguard occurred or fallback reviewer was used. The Astra high
coordinator then reviewed the code against this plan and cleared a fresh packaged-image,
Compose contract and browser intent check at the same SHA. Subsequent closure changes affect
only this document and the governing brief.

The image and plain Compose now launch the existing unified NiceGUI site, with `/healthz`
and scratch-backed framework storage. Streamlit and 22 orphan dependency pins were removed;
retained versions, engine/vendor bytes, domain logic, UI design, four-root security policy,
circular-GFF and SMB retry behavior remain unchanged. Both compatibility overrides remain.
Documentation explains rebuilding the existing deployment without moving its data.

The missing NiceGUI page assertions passed before old Streamlit fixtures were deleted.
Fresh verification totals **273 passed, one opt-in live-NCBI skip**: 244 ordinary tests,
10 page tests, 11 picker tests, and 8 container tests. Ruff, strict mypy, pip consistency,
all three CLI entrypoints and exact installed package name/version equality passed. Opus
independently repeated exact-package and packaged-source checks. Runtime/test inventories
contain 58/66 distributions, with only the documented pip/application exceptions.

Fresh images were built at `4e9626272260fae2665ea815a5e9b6088eadb6d9`. The later commits
change only `site.mjs`, `zoom.mjs` and `test_web_pages.py`; all production build inputs remain
byte-identical, and each changed recipe matches its passing run. The source-equivalence
manifest records this explicitly. Tested runtime image:
`sha256:8b87ae910c33183c535d9475ba6b45effd3fc8cd996d535c96464f557597dc67`.

Plain Compose, standalone default-image launch and both compatibility modes passed. Real-engine
browser workflows covered genome readiness, guide search, linked picking, save/reload, all table
layouts, independently checked construct sequences/provenance, Homarm and mixed results. The
historical result's geometry/zoom/selection checks and upload/replacement/lifecycle/restart
recipes passed. Actual production-container replacement changed container IDs while retaining
618 durable-file hashes and identical ZIP member bytes for old/new saved exports and Homarm.
Seeded orphan staging, spool and expired upload files were removed. Picker-only mode preserved
601 input files and hidden staging markers, confirming its cleanup bypass.

The coordinator separately opened the historical ten-target result and old/new saved records
in a fresh default-image container using copied post-replacement fixtures. Six sidebar routes,
record identity/reload/export, no horizontal overflow and desktop track visibility passed.
Its two exported tables match the replacement evidence byte-for-byte by ZIP member; all 622
copied non-staging files (including retained test markers/lock files) stayed unchanged.
Browser console was empty. All test previews are stopped; the original `crispr-drawer:local`
tag is restored to `sha256:63e53c2f0431bd29bade55f38160d9c518f0ddd7e75f15caabd31190ef83b77e`.

Evidence limits and plan interpretation:

- Each enzyme supports only one valid scorer, so the plan's valid nondefault-scorer requirement
  was infeasible. The page test preserves the former Streamlit metadata assertion; it does not
  alone distinguish propagation from the default. The coordinator additionally selected
  Cas9 with KIM_2018 in the real form and confirmed the expected visible validation error and
  no publication, proving the selected value reaches validation without changing scoring rules.
- The replacement browser reopened the baseline synthetic old bundle/record, new guide record
  and Homarm; the historical TTTN bundle was hash-checked there. The coordinator subsequently
  reopened that historical result from copied post-replacement data.
- Standalone persistent-storage proof used a separate Python process inside the same container
  to exercise NiceGUI's configured path. Normal tab-only flows do not write that persistent store.
- Full initial track visibility at 1440/1024/768 was observed for the two-target layout fixture.
  The historical ten-target fixture needs vertical scrolling at 768 because the target buttons
  wrap above the chart. This existing design is unchanged; no universal above-fold claim is made.
- Live NCBI, a real SMB mount and legacy KIM precision checks were not rerun. No performance
  improvement or fix to the deferred intermittent checkbox report is claimed. Exact dependency
  closure remains a documented manual gate rather than an added `verify-m0.sh` invocation.

Exact artifacts (each run has its own source/commit scope; do not treat older RUNs as current):

- Implementation index: `/home/qbk/qbk-code/tmp/p4-impl-20261024/final/final-commit/HANDOFF.md`.
  Matching `RUN.txt`, `source-hashes.json`, `source-equivalence.json`, `ATTEMPTS.md` and
  `command-failures.json` are in that same directory. The index lists absolute paths for every
  build, JUnit, browser, download, compatibility and replacement artifact.
- Exact inventories: `/home/qbk/qbk-code/tmp/p4-impl-20261024/final/locks-runtime-pass/diff.json`
  and `/home/qbk/qbk-code/tmp/p4-impl-20261024/final/locks-test-pass/diff.json`.
- Replacement: `/home/qbk/qbk-code/tmp/p4-impl-20261024/final/replacement/comparison.json`.
- Independent review: `/home/qbk/qbk-code/tmp/p4-20261024/reviews/code/OPUS-CODE-REVIEW.md`,
  with matching `RUN.txt`, `image-probe.log` and `compose-probe.log` in that directory.
- Coordinator: `/home/qbk/qbk-code/tmp/p4c-20261024/VERIFICATION.md`, `RUN.txt`,
  `source-hashes.json`, `packaged-source.json`, `deployment.json`, `verification.json`,
  `durable-before.json`, `durable-after.json`, `launch.json`, `inspect.json` and `stop.log`.
- Coordinator browser: `/home/qbk/qbk-code/tmp/p4c-20261024/browser-verified/intent.mjs`,
  `intent.json`, `console.json`, `historical-1440.png`, `historical-768.png` and
  `scorer-validation.png`. Earlier failed probe attempts and explanatory notes are retained in
  the parent directory; they reflect fixture permissions, assertion scope, draft confirmation
  and preserved local tab state, not application fixes.

The user authorized pushing the reviewed feature branch. Main merge and deployment were
outside that approval. The upgrade plan preserved existing project settings and mounts.
