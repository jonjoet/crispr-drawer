# Guide-result bundle contract

Completed guide bundles can be reopened without rerunning searches using
`guide_results.load_guide_result`. [Guide selections](guide-selections.md) documents canonical
result-scoped guide IDs, separate saved records, selected tables, and construct assembly.

A successful `guides design` call publishes one immutable `/results/<result-id>/` directory only
after its copied staging tree validates. The result ID is a 1–64 character lowercase stable ID; an
existing final directory is never replaced.

## Files

| Path | Purpose |
|---|---|
| `inputs/submitted-targets.fasta` | Exact submitted FASTA bytes for provenance |
| `targets.fasta`, `targets.fasta.fai` | Normalized target-local JBrowse reference and index |
| `guides.tsv` | Combined table with separate spacer/PAM columns and zero-based half-open coordinates |
| `guides.gff3` | One-based inclusive guide features on target sequences only |
| `annotation.gff3` | Optional submitted plain GFF3, preserved byte-for-byte |
| `warnings.tsv` | Per-target engine warnings and failures |
| `raw/<target>/` | Per-target FASTA, engine/public ID mapping, argv, config, stdout/stderr, execution data, and engine files |
| `config.json` | Portable relative-path JBrowse 2 configuration |
| `local.template.jbrowse` | Desktop-local configuration template |
| `resolve-local.sh`, `.ps1`, `.cmd` | Dependency-free local-path resolvers/Windows launcher |
| `README.html`, `README.txt` | Bundle launch and scope notes |
| `run_metadata.json` | Canonical run/provenance record and checksummed artifact inventory |
| `<result-id>.jbrowse.zip` | Deterministic downloadable copy under one bundle-directory prefix |

`guides.tsv` writes `spacer_sequence` and `pam_sequence` in place of the former
`target_sequence` column. Both contain the actual guide-oriented sequence, including for minus
strand guides; `pam_sequence` is not the configured IUPAC pattern. The split uses the recorded
profile (prefix PAM for Cpf1, suffix PAM for Cas9) and PAM length. Coordinates still span the
full spacer-plus-PAM interval. Raw engine files and GFF3 retain the full oriented sequence.
The reader also accepts existing bundles with the former `target_sequence` header.

`run_metadata.json` uses schema `crispr-drawer/guide-run/v1`. It records creation time, exact input
hashes, accepted aliases, selected immutable genome manifest hash, enzyme/scorer parameters and
window layout, per-target status/count/error, coordinate and score semantics, JBrowse roles, and an
inventory of every payload file except the metadata and ZIP themselves. Publication validation
checks that inventory, every size/SHA-256, canonical JSON bytes, all portable JBrowse URIs, and every
ZIP member against the source file bytes.

## Annotation aliases

Without annotation, FASTA IDs are unchanged. For one FASTA record and one unambiguous GFF3 sequence
ID, a differing GFF3 ID becomes the accepted target ID before guide design; the original FASTA ID is
recorded as an alias. The accepted ID therefore appears consistently in public guide TSV,
guide GFF3, reference FASTA/FAI, and metadata. A multi-record annotation must use exactly the FASTA
ID set; no positional or similarity-based mapping is attempted.

The pinned engine cannot parse colons in its target IDs. For such IDs only, the adapter submits an
internal `drawer_target_<ordinal>` name and restores the accepted ID in parsed rows and public
`target_location` strings. This does not change reference FASTA IDs, reader IDs, guide/selection
IDs or the annotation alias rule above. Each raw target directory contains `target-id-map.json`
with `engine_target_id` and `target_id`; `target.fasta` and raw stdout retain the engine name.
Raw directory names include input ordinals, keeping IDs such as `part:1` and `part_1` separate.

## Opening JBrowse

The ZIP is a result directory, not a copy of the JBrowse application. For JBrowse Web, serve the
extracted directory over HTTP and select `config.json`. Every URI is relative. For JBrowse Desktop
4.3.0, run `./resolve-local.sh` on Linux or double-click `resolve-local.cmd` on Windows, then open the
generated `<result-id>.local.jbrowse`. The resolver is safe to repeat when output is identical,
refuses to overwrite a different local file, and never modifies portable `config.json`.

The configuration has one `submitted-targets` assembly, a designed-guide track, and an optional
submitted-annotation track. It intentionally has no registered-whole-genome assembly, guide
back-mapping, or off-target track; off-target counts remain in `guides.tsv`.
