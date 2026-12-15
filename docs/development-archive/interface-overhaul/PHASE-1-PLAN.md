# Phase 1: library contracts and reusable guide selections

Date: 2026-10-22; updated 2026-10-23

Author model: gpt-6-astra

Base examined: `6bbb516dffaafc448b578fd62241958a50fed3f5`, branch `interface-overhaul`,
plus the accompanying uncommitted updates to `BRIEF.md`.

Status: Phase 1 implemented and independently reviewed; both implementation findings are fixed
and closed. See the completion record below for exact evidence and verification limits.
Opus review was blocked; the authorized Astra fallback returned **Ship Phase 1**.
`BRIEF.md` governs. Details called
proposals below are planning choices, not additional user rulings. Independent review is required
before implementation. The user selected two independent reviewers: Opus 5.5 high and
gpt-6.1-sol xhigh fast. Both reviews are read-only.

## Outcome and boundaries

Open an existing immutable guide result, manually choose guides under the same hard cap applied
separately to every target, save/reopen that selection, and export tables or assembled constructs. A saved
selection must not depend on a scaffold. The same selected guides can fill several scaffolds or be
exported as a table and assembled with new scaffolds later, without another search or selection pass.

Phase 1 supplies library functions, CLI adapters, format documentation, and tests. NiceGUI pages,
chart layout, click handling, and browser acceptance remain Phase 2. There is no box-select,
automatic guide selection, spacing filter, cross-result selection migration, or engine/scorer change.
The user's preference for well-separated guides informs the later coordinate display, not a new
automatic selection rule. Existing result bundles and Streamlit workflows stay compatible.

## Reference inspected

The corrected prototype is:

`/home/qbk/.paseo/uploads/upload_7862be41-dce1-43d5-b7dc-6408257945ef/cas12a_array_builder-fixed.html`

SHA-256: `24b5b23770daed9756c81ac7c409077c99a1251d1ebc6e22f573f4c56e88e332`.

Source inspection, not a browser test, establishes these behaviors:

- Each scaffold FASTA is an ordered list of fragments. N fragments provide N−1 insertion slots.
- It fills one array per target, using selected guides in original TSV order, not click order.
- PAM stripping is enabled by default, with an IUPAC pattern (default `TTTV`) and a choice of
  5′ or 3′ end. `stripPam` leaves a mismatching sequence unchanged and reports a warning.
- Output requires every target to fill all slots. Changing scaffold clears selections.

Retain the fragment-interleaving idea and predictable guide order. The new design separates
selection from assembly and validates inserted spacers against the recorded profile. The prototype's
per-target selection cap agrees with the user's latest ruling, which supersedes the earlier global
cap. Add explicit leading/trailing slot options as requested. The prototype's PAM toggle is a
reference feature, not a requirement to permit inconsistent inserts in our own result format.
This corrected file supersedes the earlier `cas12a_array_builder 1.html` upload.

## C1–C3: read completed results and establish guide geometry

Add `src/crispr_drawer/guide_results.py` for a read-only completed-result model and loader. Reuse
`GuideRow`, checksum helpers and canonical serializers; do not reconstruct results by running CHOPCHOP.
**User ruling, 2026-10-23:** full `validate_guide_result_tree` audits belong to publication or an
explicit audit, not each normal load. This supersedes the original repeated bundle-audit requirement;
the completion evidence below remains historical evidence of the earlier implementation.

The loader checks canonical metadata/schema/directory identity, hashes its exact bytes, and reads only
`targets.fasta`, `guides.tsv`, `warnings.tsv` and declared optional annotation. Check regular-file/
symlink restrictions and consumed-file sizes/hashes from the bytes already read. Parse targets,
parameters and annotation in memory; retain original TSV field strings and
row order alongside typed guide rows. Target status comes from metadata, including failed and
empty targets, rather than from which targets happen to have guide rows. Preserve warnings with
their existing categories; an engine warning does not change a succeeded target into a failure.
Do not walk or read raw engine evidence, JBrowse payloads or ZIP members during normal read, save,
reopen or export. Publication still validates the complete inventory, all artifacts and archive.

