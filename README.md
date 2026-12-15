# The CRISPR Drawer

The CRISPR Drawer is a reproducible, containerized application for bacterial and yeast genome
onboarding, CHOPCHOP guide design, complete-donor Homarm analysis, and JBrowse-ready result bundles.
It combines a modern Python library, a thin CLI, and a thin NiceGUI UI around a frozen Python 2.7
CHOPCHOP engine.

The project is under active milestone development. [`PROJECT_BRIEF.md`](PROJECT_BRIEF.md) governs
scope and [`docs/IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md) defines acceptance gates.
Milestone 1 implements uploaded and NCBI-accession genome onboarding, real Bowtie index preparation,
immutable atomic publication, ready-only registry reads, and staging cleanup. Milestone 2 implements
the approved legacy scoring runtime, guide-design adapter, real-engine registry closure, deployed
KIM compatibility regression, and independent Rule Set 2/no-position acceptance. Milestone 3
publishes guide runs atomically as checksum-bound, target-local JBrowse-ready directories and
deterministic ZIP downloads. Milestone 4 implements complete-donor Homarm with pinned minimap2,
explicit terminal-hit/pair evidence, and genome-scale bundles. Milestone 5 adds the thin Streamlit
pages, completed-result downloads, browser acceptance, and the production Compose access model.

The interface overhaul adds manual saved guide selections, reusable long/wide tables,
and scaffold-based construct assembly through the library and CLI. The full NiceGUI site now
includes Home, Genomes, Guide Design, Guide Picker, Homarm and Completed Results, with a linked,
zoomable guide track and table. NiceGUI is the image and Compose default. The
[overhaul brief](docs/interface-overhaul/BRIEF.md) governs that work.
See [the picker guide](docs/guide-picker.md) for launch, shared saves, drafts and downloads.

Start the full site with `CRISPR_DRAWER_PORT=8601 docker compose up -d --build`
(or omit the variable for port 8501). Rebuild/recreate your existing service to upgrade.
Keep the same project and existing mounts. Both search and picking run in this one container.
The picker-only `compose.picker.yaml` remains available with read-only genome/result mounts.
See [operations](docs/operations.md#full-nicegui-site) before switching a deployment.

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

## Repository layout

```text
src/crispr_drawer/        modern shared library and CLI
vendor/chopchop/          selected files from a pinned upstream revision and provenance metadata
tests/                    unit and container contract tests
utils/                    standalone helpers, e.g. sample_gene_fasta.py (random gene
                          targets from a genome FASTA + GFF3, for test inputs)
docs/                     architecture, formats, operations, and provenance
Dockerfile                reproducible non-root application/test image
compose.yaml              one application service and four storage volumes
```

## Docker development

No host Python environment is supported or required.
The Docker base is digest-pinned and runtime/development dependency locks record every resolved
Python package used by the image. The milestone gate refuses a dirty tree and builds from a Git
archive of `HEAD`, so a passing image is evidence about the commit rather than untracked checkout
content. The test target alone installs a hash-pinned Azimuth 2.0 reference package for the
independent Rule Set 2/no-position acceptance check; the production runtime does not include it.
The production image installs NCBI Datasets 18.34.0 from its immutable release URL with Docker's
SHA-256-verified remote `ADD`.

```bash
docker build --target test -t crispr-drawer:test .
docker run --rm crispr-drawer:test pytest -q tests/unit tests/integration --ignore=tests/integration/test_web_pages.py --ignore=tests/integration/test_picker_app.py
docker run --rm crispr-drawer:test pytest -q tests/integration/test_web_pages.py
docker run --rm crispr-drawer:test pytest -q tests/integration/test_picker_app.py
docker run --rm crispr-drawer:test pytest -q tests/container
docker run --rm crispr-drawer:test python2.7 tests/legacy/chopchop_scoring_checks.py
docker run --rm crispr-drawer:test ruff check src tests
docker run --rm crispr-drawer:test mypy src
# From a clean committed tree, run the commit-admission gate:
./scripts/verify-m0.sh
```

Render the deployment configuration and start the UI:

```bash
cp .env.example .env
docker compose config
docker compose up --build
```

Edit the ignored local `.env` to override any values documented in
[`docs/operations.md`](docs/operations.md); the tracked `.env.example` retains safe defaults.

The published host port defaults to `127.0.0.1:8501`. Setting
`CRISPR_DRAWER_BIND_ADDRESS=0.0.0.0` is a deliberate deployment decision for a trusted company
network; version 1 provides no authentication. NiceGUI listens on the container interface so
Docker port forwarding works, while the rendered Compose host mapping is the exposure boundary.
See [`docs/operations.md`](docs/operations.md) for host-path mounts, the Windows tunnel/browser
launcher, and direct-network instructions.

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

The unified upload-side CLI is available inside the container:

```bash
crispr-drawer genome add --genome-id example --display-name "Example" --fasta /scratch/example.fa
crispr-drawer genome fetch GCF_000005845.2 --genome-id ecoli-k12
crispr-drawer genome list
crispr-drawer genome inspect example
crispr-drawer genome cleanup-staging
crispr-drawer guides design --targets /scratch/targets.fa --genome-id example --enzyme cpf1 \
  --output-name example-guides
crispr-drawer guides design --targets /scratch/target.fa --annotation /scratch/target.gff3 \
  --genome-id example --enzyme cpf1
crispr-drawer homarm check --donors /scratch/donors.fa --genome-id example \
  --output-name example-homarm
crispr-drawer guides selection save --result-id example-guides --name "Manual picks" \
  --max-guides-per-target 2 --guide-id target-a/1 --guide-id target-a/4
# Use the returned selection_id below; output directories must be new.
crispr-drawer guides selection inspect SELECTION_ID
crispr-drawer guides selection export SELECTION_ID --layout long --output-dir /scratch/picks-long
crispr-drawer guides assemble --selection-id SELECTION_ID \
  --scaffold cassette=/scratch/scaffold.fasta --output-dir /scratch/constructs
crispr-drawer guides assemble --selection-table /scratch/picks-long/selected-guides.tsv \
  --scaffold alternative=/scratch/alternative.fasta --leading-slot alternative \
  --output-dir /scratch/reassembled
# Optional: screen spacers AND full assembled DNA, including scaffold junctions.
crispr-drawer guides assemble --selection-id SELECTION_ID \
  --scaffold cassette=/scratch/scaffold.fasta --restriction-enzyme BsaI \
  --restriction-enzyme EcoRI --output-dir /scratch/screened-constructs
```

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
profile-derived spacers with PAM excluded. [Guide selections](docs/guide-selections.md) documents
the JSON/table formats, source claims on imports, library API, and runnable small examples.

`genome fetch` accepts one exact versioned `GCF_` or `GCA_` assembly accession. It retains the NCBI
data report, catalog, package checksums, original FASTA/GFF3, download logs, and package checksum
provenance before using the same normalization/publication path as uploads. There is no online
removal command. `genome list` prints a warning to stderr for every non-hidden registry entry it
cannot validate. Guide design validates the selected genome and its declared artifacts at point of
use, submits each unique target record sequentially with the exact user-selected PAM, and retains
raw stdout/stderr, argv, generated engine files, a combined table, and metadata. A completed run is
checksum-validated and atomically published under `/results`; the CLI reports both its immutable
directory and deterministic JBrowse-ready ZIP. See [`docs/guide-results.md`](docs/guide-results.md),
[`docs/homarm-results.md`](docs/homarm-results.md),
[`docs/genome-registry.md`](docs/genome-registry.md),
[`docs/operations.md`](docs/operations.md), [`docs/architecture.md`](docs/architecture.md), and
[`docs/output-conventions.md`](docs/output-conventions.md). The deployment-time biological and
persistence checks are recorded in
[`docs/first-real-data-vm-acceptance.md`](docs/first-real-data-vm-acceptance.md).

## License and provenance

The [MIT license](LICENSE) covers CRISPR Drawer. Third-party components retain their own
licenses. See the [CHOPCHOP inventory and notices](vendor/chopchop/UPSTREAM.md).
