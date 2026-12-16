# Manual guide selections and constructs

The library and CLI contracts also back the [NiceGUI picker](guide-picker.md). No automatic ranking,
spacing constraint, or cross-result migration is applied. A common positive
`max_guides_per_target` caps every target independently: three picks on each of two targets is six
picks total. Partial, unequal, and empty selections can be saved and exported as tables.

The CLI examples below run inside the application container. See the
[container shell and input mount instructions](reference.md#command-line-reference)
before using them. Paths such as `/scratch` and `/inputs` refer to container paths.

## Read and select

As ruled by the user on 2026-10-23, `guide_results.load_guide_result(directory)` reads only canonical
metadata, target FASTA, guide/warning tables and declared optional annotation. It checks schema,
directory identity, regular-file/symlink restrictions and consumed-file sizes/checksums from the
bytes already read, then checks profile, score column, ranks, counts, sequences, aliases and geometry. It
returns targets in submitted order (including failed and successful zero-guide targets), exact
TSV field strings in file order, typed `GuideRow` values, derived geometry, and categorized warnings.
Engine warnings remain warnings; they do not change target status.

Whole-tree inventory walks, unrelated raw/JBrowse files and archive decompression are reserved for
publication or an explicit `guide_exports.validate_guide_result_tree(directory)` audit. Normal load,
restore, save, reopen and export do not audit the entire bundle. Saved records still bind to exact
metadata bytes and use revision checksums under the persistent lock. Corruption in consumed files
is rejected; unrelated payload corruption is detected by explicit audit, not picker browsing.

Canonical guide IDs are `<accepted_target_id>/<positive_rank>`, scoped to the exact result ID and
SHA-256 of `run_metadata.json`. Ranks need not follow coordinates and cannot identify guides across
runs. GFF3 feature IDs and display names are not guide identities. Coordinates are target-local
zero-based half-open intervals, including on reverse-strand genome extracts. See
[the geometry source trace](output-conventions.md#guide-geometry-source-trace).

`GuideSelection.create(result, name, cap, guide_ids=())`, `.add(result, guide_id)`,
`.remove(result, guide_id)`, and `.with_cap(result, cap)` return immutable selection values.
Duplicate addition is harmless; an invalid ID or excess count raises without changing the original
state. Guide IDs serialize in original table order, independent of click order or any future UI
sorting/filtering. Lowering the cap must leave every target within it.

## Durable JSON

`SelectionStore(StorageConfig(...))` stores `<selection_id>.json` under
`CRISPR_DRAWER_SELECTIONS` (default `/selections`). The fourth `StorageConfig` field defaults to
`None`; its default root is resolved and checked for nonoverlap only by selection operations.
Explicit fourth roots are checked with other roots. Reads do not create the root. Records never
live in a result bundle. All records are shared by operators who can reach this unauthenticated app.

Schema `crispr-drawer/guide-selection/v1` has exactly these fields:

| Field | Contract |
|---|---|
| `schema_version` | Exact supported schema string |
| `selection_id` | Generated safe lowercase ID; filename identity |
| `name` | 1–200 printable characters, not whitespace-only; names may repeat |
| `result_id`, `run_metadata_sha256` | Exact immutable source identity |
| `max_guides_per_target` | Positive integer, never boolean |
| `guide_ids` | Unique known canonical IDs in original TSV order; may be empty |
| `created_at`, `updated_at` | UTC `Z` timestamps, update not earlier than creation |

`store.save(selection)` creates a record. `store.load(id)` returns a `LoadedSelection` containing
the validated selection, source result, and record checksum. Updates require
`store.save(edited, expected_sha256=loaded.record_sha256)`. A persistent `.selections.lock` is held
across comparison and atomic JSON replacement. Validation/stale/write failures preserve the old
record. Symlink roots, records, and locks are refused. Creation and source identity cannot change.
Missing source results and metadata mismatches reject reopen/export; no silent recovery is applied.

`store.discover()` returns structural summaries and per-file issues without loading source bundles.
It refuses malformed names and symlinks. A missing root is an empty list; an unreadable root is an
error. Reopening always performs the full source validation above.

```bash
crispr-drawer guides selection save --result-id example --name "Manual set" \
  --max-guides-per-target 2 --guide-id target-a/1 --guide-id target-a/4
# Omitting all --guide-id options saves an empty set.
crispr-drawer guides selection inspect SELECTION_ID
crispr-drawer guides selection export SELECTION_ID --layout original --output-dir /scratch/original
crispr-drawer guides selection export SELECTION_ID --layout long --output-dir /scratch/long
crispr-drawer guides selection export SELECTION_ID --layout wide --output-dir /scratch/wide
```

Every export directory must be new, with a safe lowercase basename (1–64 letters/digits/dots/
underscores/hyphens), outside genome/result storage and immutable bundle trees. The entire export
is staged and checksum-validated before publication; existing directories are never overwritten.
Expected errors print `error: ...` and return CLI status 2.

## Tables

All layouts write `selected-guides.tsv` and canonical `provenance.json`. The sidecar includes the
selection, exact saved-record checksum, output checksum, and every source target's ID, status,
diagnostic, guide count, and selected count. Unselected and failed targets have no table rows.
Empty selections yield header-only tables plus the sidecar; they cannot assemble constructs.

`original` retains the original `guides.tsv` header, selected field values, and source row order.
New result bundles have separate `spacer_sequence` and `pam_sequence` columns; an `original`
export from an older bundle retains its combined `target_sequence` column.
`long` uses schema `crispr-drawer/selected-guides-long/v1` and these columns in order:

```text
schema_version result_id run_metadata_sha256 selection_id selection_name max_guides_per_target
target_order target_id original_fasta_id guide_order guide_id rank spacer_sequence
pam_sequence enzyme pam_pattern guide_length target_start_0 target_end_0 strand gc_percent
self_complementarity score_label score off_targets_mm0 off_targets_mm1 off_targets_mm2 off_targets_mm3
```

`target_order` is the submitted target's one-based ordinal (gaps for omitted targets are allowed).
`guide_order` is contiguous, one-based within each selected target, following source TSV order.
`spacer_sequence` excludes the PAM; `pam_sequence` contains the actual PAM bases. Both are
guide-oriented on either strand. Coordinates span the full spacer-plus-PAM interval.
`guide_length` is spacer length. `score_label` names the recorded model; `score`
preserves its exact published text. `NA` is unavailable; `0.00` is a genuine zero. Scores are not
editing probabilities. Mismatch strings such as `>=300` remain exact.

`wide` uses schema `crispr-drawer/selected-guides-wide/v1`. It keeps the first nine long columns
(through `original_fasta_id`), adds `selected_count`, then repeats all remaining fields as
`guide_1_<field>`, `guide_2_<field>`, etc., through the largest selected count in the export.
Unused groups are entirely empty; occupied groups must be complete, with `NA` allowed for scores.
Rows follow submitted target order. No arbitrary CHOPCHOP/spreadsheet dialect is accepted.

`selection_exports.import_selection_table(path)` supports these exact long/wide schemas, within
20 MB by default. It validates one source identity/cap/profile, unique target/guide identities and
ordinals, complete groups, finite/NA scores, mismatch counts, DNA, coordinates, and agreement of
spacer/PAM lengths and the recorded PAM pattern. Older long/wide tables containing the additional
`target_sequence` field are also accepted and checked against the split sequences.
Import order is defined by explicit
ordinals, so rows may be reordered. It does not have the original target reference and cannot
independently verify source claims or target-slice agreement. It never creates a verified saved
selection. Assembly provenance records `input_kind: imported_selection_table`, exact input hash,
`source_verified: false`, and the claims. Saved-selection assembly instead uses
`input_kind: saved_selection` after C4 source validation.

## Scaffolds and assembly

Each named scaffold is an ordered multi-FASTA with one or more nonempty fragments. Fragment IDs
must be unique and safe; sequences accept DNA IUPAC, remove whitespace, and normalize to uppercase.
Defaults allow 2 MB and 1,000 fragments per file. Scaffold IDs use the same safe lowercase form
as export basenames. Empty records are errors; optional ends are represented with explicit options.

N fragments give N−1 internal insertion slots. Independently enable a leading slot before fragment
1 or a trailing slot after fragment N. Four fragments have three slots normally, four with either
end, five with both. One fragment supports leading-only, trailing-only, or both ends (one, one, or
two spacers); neither end gives zero slots and fails the positive configured count.

Each selected target must have exactly the configured count; every requested scaffold must have
exactly that many effective slots. Validation reports incomplete targets and scaffold count
mismatches together. Different fragment counts may work with different end options. Zero-selected
targets generate no construct. An empty selection is rejected. No padding, truncation, mixed-target
arrays, or automatically generated combinations are used. Each target's ordered guides are applied
to every supplied compatible scaffold, in supplied scaffold order.

```text
internal only:  fragment_1 + spacer_1 + fragment_2 + ... + fragment_N
leading only:  spacer_1 + fragment_1 + spacer_2 + ... + fragment_N
trailing only: fragment_1 + spacer_1 + ... + fragment_N + spacer_N
both:          spacer_1 + fragment_1 + ... + fragment_N + spacer_(N+1)
```

Use `constructs.read_scaffold(...)` and `assemble_constructs(table, scaffolds, destination, storage)`
from the library. `selection_exports.selection_table(loaded)` revalidates the saved selection's
source before preparing the common assembly input. Both saved and imported paths call the same
assembler. Inserts are already guide-oriented spacers, with profile-derived PAM excluded; minus
strands are never reversed twice and mismatching PAMs are errors.

```bash
crispr-drawer guides assemble --selection-id SELECTION_ID \
  --scaffold first=/scratch/first.fasta --scaffold second=/scratch/second.fasta \
  --leading-slot second --trailing-slot second --output-dir /scratch/assembled
crispr-drawer guides assemble --selection-table /scratch/long/selected-guides.tsv \
  --scaffold new=/scratch/new.fasta --output-dir /scratch/reassembled
```

Source options are mutually exclusive; unknown end-option names fail. Scaffolds remain independent
of saved membership/count. Outputs are `constructs.csv`, `constructs.fasta`, and `provenance.json`.
Deterministic numbered IDs identify one target/scaffold pair each. CSV has `construct_id`,
`target_id`, `scaffold_id`, semicolon-separated ordered `guide_ids`, `length`, `sequence`. FASTA
uses the same IDs/sequences, 60-base wrapping, and target/scaffold descriptions. Provenance includes
source identity or imported claims/hash, exact scaffold input hashes, normalized ordered fragments,
end options, effective slot counts, each guide-to-slot assignment, normalization/insert rules,
and output hashes.

Small [long](../examples/guide-selections/long.tsv),
[wide](../examples/guide-selections/wide.tsv), and
[scaffold](../examples/guide-selections/scaffold.fasta) examples use explicitly fictional source
claims. To use them, follow the [container shell instructions](reference.md#command-line-reference)
with `INPUTS="$PWD/examples/guide-selections"` set on the host from the repository root.
The shell then sees that directory at `/inputs`. Either table can assemble without
an existing result bundle.

```bash
crispr-drawer guides assemble --selection-table /inputs/long.tsv \
  --scaffold example=/inputs/scaffold.fasta --output-dir /scratch/example-long
crispr-drawer guides assemble --selection-table /inputs/wide.tsv \
  --scaffold example=/inputs/scaffold.fasta --output-dir /scratch/example-wide
```