Add semantic validation needed by consumers: supported profile/parameters, expected score column,
unique positive integer ranks per target, known target IDs, valid strand and bounded intervals,
target sequence lengths/hashes, and agreement between row counts and metadata. Do not modify
historical bundles to add derived fields. Report malformed data using existing domain exceptions.

### C1: identity

Use `<accepted_target_id>/<rank>` within a result; the full identity is bound to result ID and
metadata checksum. `_TARGET_ID` excludes `/`, so the pair has an unambiguous separator. Reject
duplicates instead of renumbering. The engine prints `i + 1` separately for each invocation's
`sortedOutput`; the adapter invokes it separately for each target. Test this invariant on both
profiles and revalidate the existing Phase 0 bundles with the implementation under test.

Do not parse identity from GFF feature IDs or display names. `_guide_gff3_bytes` uses positional
`guide-000001` IDs and `<target_id> guide <rank>` names. Rank is not a portable identity across runs;
attempting to reopen a saved selection against another result/checksum is an error.

### C2: coordinates

The library uses target-local zero-based half-open intervals. Retain `target_location` as engine
provenance. GFF conversion remains `[start, end)` to `[start + 1, end]`, documented in
`docs/output-conventions.md`. Target-local coordinates are not whole-genome coordinates, even when
an uploaded sequence was extracted from a genome on the reverse strand.

### C3: PAM, spacer, and cut positions

Establish the mapping from the vendored engine plus its applied local patch, then lock it down with
independent expected-output tests. Relevant sources are `Guide.__init__`, `Guide.__str__`,
`Cpf1.__str__`, `eval_CPF1_sequence`, `eval_CRISPR_sequence`, the `args.guideSize` initialization,
and `src/crispr_drawer/guides.py`'s adapter and parser. The local scoring patch must be considered,
not only the unpatched vendor file. Do not infer semantics from sequence length alone.

Source reading supports the following mapping to be verified. Let `[s,e)` be the published guide
interval and `p` the recorded PAM length. The printed target sequence is in guide orientation and
contains both PAM and spacer; the engine adds PAM length to the requested spacer length.

| Profile | Strand | PAM interval | Spacer interval | Spacer from printed sequence |
|---|---|---|---|---|
| cpf1 | + | `[s,s+p)` | `[s+p,e)` | remove prefix PAM |
| cpf1 | - | `[e-p,e)` | `[s,e-p)` | remove prefix PAM |
| cas9 | + | `[e-p,e)` | `[s,e-p)` | remove suffix PAM |
| cas9 | - | `[s,s+p)` | `[s+p,e)` | remove suffix PAM |

Return a small geometry value containing the two intervals, oriented PAM and spacer strings, and
cut information. Validate the printed sequence against the corresponding target slice or reverse
complement, PAM against the recorded IUPAC pattern, and spacer length against recorded parameters.
Both profiles and both strands need non-palindromic test examples. Never reverse-complement an
already guide-oriented spacer a second time during construct assembly.

Cut positions require separate evidence. `cutcoords.json` currently stores guide starts, lengths,
and display tiers; its name does not establish cleavage positions. The Cas9 inDelphi code contains
a cut assumption in a separate scoring path, which is not automatically a contract of our exposed
profiles. Trace the supported execution paths before adopting any offset. If a profile has no
engine-supported cleavage definition, return unavailable cut information with an explicit reason,
document that result, and omit its cut marker. Do not substitute a midpoint or invent a single
cut for a staggered event. Known cuts, if supported, use interbase coordinates, not base intervals.

C3 is complete only when the profile/strand mapping and availability of cut information have a
documented source trace and passing tests. Any disagreement with existing bundle semantics must
be reported before implementation changes those semantics.

## C4: manual selection and durable records

Proposal: named selection records, with no implicit default record. Display names need not be
unique; generated selection IDs identify records. One record belongs to exactly one result.

Proposed `crispr-drawer/guide-selection/v1` fields:

| Field | Meaning |
|---|---|
| `schema_version` | Exact supported selection schema |
| `selection_id` | Generated safe identifier used as filename |
| `name` | Nonempty bounded display name |
| `result_id` | Immutable source result |
| `run_metadata_sha256` | SHA-256 of exact source metadata bytes |
| `max_guides_per_target` | One positive integer cap applied separately to every target; booleans rejected |
| `guide_ids` | Unique canonical IDs, serialized in source TSV order |
| `created_at`, `updated_at` | UTC timestamps; creation preserved during updates |

An empty selection can be saved; each target may have any count up to the common cap. Add/remove
operations validate IDs against the loaded result. Adding an already-selected ID is a no-op;
adding above a target's cap or lowering the cap below any target's current count is an error that
leaves state unchanged. A full target does not block additions to another target. Deselecting is
always possible. Track and table will call these same library operations. Partial or unequal
per-target counts remain valid for saving and table export; construct completeness is checked in C6.

On load/save/export, validate schema, types, identifiers, uniqueness, cap, timestamps, matching
result identity/checksum, and existence of every guide. No partial load, silent truncation, or
reassignment by rank. A missing source result is an error for a saved JSON selection. Reuse of
self-contained exported tables for assembly is a separate C6 input, not a fallback around C4.

Implement this in `src/crispr_drawer/selections.py`. Store records at
`CRISPR_DRAWER_SELECTIONS/<selection_id>.json`, default `/selections`. Add a durable Compose
`selections` volume and `CRISPR_DRAWER_SELECTIONS_MOUNT` override. Keep the optional fourth field
unset for existing three-argument `StorageConfig` construction. Resolve its `/selections` default
and validate non-overlap with the existing roots when selection storage is used. An unused default
must not invalidate existing commands whose three roots happen to lie under `/selections`.
Create/access the new root only for selection operations. Explicitly configured roots must be
validated before use; no selection read/write may operate on overlapping roots.

Write complete canonical JSON to a same-directory temporary file before atomic replacement.
For updates, require the checksum of the record the caller loaded and compare under a filesystem
lock shared by CLI/UI writers; reject stale edits. Use one persistent `.selections.lock` file under
the selection root for all selection writes, never the JSON file that atomic replacement changes.
Do not replace or remove the lock file during saves. Check safe regular paths and refuse symlinks.
Do not reuse immutable bundle publication as a mutable-record store or add a database. Preserve
the old record on validation or write failure.

## C5: scores

Preserve the published score label and exact text. Parse `NA` as unavailable, and `0.00` as zero;
reject malformed or nonfinite numeric scores. Do not calibrate, re-score, or rank automatically.
Keep mismatch-count strings such as `>=...` intact. The user sees model scores, not editing
probabilities. Long/wide conversion and import must preserve these distinctions.

## C6: selected tables, scaffolds, and construct exports

Implement serializers and table import in `selection_exports.py`, and scaffold parsing/assembly
in `constructs.py`. Use standard-library CSV/FASTA handling and existing serializers where suitable;
no pandas, frontend dependency, or general template language is required.

### Selected tables

Offer three explicit layouts. Sorting or filtering the UI never changes exported membership/order.

| Layout | Contents and ordering |
|---|---|
| `original` | Original `guides.tsv` header and selected row field values, in original file order |
| `long` | One row per selected guide, in source order, with provenance, derived spacer, and slot ordinal |
| `wide` | One row per selected target, in submitted target order, with numbered guide field groups |

Proposed long columns: `schema_version`, `result_id`, `run_metadata_sha256`, `selection_id`,
`selection_name`, `max_guides_per_target`, `target_order`, `target_id`, `original_fasta_id`, `guide_order`,
`guide_id`, `rank`, `target_sequence`, `spacer_sequence`, `pam_sequence`, `enzyme`, `pam_pattern`,
`guide_length`, `target_start_0`, `target_end_0`, `strand`, `gc_percent`, `self_complementarity`,
`score_label`, `score`, and `off_targets_mm0` through `off_targets_mm3`.

`guide_order` is a one-based ordinal within a target, derived from original file order. In wide
form, keep the provenance and target fields once, add `selected_count`, and prefix each per-guide
field with `guide_1_`, `guide_2_`, etc. Use groups up to the maximum selected count in the export;
unused groups for smaller selections are empty, not `NA`. `NA` within an occupied group still means
an unavailable score. No user-controlled slot reorder is proposed in Phase 1.

Include only targets with selected guides in these tables; a JSON provenance sidecar lists all
source target IDs, status, and selected counts, making zero-guide and unselected targets visible
without pretending they are selected rows. Empty selections produce header-only tables and the
sidecar. The `original` layout is the compatibility export; reusable assembly imports support the
versioned long/wide layouts, not arbitrary CHOPCHOP TSV dialects.

