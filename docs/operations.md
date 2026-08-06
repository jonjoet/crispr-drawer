# Operations

## Storage

Back up the durable genome and result volumes. Scratch is intentionally disposable. Published
genome directories are immutable. Full checksum validation at `inspect` and point of use rejects a
modified tree. The cheap `list` path checks manifest shape, inventory, and byte counts but does not
rehash every artifact, so an equal-size mutation can remain listed while still being unusable. The
CLI prints skipped-entry diagnostics to stderr; operators should investigate every such warning.

## Staging cleanup

No operation survives a container restart. The container entrypoint runs:

```bash
crispr-drawer genome cleanup-staging
```

before its requested command. It deterministically removes every child under both the genome and
result `.staging/` directories without following symlinks. The command is also safe for explicit
administrative recovery. Dot-prefixed staging/partial paths are never selectable.

## Genome removal

Version 1 intentionally has no online removal command. To remove a genome, stop the application,
confirm no reader can be active, make any required backup, and remove the exact final genome
directory administratively. Never recursively target a volume root or an unresolved variable.

## Accession fetch

NCBI Datasets is the selected provider, and deployment-host outbound access is permitted. The
container pins client 18.34.0 and verifies the release package SHA-256 during its build. Fetch one
exact versioned assembly accession with an optional registry ID and display-name override:

```bash
crispr-drawer genome fetch GCF_000005845.2
crispr-drawer genome fetch GCF_000005845.2 \
  --genome-id ecoli-k12 --display-name "E. coli K-12 MG1655"
```

Without overrides, the registry ID is the lowercase accession and the display name comes from the
NCBI assembly report. `GCF_` and `GCA_` assembly accessions must include a version. BioProject,
taxon, and multi-assembly fetches are rejected. The default command timeout is 900 seconds and may
be changed with `CRISPR_DRAWER_NCBI_TIMEOUT_SECONDS`; it must remain positive.

Successful manifests record the canonical accession, NCBI record URL, retrieval time, exact client
version, requested accession, organism/assembly/source-database metadata, and package byte count and
SHA-256. Raw report/catalog/checksum files, original FASTA/GFF3, and CLI logs are retained. Any
download, archive, validation, or preparation failure returns an error without publishing a
selectable registry entry; retry starts with a fresh scratch directory.

## Guide design

`guides design` accepts one multi-FASTA, a ready genome ID, and exactly one version-1 enzyme profile
(`cpf1` or `cas9`). PAM, protospacer length, mismatch count, and the profile-compatible scorer may
be overridden. The shared library always retains `-F -SC -t WHOLE --rm1perfOff`, passes the selected
PAM unchanged with `-M`, and rejects incompatible enzyme/PAM/scorer combinations before execution.
For Cas9, editable PAMs must remain IUPAC subsets of `NGG`; `NGA` and `NAG` are rejected because the
pinned Rule Set 2 model is not trained for those PAM domains.

Upload normalization accepts full IUPAC DNA, but the pinned guide engine accepts only `A/C/G/T/N`
within each submitted target. A record containing another valid IUPAC symbol is retained as an
explicit target failure; successful sibling records continue.

Target records run sequentially. A target-level engine failure is recorded under that target's raw
directory and does not discard successful siblings. Every run retains normalized per-target FASTA,
the exact argv, the generated CHOPCHOP configuration, stdout, stderr, engine files, execution timing
and child-process resource metrics. The adapter applies a 900-second timeout independently to each
target.

The completed result is built and validated in scratch, copied into a late `/results/.staging`
directory, verified again, and atomically renamed to `/results/<result-id>`. `--output-name` supplies
that stable ID and never overwrites an existing result. Without it, the library derives a unique
lowercase ID from the input filename, UTC time, and a random suffix. Normal failures remove scratch
and staging; startup cleanup removes abandoned staging after interruption.

An optional `--annotation` accepts plain GFF3 only. For one target record, exactly one annotation
sequence ID may rename that record before design and the original ID is retained as an alias. For
multiple targets, the annotation and FASTA sequence-ID sets must match exactly. Accepted annotation
bytes are preserved unchanged. Guides remain on the submitted target reference; the bundle never
back-maps them to the registered genome and never creates an off-target feature track. See
[`guide-results.md`](guide-results.md) for the file contract and JBrowse launch instructions.

The adapter performs a full registry checksum validation before resolving the exact six Bowtie
artifacts. Stored manifest capability booleans filter UI choices only; they never replace this
point-of-use check. A design run has no registry-write capability and the real-engine acceptance
test asserts that every declared genome checksum is identical afterward.

## First real data on the deployment VM

Representative donor data is not transferred into development. Use
[`first-real-data-vm-acceptance.md`](first-real-data-vm-acceptance.md) on the VM to record real
genome/guide smoke, Homarm biological expectations, checksums and provenance, restart persistence,
resource observations, and every deviation. Local synthetic tests do not claim that this
deployment-specific biological policy has already been validated.
