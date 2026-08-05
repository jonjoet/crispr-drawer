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

`genome fetch` is present only as a clear gated command. Do not configure or depend on it until the
user confirms both the permitted accession provider and outbound network access from the deployment
host. Uploaded FASTA plus optional GFF3 is the implemented onboarding path.
