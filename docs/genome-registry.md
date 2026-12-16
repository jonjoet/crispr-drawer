# Genome registry contract

The registry is a durable directory of immutable, checksum-verified ready genomes. Only genome
preparation publishes into it; guide design and Homarm receive validated read-only paths.

## Upload contract

Version 1 upload preparation accepts one DNA FASTA and an optional plain GFF3:

- FASTA IDs are unique safe ASCII tokens; sequence is non-empty IUPAC DNA and normalized uppercase
  at 60 bases per line.
- Configurable record-count, total-base, and input-byte limits enforce bacterial/yeast scale before
  indexing.
- Optional GFF3 must declare `##gff-version 3`, contain feature rows with IDs matching the FASTA,
  and use one-based inclusive coordinates. Linear features must stay within the sequence.
  A whole-sequence landmark with `Is_circular=true` (or an explicitly circular sequence record)
  permits origin-spanning features: start remains within the sequence, end may exceed its length,
  and the feature may span at most one circumference. Original GFF3 bytes and feature counts are
  preserved; the picker draws wrapped annotations on both sides of the origin. This validation
  does not infer circularity from an oversized endpoint or change the registry's topology metadata.
  Embedded FASTA is rejected.
- GenBank (`.gb`, `.gbk`, `.genbank`) is rejected explicitly by suffix, and a leading GenBank
  `LOCUS` signature is rejected even when the input is misnamed. Inputs must be regular non-symlink
  files.

The exact uploaded bytes are retained under `inputs/`. Normalized reference bytes and their FAI are
stored under `reference/`. The pinned `bowtie-build-s` executable
[downloaded during the image build](../vendor/chopchop/UPSTREAM.md#bowtie-distribution)
creates the six bacterial/yeast Bowtie 1 `.ebwt` files under `indexes/bowtie/`.
The registry retains stdout and stderr under `logs/`.

## Manifest v1

Every published directory contains canonical `manifest.json` with schema
`crispr-drawer/genome-manifest/v1`. Unknown object fields are rejected. It records:

- stable ID, display name, `ready` state, UTC creation time, and upload/accession source shape;
- original input and generated artifact roles, relative POSIX paths, byte counts, and SHA-256;
- ordered sequence IDs, descriptions, lengths, alphabet, circularity if known, and sequence SHA-256;
- exact capabilities, CRISPR Drawer/Bowtie versions, preparation limits, normalized line width, and
  Bowtie index prefix.

Capability flags are derived from the declared artifact set and checked when a new manifest is
written. They are then immutable stored claims: later reads validate their boolean shape but do not
reinterpret an existing registry under newer preparation code. The six declared Bowtie index files
enable guide design. A normalized reference FASTA enables Homarm because minimap2 can index it on
demand; a future version-bound `.mmi` is a performance artifact rather than a capability gate. A
`ready` genome need not support every workflow.

## Accession contract

Accession onboarding accepts exactly one versioned NCBI assembly accession (`GCF_` or `GCA_`). The
container carries NCBI Datasets 18.34.0 from the SHA-256-pinned Linux AMD64 release package. The
adapter invokes `datasets download genome accession` with an argv array, `genome,gff3` includes, no
shell, and a configurable positive timeout. BioProject, taxon, multi-assembly, and unversioned
requests are intentionally rejected so one registry publication always has one unambiguous source.

The ZIP member table is validated for canonical relative POSIX paths, duplicates, symlinks,
encryption, and bounded selected-file sizes before any governed file is extracted. Exactly one
assembly report, catalog, genomic FASTA, and optional genomic GFF3 are selectively copied into
scratch. The report's canonical accession must exactly match the request. The original provider
FASTA/GFF3, report, catalog, package checksum list when present, and CLI stdout/stderr are retained
and checksum-bound. The transient ZIP is removed after its byte count and SHA-256 are recorded in
source metadata, avoiding a permanent duplicate of the genome data.

Fetched FASTA/GFF3 then enter the same normalization, GFF validation, Bowtie preparation, manifest,
and atomic-publication path as uploads. Transport, client-version, provider-report, archive,
normalization, annotation, or index failures remove scratch and publish nothing.

`list` cheaply checks the directory name, canonical strict manifest, declared file set, byte counts,
and absence of symlinks without reading every durable artifact. `inspect` and every point of use
add full SHA-256 verification. A directory is selectable for a workflow only after that full check.
Invalid and dot-prefixed directories are excluded from `list`; checksum corruption fails `inspect`
and point-of-use selection even when an equal-size mutation remains visible in `list`. The library
scan and CLI list also return or print a diagnostic for every non-hidden entry they skip, so registry
damage cannot present as a silently empty selector.

## Publication lifecycle

Preparation and substantive validation occur in a unique fast-scratch directory. Only after the
complete tree validates does publication:

1. create a unique child of `/genomes/.staging/` on the destination volume;
2. copy the complete scratch tree;
3. re-read the copied canonical manifest and verify its exact file inventory, byte counts, and
   SHA-256 once on the destination volume;
4. perform the final no-overwrite check; and
5. rename the non-empty staging directory to its final sibling.

Normal exceptions remove their staging child in `finally`. A simultaneous same-ID publication has
exactly one winner; the other cannot replace the winner's non-empty directory. No failed or partial
tree is selectable.
