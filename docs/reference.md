# Application reference

## Safety and scope

- Supported scale: bacterial and yeast genomes. Large-eukaryote indexing is out of scope.
- Supported guide modes in version 1: Cpf1/Cas12a and Cas9.
- Editable Cas9 PAMs must remain IUPAC subsets of `NGG`; `NGA` and `NAG` are rejected because the
  pinned Rule Set 2 scorer is trained for the `NGG` domain.
- Supported donor input: complete linear donor records, one design per FASTA record.
- GenBank is intentionally unsupported. Results use stable tables, GFF3/BEDPE where applicable,
  FASTA/FAI, metadata, and relative-path JBrowse bundles.
- Published genomes and completed results are immutable. Preparation alone may mutate the registry.
- Version 1 has no database, queue, scheduler, recovery spool, online genome deletion, Docker socket,
  or authentication.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `CRISPR_DRAWER_SCRATCH` | `/scratch` | Disposable uploads and working data |
| `CRISPR_DRAWER_GENOMES` | `/genomes` | Durable immutable genome registry |
| `CRISPR_DRAWER_RESULTS` | `/results` | Durable completed result bundles |
| `CRISPR_DRAWER_SELECTIONS` | `/selections` | Durable mutable guide selections, resolved only for selection operations when omitted |
| `CRISPR_DRAWER_MAX_GENOME_RECORDS` | `10000` | Maximum uploaded FASTA records |
| `CRISPR_DRAWER_MAX_GENOME_BASES` | `50000000` | Maximum total uploaded genome bases |
| `CRISPR_DRAWER_MAX_INPUT_BYTES` | `100000000` | Maximum bytes per uploaded file or fetched package/selected member |
| `CRISPR_DRAWER_NCBI_TIMEOUT_SECONDS` | `900` | NCBI Datasets command timeout per accession fetch |
| `CRISPR_DRAWER_MAX_TARGET_RECORDS` | `100` | Maximum target FASTA records per guide run |
| `CRISPR_DRAWER_MAX_TARGET_BASES` | `400000` | Maximum total target bases per guide run |
| `CRISPR_DRAWER_MAX_TARGET_INPUT_BYTES` | `2000000` | Maximum target FASTA file bytes |
| `CRISPR_DRAWER_MAX_TARGET_RECORD_BASES` | `40000` | Maximum bases in one target record |
| `CRISPR_DRAWER_MAX_DONOR_RECORDS` | `1000` | Maximum complete donor records per Homarm run |
| `CRISPR_DRAWER_MAX_DONOR_BASES` | `20000000` | Maximum total donor bases per Homarm run |
| `CRISPR_DRAWER_MAX_DONOR_INPUT_BYTES` | `40000000` | Maximum complete-donor FASTA file bytes |
| `CRISPR_DRAWER_HOMARM_TIMEOUT_SECONDS` | `900` | Complete multi-FASTA minimap2 alignment timeout |
| `CRISPR_DRAWER_IMAGE` | `crispr-drawer:local` | Image name and tag Compose builds and runs |
| `CRISPR_DRAWER_BIND_ADDRESS` | `127.0.0.1` | Host interface used by Compose port publishing |
| `CRISPR_DRAWER_PORT` | `8501` | Published host port |
| `CRISPR_DRAWER_SCRATCH_MOUNT` | `scratch` | Compose named volume or deployment host path mounted at `/scratch` |
| `CRISPR_DRAWER_GENOMES_MOUNT` | `genomes` | Compose named volume or deployment host path mounted at `/genomes` |
| `CRISPR_DRAWER_RESULTS_MOUNT` | `results` | Compose named volume or deployment host path mounted at `/results` |
| `CRISPR_DRAWER_SELECTIONS_MOUNT` | `selections` | Compose named volume or deployment host path mounted at `/selections` |
| `CRISPR_DRAWER_PRESERVE_PUBLICATION_METADATA` | `true` | Preserve modes/timestamps/extended attributes during publication; set `false` for SMB/CIFS compatibility |

The image health endpoint is `/healthz`; NiceGUI storage defaults to
`/scratch/nicegui-storage`, including standalone image launches with a read-only root.
`compose.nicegui.yaml` remains a compatible, redundant full-site override. Preserve your
project name, `.env`, deployment overrides and mounts when upgrading. Explicit `-f` lists
bypass automatic override discovery; include your deployment files. Restarting an old
container does not adopt a new image. No volume migration is required.

## Command-line reference

Run these commands inside the application image after completing the
[Docker quick start](../README.md#quick-start). From the repository root on the Docker
host, use the same Compose project, `.env` and deployment override files as the web app.
Wait for running jobs to finish, then stop the app so the CLI has sole write access
to its storage. Keep any other writers to those volumes stopped as well.

Place your input files in an existing host directory and set `INPUTS` to its absolute
path. The example mounts it read-only at `/inputs`. UID/GID `10001:10001` must be able
to read the files and traverse the directory. Default Compose mounts do not include
host input files.

```bash
INPUTS=/absolute/path/to/your/input-directory
docker compose stop app
docker compose run --rm --no-deps --volume "$INPUTS:/inputs:ro" --entrypoint /bin/bash app -i
```

The last command opens a shell inside the container. It uses the installation's
scratch, genome, result and selection volumes and bypasses startup staging cleanup.
Run the following examples in that shell, adjusting input names, genome and result
IDs, and guide IDs to your data. Each output directory must be new.

```bash
crispr-drawer genome add --genome-id example --display-name "Example" --fasta /inputs/example.fa
crispr-drawer genome fetch GCF_000005845.2 --genome-id ecoli-k12
crispr-drawer genome list
crispr-drawer genome inspect example
crispr-drawer genome cleanup-staging
crispr-drawer guides design --targets /inputs/targets.fa --genome-id example --enzyme cpf1 \
  --output-name example-guides
crispr-drawer guides design --targets /inputs/target.fa --annotation /inputs/target.gff3 \
  --genome-id example --enzyme cpf1
crispr-drawer homarm check --donors /inputs/donors.fa --genome-id example \
  --output-name example-homarm
crispr-drawer guides selection save --result-id example-guides --name "Manual picks" \
  --max-guides-per-target 2 --guide-id target-a/1 --guide-id target-a/4
# Use the returned selection_id below. Output directories must be new.
crispr-drawer guides selection inspect SELECTION_ID
crispr-drawer guides selection export SELECTION_ID --layout long --output-dir /scratch/picks-long
crispr-drawer guides assemble --selection-id SELECTION_ID \
  --scaffold cassette=/inputs/scaffold.fasta --output-dir /scratch/constructs
crispr-drawer guides assemble --selection-table /scratch/picks-long/selected-guides.tsv \
  --scaffold alternative=/inputs/alternative.fasta --leading-slot alternative \
  --output-dir /scratch/reassembled
# Optionally screen spacers and full assembled DNA, including scaffold junctions.
crispr-drawer guides assemble --selection-id SELECTION_ID \
  --scaffold cassette=/inputs/scaffold.fasta --restriction-enzyme BsaI \
  --restriction-enzyme EcoRI --output-dir /scratch/screened-constructs
```

When finished, run `exit` to leave the container shell, then run `docker compose up -d app`
on the host to resume the web app. Files under `/scratch` remain in the configured
scratch volume after the temporary container exits. Copy any exports you want to
keep to the host, for example with `docker compose cp app:/scratch/picks-long ./picks-long`
after restarting the app.

New guide tables and the picker show `spacer_sequence` (PAM excluded) and `pam_sequence`
as separate columns. Existing result bundles and selection tables remain readable.
Colon-containing target FASTA IDs are preserved in public results and selections; only the
legacy engine receives an internal alias, recorded in each raw target's `target-id-map.json`.

The picker's **Restriction site screening** chooses named enzymes from Biopython's catalogue.
Spacer flags exclude the PAM; **Remove matching selected guides** explicitly removes matching
picks across all targets and requires Save. Assembly also checks full constructs, including
scaffolds and junctions, and adds `restriction-sites.tsv` plus screening provenance when enzymes
are chosen. All constructs are retained. Complete overlapping recognition motifs count on both
strands, including Type IIS motifs with cuts outside the sequence. Ambiguous DNA yields definite
or possible matches; this is motif screening, without methylation or digestion prediction.
Screening rejects more than 100,000 unique hits per sequence or 100,000 total report rows across
all constructs and spacers. Choose fewer enzymes or a smaller input if this limit is exceeded;
reports are never truncated and a rejected assembly publishes no output.

The common guide count is a cap on each target independently. Partial and empty selections can
be saved and table-exported; constructs require exactly that count for every selected target and
every scaffold's effective slots. N FASTA fragments give N−1 internal slots, with independent
`--leading-slot NAME` and `--trailing-slot NAME` additions. Sequences inserted into constructs are
profile-derived spacers with PAM excluded. [Guide selections](guide-selections.md) documents
the JSON/table formats, source claims on imports, library API, and runnable small examples.

`genome fetch` accepts one exact versioned `GCF_` or `GCA_` assembly accession. It retains the NCBI
data report, catalog, package checksums, original FASTA/GFF3, download logs, and package checksum
provenance before using the same normalization/publication path as uploads. There is no online
removal command. `genome list` prints a warning to stderr for every non-hidden registry entry it
cannot validate. Guide design validates the selected genome and its declared artifacts at point of
use, submits each unique target record sequentially with the exact user-selected PAM, and retains
raw stdout/stderr, argv, generated engine files, a combined table, and metadata. A completed run is
checksum-validated and atomically published under `/results`; the CLI reports both its immutable
directory and deterministic JBrowse-ready ZIP. See [`docs/guide-results.md`](guide-results.md),
[`docs/homarm-results.md`](homarm-results.md),
[`docs/genome-registry.md`](genome-registry.md),
[`docs/operations.md`](operations.md), [`docs/architecture.md`](architecture.md), and
[`docs/output-conventions.md`](output-conventions.md).