### Scaffolds and assembly

Proposal: accept multiple named scaffold files, each an ordered multi-FASTA. Fragment headers are
identifiers, and record order defines assembly order. Each file must have at least one nonempty
fragment, with unique record IDs and valid DNA IUPAC characters; normalize sequence case and whitespace.
Represent optional end slots explicitly, not through empty FASTA records. Reject empty records
with an explanation pointing to the leading/trailing slot options.
Use explicit input-size limits and safe unique scaffold IDs. Preserve the exact input SHA-256 and
ordered normalized fragments in export provenance. Do not infer fragment order from filenames.

Each scaffold has independent boolean `leading_slot` and `trailing_slot` options, both default
false. For N fragments the slot count is `N - 1 + leading_slot + trailing_slot`. Four fragments
therefore accept three guides by default, four with either end slot, and five with both. Preserve
these options and the effective slot count in provenance; the FASTA hash alone does not identify
an assembly configuration. A leading slot precedes fragment 1; a trailing slot follows fragment N.
Assign spacers to all enabled slots in assembly order, using the target's source-table guide order.
One fragment supports `spacer_1 + fragment_1` with a leading slot, `fragment_1 + spacer_1` with a
trailing slot, or `spacer_1 + fragment_1 + spacer_2` with both. With neither option it has zero
slots and cannot match a positive configured guide count, so construct export rejects it.

For each selected target and each supplied scaffold, the default assembly is:

`fragment_1 + spacer_1 + fragment_2 + spacer_2 + ... + fragment_N`

Use C3's spacer sequence, never the raw target-sequence field by accident. For owned result bundles,
derive PAM position/pattern from profile and metadata, not an editable global trimming toggle.
Require a verified, nonempty spacer; a PAM mismatch is an error, not permission to insert the
untrimmed sequence. Custom external table formats and manual PAM overrides are out of this draft's
scope; review may request them explicitly.

Each selected target must have exactly `max_guides_per_target` guides, and each supplied scaffold
must have exactly that many effective slots. Thus every construct contains one target and the same
number of spacers. Validate the whole request before writing output and identify all incomplete
targets and scaffold count mismatches. Never pad, truncate,
duplicate a guide, skip a requested combination, or generate combinations automatically. Targets
with no selected guides generate no construct. Empty selections cannot generate constructs.

Selecting fewer than the per-target cap is valid for saving and table export. Construct export
requires completing every selected target to the configured count or explicitly removing that
target's picks. Lowering the common count is also possible if no target then exceeds it. Scaffold
fragment counts may differ, provided their effective slot counts agree after the end-slot options.
For example, four fragments with both end slots and six fragments with neither both fit five guides.

Export `constructs.csv` and `constructs.fasta` together. One row/record per target/scaffold pair;
order is submitted target order, then supplied scaffold order. Use deterministic collision-free
construct IDs (numbered records) and put target/scaffold names in CSV columns and FASTA descriptions.
CSV includes construct ID, target ID, scaffold ID, ordered guide IDs, length, and full sequence.
FASTA uses the same IDs/sequences and the repository's fixed wrapping convention. Add canonical
JSON provenance with source selection or imported-table hash, source result claims, scaffold
hashes/fragments, end-slot options, effective slot counts, slot assignments, normalization/PAM
rules, and output checksums.

### Reuse a prior table with new scaffolds

Provide an assembly entry point taking an exported long or wide table plus scaffold files. This
does not invoke the engine or reopen the picker. Parse explicit schema and slot ordinals, rather
than relying on spreadsheet row order. Validate a single source selection identity, consistent
provenance/per-target cap, per-target counts within that cap, unique IDs and target ordinals,
contiguous guide ordinals, complete wide groups,
finite/NA scores, DNA sequences, and agreement of spacer/PAM/length with profile and full target
sequence. Reject partially specified or contradictory rows.

The table is self-contained, so assembly may proceed without the original result directory.
Its claimed source result/checksum are provenance, not proof that the bundle was revalidated.
Mark export provenance `input_kind: imported_selection_table`, hash the exact imported bytes, and
do not create a checksum-verified C4 selection from it. Bundle-based assembly uses
`input_kind: saved_selection` and performs C4 validation. No upload is silently treated as trusted
merely because it contains a checksum. Both paths call the same assembly function and must produce
identical construct sequences for an unchanged exported selection and scaffold set.

