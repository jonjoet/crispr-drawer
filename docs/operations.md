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
`genome fetch` command remains clearly unimplemented until the exact adapter version is pinned and
Docker-probed; do not depend on it before that slice lands. Uploaded FASTA plus optional GFF3 is
the implemented onboarding path.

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
and child-process resource metrics, combined guide TSV, and `run_metadata.json` in the reported
scratch directory. The adapter applies a 900-second timeout independently to each target. Scratch
is not a durable result store; copy or inspect these development outputs promptly. Milestone 3 adds
checksum-bound atomic publication to `/results`.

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
