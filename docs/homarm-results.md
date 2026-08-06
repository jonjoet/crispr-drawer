# Homarm result bundle contract

A successful `homarm check` publishes one immutable `/results/<result-id>/` directory only after
the copied staging tree validates. The input is a unique-ID multi-FASTA with one complete linear
donor per record. All records are aligned together once against one point-of-use-verified ready
genome.

## Files

| Path | Purpose |
|---|---|
| `inputs/submitted-donors.fasta` | Exact submitted donor bytes |
| `donors.fasta`, `donors.fasta.fai` | Normalized complete donors and index |
| `reference.fasta`, `reference.fasta.fai` | Selected immutable genome reference copy |
| `alignments.sam`, `minimap2.stderr` | Complete primary, secondary, supplementary, and diagnostic evidence |
| `hits.tsv` | Every mapped interval, donor interval, terminal reach, class, MAPQ, and edit evidence |
| `pairs.tsv` | Every terminal combination with compatibility reasons, junction, and deterministic rank |
| `statuses.tsv` | Per-donor compatible, one-sided, partial, incompatible, repetitive, or absent status |
| `placements.gff3` | Genome-scale terminal-hit features |
| `junctions.bedpe` | Compatible pair endpoints |
| `policy.json` | Canonical frozen provisional alignment and interpretation policy |
| `config.json`, `local.template.jbrowse` | Portable and Desktop-local JBrowse configurations |
| `resolve-local.*`, `README.*` | Local-launch compatibility and scope notes |
| `run_metadata.json` | Canonical provenance and checksummed artifact inventory |
| `<result-id>.jbrowse.zip` | Deterministic downloadable result directory |

TSV reference/query fields ending in `_0` are zero-based half-open. GFF3 is one-based inclusive;
BEDPE is zero-based half-open. SAM follows the SAM v1 coordinate contract.

## Interpretation policy

A compatible pair reaches both donor query ends, maps to one contig and strand in donor-compatible
reference order, and has a plausible linear or circular junction under `policy.json`. Every
alternative and incompatibility reason remains visible. Circular wrap is considered only when the
registered sequence inventory explicitly marks that contig circular.

`descriptive_query_union_fraction` reports only the union of the two hits' donor intervals divided
by donor length. It is deliberately absent from compatibility, per-donor status, deterministic
ranking, and any confidence/quality surrogate. A 3,000-base novel payload between two 300-base arms
therefore has roughly one-sixth descriptive aligned fraction against an unedited parent without
being downgraded when both termini support the placement.

The policy is provisional. Purpose-built synthetic fixtures guard long/novel payloads, ambiguity,
reverse alternatives, one-sided and absent evidence, and circular interpretation. Representative
donor validation remains on the deployment VM; deviations are recorded in
[`first-real-data-vm-acceptance.md`](first-real-data-vm-acceptance.md) rather than silently changing
thresholds.