### CLI surface

Keep `guides design` unchanged. Proposed additional commands:

```text
crispr-drawer guides selection save --result-id RESULT --name NAME --max-guides-per-target N [--guide-id TARGET/RANK ...]
crispr-drawer guides selection inspect SELECTION_ID
crispr-drawer guides selection export SELECTION_ID --layout original|long|wide --output-dir NEW_DIRECTORY
crispr-drawer guides assemble --selection-id SELECTION_ID --scaffold NAME=FILE [--scaffold NAME=FILE ...] --output-dir NEW_DIRECTORY
crispr-drawer guides assemble --selection-table FILE --scaffold NAME=FILE [--scaffold NAME=FILE ...] --output-dir NEW_DIRECTORY
```

`save` creates a named record; repeated saves can create independent named sets. The library also
supports guarded updates for Phase 2, without requiring a CLI mutation command in this phase.
Both `assemble` forms accept repeatable `--leading-slot NAME` and `--trailing-slot NAME` options,
referring to names supplied by `--scaffold NAME=FILE`. Reject unknown names; unspecified options
default false. These options change assembly configuration, never selection membership or cap.
Assembly source options are mutually exclusive. Export directories must be outside all immutable
bundle trees and must not already exist. Stage/validate the entire export before final publication;
refuse overwrite and propagate expected failures through the existing CLI error convention.

## Implementation sequence and affected files

1. **Reader and geometry (C1–C3, C5).** Add `guide_results.py`, source-trace documentation in
   `docs/output-conventions.md`, and focused reader/geometry tests. Verify supported profile/strand
   cases against engine behavior. Do not change vendor files or existing published schemas.
2. **Selection (C4).** Add `selections.py` and tests. Update `config.py`, `Dockerfile`,
   `compose.yaml`, `.env.example`, and their configuration/container tests for `/selections`.
   Update `scripts/verify-m0.sh` only where the extra bind-mount variable is required by its
   existing Compose contract check. Do not refactor container or CI configuration.
3. **Exports and CLI (C6).** Add `selection_exports.py`, `constructs.py`, their tests, and CLI
   handlers/tests. Add `docs/guide-selections.md` and small long/wide/scaffold examples. Update
   README storage/CLI examples and link the new selection contract from `docs/guide-results.md`.
   Update the architecture storage description only when the fourth root lands. Also update
   `docs/operations.md` for the fourth mount, configuration, UID/GID requirements, and backup of
   durable selections alongside genomes/results.

All adapters call the library; parsing, limits, sequence derivation, and assembly stay out of UI
code. Keep one writer in this checkout. Review assignments are read-only; parallel implementation,
if explicitly commissioned later, requires separate worktrees and scoped ownership through Paseo.

## Verification and acceptance

Use the repository's Docker `test` target built from the implementation revision. No host package
installation is needed. Record image revision/ID and exact commands. Run new unit tests and the
existing unit suite, relevant real-engine integration tests, lint/type checks, and the Compose
contract checks affected by the fourth root. Full browser acceptance belongs to Phase 2.

Required cases:

- Both profiles/strands, target-edge intervals, aliases, positive and duplicate ranks, out-of-bounds
  rows, corrupt inventory/checksums, malformed TSV, unknown profile, and missing/mismatched PAM.
- Missing score versus numeric zero, published precision, and mismatch-count strings survive load,
  selection, long/wide conversion, and table reimport.
- Two targets each reach the same cap independently (e.g. three each, six total); adding beyond
  either target's cap fails without mutation and does not block the other; duplicate add is harmless;
  fewer/zero selected guides save correctly; reopening excess, unknown IDs, changed metadata, or
  unsupported schema fails. Include empty CLI save/reopen and overlapping independent writers
  contending across JSON replacement, not only sequential stale-save attempts. The stable lock
  must ensure a stale writer cannot overwrite a newer record.
- Existing three-root configurations remain valid for unrelated commands when an unused default
  `/selections` would overlap them; a selection operation must reject that overlap before use.
