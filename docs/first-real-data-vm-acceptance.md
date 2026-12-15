# Deployment acceptance checklist

This is a blank template. Completed checks belong in a dated deployment record.

Use this checklist for the first company genome, guide-design smoke, and representative Homarm
donor run. Representative donor data remains on the VM; development fixtures do not claim to
validate the biological policy. Record facts and deviations in a dated copy beside the
deployment evidence. Do not include sensitive sequence content.

## Run identity and provenance

- Date/time (UTC):
- Operator:
- VM/environment:
- CRISPR Drawer commit and image digest:
- Compose/configuration checksum:
- NCBI Datasets client version, if accession fetch is used:
- Genome source/provider and canonical accession, or uploaded FASTA/GFF filenames:
- Genome input SHA-256 values:
- Donor and target input filenames plus SHA-256 values:
- Output/result directory IDs:

Confirm that the registered manifest records the expected source, canonical accession when used,
input checksums, sequence inventory, artifacts, capabilities, tool versions, and `ready` state.

## Genome and guide smoke

- [ ] Registration finishes without exposing a partial/staging genome.
- [ ] `genome list` shows the expected ready genome and no unexplained skipped-entry warning.
- [ ] `genome inspect` verifies every declared checksum.
- [ ] A known target produces plausible Cpf1 or Cas9 candidates at the expected target positions.
- [ ] The selected PAM is preserved; Cas9 remains within the `NGG` model domain.
- [ ] Scores, unavailable reasons, warnings, retained argv, raw tables, and metadata are present.
- [ ] Per-target failures, if any, do not discard successful sibling targets.

Expected guide/genome facts and observed results:

```text
Expected:
Observed:
```

## Homarm biological expectations

Before running, record the expected donor locus/contig, orientation, approximate junction, arm
lengths, known repeats/alternatives, and whether the payload is novel relative to the reference.
Then verify that both donor termini support compatible evidence where expected. A novel unaligned
payload must not by itself fail a compatible terminal pair. One-sided, reverse-order,
opposite-strand, cross-contig, repetitive, partial, and absent evidence must remain visible rather
than being forced into a successful pair. Confirm that donor-wide aligned fraction neither changes
the selected alternative nor appears as an operator-facing confidence/verdict field.

```text
Expected locus/orientation/junction:
Expected repeats or alternatives:
Observed top pair and alternatives:
Observed one-sided/incompatible evidence:
Biological interpretation:
```

## Persistence and restart

- [ ] Record pre-restart genome-manifest and completed-result checksums.
- [ ] Restart the application container without deleting durable genome/results volumes.
- [ ] Confirm leftover hidden staging entries are cleaned and no final result is removed.
- [ ] Confirm the registered genome remains listed and passes full checksum inspection.
- [ ] Confirm the completed guide/Homarm result remains readable and downloadable.
- [ ] Confirm post-restart checksums match the recorded pre-restart values.

## Resource observations

Record wall time, peak or representative CPU and memory, scratch high-water mark, durable genome
and result sizes, and any operator-visible stall or timeout. Note whether another session was active.

| Operation | Wall time | CPU | Peak memory | Scratch | Durable output | Notes |
|---|---:|---:|---:|---:|---:|---|
| Genome registration |  |  |  |  |  |  |
| Guide design |  |  |  |  |  |  |
| Homarm |  |  |  |  |  |  |

## Deviations and decision

| ID | Expected | Observed | Impact | Follow-up/owner |
|---|---|---|---|---|
|  |  |  |  |  |

- Acceptance decision: accept / accept with follow-up / reject
- Does the provisional Homarm policy remain suitable? yes / no / insufficient evidence
- Required threshold, fixture, documentation, or implementation change:
- Operator/date:
- Reviewer/date:
