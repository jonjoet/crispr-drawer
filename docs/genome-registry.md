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
  and use in-bounds one-based inclusive coordinates. Embedded FASTA is rejected.
- GenBank (`.gb`, `.gbk`, `.genbank`) is rejected explicitly. Inputs must be regular non-symlink
  files.

The exact uploaded bytes are retained under `inputs/`. Normalized reference bytes and their FAI are
stored under `reference/`. The pinned `bowtie-build-s` creates the six bacterial/yeast
Bowtie 1 `.ebwt` files under `indexes/bowtie/`; stdout and stderr are retained under `logs/`.

## Manifest v1

Every published directory contains canonical `manifest.json` with schema
`crispr-drawer/genome-manifest/v1`. Unknown object fields are rejected. It records:

- stable ID, display name, `ready` state, UTC creation time, and upload/accession source shape;
- original input and generated artifact roles, relative POSIX paths, byte counts, and SHA-256;
- ordered sequence IDs, descriptions, lengths, alphabet, circularity if known, and sequence SHA-256;
- exact capabilities, CRISPR Drawer/Bowtie versions, preparation limits, normalized line width, and
  Bowtie index prefix.

The source schema already defines the provenance required by a future accession source, but no
provider or network adapter is implemented until the user confirms provider and deployment egress.
Additional tool names may then be recorded without changing the object shape.

A directory is selectable only when its name matches the manifest ID, the JSON is canonical and
strictly valid, every declared path is present with the declared byte count/hash, there are no
undeclared files, and no symlink occurs anywhere in the tree. Invalid and dot-prefixed directories
are excluded from `list` and fail `inspect`.

## Publication lifecycle

Preparation and substantive validation occur in a unique fast-scratch directory. Only after the
complete tree validates does publication:

1. create a unique child of `/genomes/.staging/` on the destination volume;
2. copy the complete scratch tree;
3. compare the copied file-set, byte counts, and SHA-256 with scratch;
4. re-read and validate the copied manifest/inventory;
5. perform the final no-overwrite check; and
6. rename the non-empty staging directory to its final sibling.

Normal exceptions remove their staging child in `finally`. A simultaneous same-ID publication has
exactly one winner; the other cannot replace the winner's non-empty directory. No failed or partial
tree is selectable.