- Export ignores selection click order, active target, table sorting, and filters. Original selected
  field strings/order are preserved. Long/wide round trips retain identity and slot order; use
  unequal per-target counts, omitted targets, and reordered import rows to exercise empty groups
  and explicit ordinal handling.
- A hand-computed example with distinct fragments/spacers proves concatenation and PAM exclusion;
  two targets and two scaffolds produce exactly four correctly labelled constructs. Minus-strand
  spacers are not reversed twice. Scaffold changes leave the selection unchanged.
- Four fragments give three slots by default, four with leading-only or trailing-only, and five
  with both. Verify exact guide placement in all four configurations and record options in
  provenance. Scaffolds with differing fragment counts but equal effective slot counts can share
  a selection. Reject empty FASTA records, unknown option names, unequal effective slot counts,
  and incomplete selected targets; tables still export partial selections. No mixed-target arrays.
- Hand-computed single-fragment cases verify leading-only, trailing-only, and both-end insertion
  with matching configured counts of one, one, and two. Reject a single fragment with neither
  end slot for a positive configured count, and reject files containing no fragments.
- New scaffolds plus an exported long/wide table work with the source result directory unavailable;
  provenance identifies imported input. Missing slots, incomplete wide groups, duplicate identities,
  conflicting metadata, invalid DNA, empty inserts, and all count mismatches reject the operation.
- Partial export/write failures leave no published complete-looking output and do not alter source
  results or saved records. Verify source bundle hashes before and after the acceptance flow.

Revalidate copies of the existing Phase 0 results with the current implementation. Their exact
source paths are in `HANDOFF-2026-10-22-astra.md` section 4; older measurement logs do not certify a
new revision. Preserve the failed target in the reader and choose selected guides on both strands
from more than one successful target. No new biological search is needed merely to reopen them.

Before the first verification/probe command, create a unique run directory under
`/home/qbk/qbk-code/tmp/` with `RUN.txt` containing exact commit, dirty status, UTC start, and purpose.
For a dirty implementation also save the diff and untracked source inventory. Keep commands/logs,
input hashes, source-trace report, test outputs, selection JSON, long/wide tables, constructs, and
provenance there. Give each pytest invocation a fresh preserved base directory; do not reuse one
that pytest would clear. Run containers with the host UID/GID for evidence writes, and override the
entrypoint when reading preserved results so startup cleanup does not touch their roots.

The implementation handoff must list the actual absolute paths to `RUN.txt`, build/test logs,
geometry evidence, selected tables, constructs, provenance, and a short acceptance report. Do not
cite uncreated example paths or stale artifacts as evidence. Preserve fresh evidence and all
existing Docker volumes/images; no cleanup/pruning is part of this work.

## Review before implementation

Review the concrete proposals here: named records without a default, source-order array slots,
one array per selected target per scaffold, strict slot matching to the common per-target count,
independently enabled leading/trailing scaffold slots,
profile-derived spacer-only inserts, and self-contained versioned table reuse. Reviewer should
check both the source trace and the distinction between verified saved selections and imported
table provenance. Resolve any findings in this plan before implementation starts.

The user selected Opus 5.5 high and gpt-6.1-sol xhigh fast. Opus agent
`d835f815-fd08-46e4-a976-f1b42b4af9c8` was immediately blocked by a `[bio]` safeguard and produced
no review. Sol agent `5553e6b2-c857-457d-a9cf-650f2d2f4fd3` returned **ready with nonblocking
issues**, supporting the source-based C1/C3 mapping and the contract boundaries.

The reviewed snapshot is preserved at:
`/home/qbk/qbk-code/tmp/crispr-phase1-reviews-20261022T195800Z/inputs/PHASE-1-PLAN.md`
(SHA-256 `b7661ddbf7290c69d59d8bacc181e0180fcb3329581a0bc424818ab0b2a2a069`).
The complete review is preserved in that run's `SOL-REVIEW.md`, with the exact base commit and
input hashes. It applies to that snapshot, not automatically to subsequent edits.

Coordinator corrections from that review: lazy resolution/validation of the unused fourth root,
operations/backup documentation, optional guide arguments for empty CLI saves, and a persistent
lock file with a true overlapping-writer test. Sol's second review confirmed all four corrections.

