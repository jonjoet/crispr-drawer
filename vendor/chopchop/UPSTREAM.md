# Vendored CHOPCHOP provenance

- Upstream repository: <https://github.com/JokingHero/chopchop>
- Upstream commit: `a5638846852368ceb524241261fcfcf774942edf`
- Upstream Git tree: `fc68a7709a9c95bb1780b88c1d11bcf99d8dbfa6`
- Import date: 2026-08-05
- Upstream tracked files: 303
- Deterministic `git archive --format=tar` SHA-256:
  `c5a574f52958dc99cddd17586c0f0cdff8deb84afd4d243f38b4bfb61b222f96`
- Former Bitbucket-origin Software Heritage snapshot:
  `28618896b70e72d6406d686132560360f04d4c07`
- CHOPCHOP license: [Apache-2.0](LICENSE)

The tree and archive identifiers above describe the original upstream revision.
`UPSTREAM_FILES.sha256` covers the 13 upstream files retained in this subset. Container
tests reject missing, added, or modified upstream files except the two additive local provenance
files `UPSTREAM.md` and `UPSTREAM_FILES.sha256`.

This historical revision omits the upstream Bowtie programs and DeepCpf1 weights.
Build instructions in this revision may depend on files from the original import.

## Source policy

Do not clone CHOPCHOP during an image build. Changes to upstream files must be narrow compatibility
or failure-reporting patches required by `PROJECT_BRIEF.md`, recorded below, and covered by fixed
acceptance tests. Python 3 must never import this Python-2 tree.

## Engine artifact inspection

Inspection of `config.json`, `README.md`, and `chopchop.py` at the pinned commit establishes:

- The governed guide workflow always supplies a target FASTA with `-F` and invokes Bowtie 1 for
  off-target enumeration at `<BOWTIE_INDEX_DIR>/<genome_id>`.
- The required small-genome index consists of the six Bowtie 1 `.ebwt` files for that prefix.
- Upstream `.2bit`, `.gene_table`, isoform, SQL, and transcriptome artifacts serve coordinate/gene,
  GenBank, primer, or isoform paths that version 1 does not expose.
- The registry nevertheless retains normalized reference FASTA/FAI for Homarm, provenance, and
  JBrowse, plus a version-bound minimap2 index if the Homarm policy freezes one.

The untracked deployed `prepare_genome_local.sh` was reported but not supplied. Its existence proves
only that site-local preparation existed; its contents are not evidence and no hidden artifact is
inferred from it. Milestone 2 must exercise the actual engine against the strict published manifest
to close this static enumeration.

## Local patches

None in Milestone 0. Required later patches are:

1. replace the KIM `args.PAM in "TTTN"` gate with true same-length IUPAC-language subset checking;
2. correct the 3-prime padding target; and
3. isolate boundary-context unavailability per candidate while making selected-scorer
   dependency/model/load/batch failures fatal and actionable.

Each applied patch will record its exact diff rationale and acceptance tests here.