The user answered both product questions after review: one target per construct with a common
spacer count, a per-target cap replacing the earlier global cap, and explicit optional leading
and trailing scaffold slots (four fragments default to three guides, with up to five). These
rulings are incorporated in C4/C6, the CLI, provenance, and acceptance cases. Partial selections
remain saveable and table-exportable; construct export requires the configured count. Sol's second
review confirmed these rulings were propagated consistently. Named sets, source-table
slot order, profile-derived spacers, and versioned long/wide import remain planning choices rather
than additional user rulings.

The same Sol agent re-reviewed with Ponytail FULL and the change-review skill. Its full report is:
`/home/qbk/qbk-code/tmp/crispr-phase1-ponytail-review-20261022T205803Z/SOL-REVIEW.md`.
The reviewed plan is that run's `inputs/PHASE-1-PLAN.md`, SHA-256
`2d6da7fc617ba0a23762ae578e0e39d8d944cddc18eb1c3a3d6d682942da1790`, on the same base commit.
Verdict: **ready for Phase 1 implementation with one nonblocking issue**. The only finding was
the inherited two-fragment minimum, which rejected valid single-fragment end-slot assemblies.
On 2026-10-23 the user authorized the fix: accept one or more nonempty fragments, retain exact
effective-slot matching, and add single-fragment acceptance cases. Those changes are incorporated
above; this final targeted correction has not had a third independent review. No known planning
blocker remains. Implementation must still establish the source trace and pass the listed tests.
The planning reviews above did not execute tests or produce new Phase 0 measurements.

## Implementation completion — 2026-10-23

Sol (`gpt-6.1-sol`, xhigh, fast, Ponytail FULL), agent
`e9af19ef-3f09-422d-9656-a8874096c77a`, implemented C1–C6 over plan commit
`e82edeb048e76b7787103828b591554e58586f84`. The implementation includes the library, CLI,
documentation/examples, durable selection storage, and tests. Phase 2 UI work has not started.

New Opus 5.5 high reviewer `58f5b69e-3c54-42e1-a05d-7b385ccae3f8` was blocked by a provider
safeguard and produced no review. Authorized fallback Astra (`gpt-6-astra`, xhigh), agent
`5c59f426-1638-4180-ab7a-e810e0be0186`, reviewed all 24 changed/new files and found two defects:
a backward clock adjustment could persist an unreadable selection, and oversized imported
integers could escape domain-error handling. Sol fixed both and added three regression cases;
Astra's closure verdict was **Ship Phase 1**, with no remaining findings.

Exact handoffs and review reports:

- Initial implementation and real-data acceptance:
  `/home/qbk/qbk-code/tmp/crispr-phase1-implementation-20261023T003700Z/final-after-env-fix/ACCEPTANCE.md`
- Independent implementation review:
  `/home/qbk/qbk-code/tmp/crispr-phase1-code-review-20261023T005158Z/ASTRA-REVIEW.md`
- Final corrected implementation, image identity, and all check paths:
  `/home/qbk/qbk-code/tmp/crispr-phase1-review-fixes-20261023T010146Z/HANDOFF.txt`
- Corrected source inventory:
  `/home/qbk/qbk-code/tmp/crispr-phase1-review-fixes-20261023T010146Z/source-corrected-hashes.json`
- Independent closure review:
  `/home/qbk/qbk-code/tmp/crispr-phase1-code-review-20261023T005158Z/closure/ASTRA-CLOSURE-REVIEW.md`

Corrected application code passed 181 tests; the opt-in NCBI test was skipped and the UID-specific
test passed separately. A later test-only lint cleanup was followed by all three regression cases,
Ruff, and mypy on the final image. Application hashes match between the full-suite and final images.
Earlier real-data, Compose/security, and engine-geometry checks apply to the pre-fix snapshot;
they were not rerun or relabelled as fresh evidence of the corrected tree. Two legacy KIM precision
failures reproduce identically on the unchanged base; no scientific code or tolerances changed.

These artifacts record a dirty tree over `e82edeb`, not a later commit. The coordinator checked
all 402 corrected source hashes before preparing the implementation commit; the only subsequent
changes were these completion notes in this plan and `BRIEF.md`. No new runtime verification is
claimed for those documentation-only changes. Preserve the source inventories when interpreting
the historical evidence. The next task is a separate Phase 2 plan and review.
