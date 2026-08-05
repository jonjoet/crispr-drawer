# The CRISPR Drawer

The CRISPR Drawer is a reproducible, containerized application for bacterial and yeast genome
onboarding, CHOPCHOP guide design, complete-donor Homarm analysis, and JBrowse-ready result bundles.
It combines a modern Python library, a thin CLI, and a thin Streamlit UI around a frozen Python 2.7
CHOPCHOP engine.

The project is under active milestone development. [`PROJECT_BRIEF.md`](PROJECT_BRIEF.md) governs
scope and [`docs/IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md) defines acceptance gates.
Milestone 0 establishes executable contracts and does not yet perform biological workflows.

## Safety and scope

- Supported scale: bacterial and yeast genomes. Large-eukaryote indexing is out of scope.
- Supported guide modes in version 1: Cpf1/Cas12a and Cas9.
- Supported donor input: complete linear donor records, one design per FASTA record.
- GenBank is intentionally unsupported. Results use stable tables, GFF3/BEDPE where applicable,
  FASTA/FAI, metadata, and relative-path JBrowse bundles.
- Published genomes and completed results are immutable. Preparation alone may mutate the registry.
- Version 1 has no database, queue, scheduler, recovery spool, online genome deletion, Docker socket,
  or authentication.

## Repository layout

```text
src/crispr_drawer/        modern shared library and CLI
streamlit_app/            thin Streamlit entrypoint and pages
vendor/chopchop/          selected files from a pinned upstream revision and provenance metadata
tests/                    unit and container contract tests
docs/                     architecture, formats, operations, and provenance
Dockerfile                reproducible non-root application/test image
compose.yaml              one application service and three storage volumes
```

## Docker development

No host Python environment is supported or required.
The Docker base is digest-pinned and runtime/development dependency locks record every resolved
Python package used by the image. The milestone gate refuses a dirty tree and builds from a Git
archive of `HEAD`, so a passing image is evidence about the commit rather than untracked checkout
content.

```bash
docker build --target test -t crispr-drawer:test .
docker run --rm crispr-drawer:test
docker run --rm crispr-drawer:test ruff check src tests streamlit_app
docker run --rm crispr-drawer:test mypy src
# From a clean committed tree, run the commit-admission gate:
./scripts/verify-m0.sh
```

Render the deployment configuration and start the UI:

```bash
docker compose config
docker compose up --build
```

The published host port defaults to `127.0.0.1:8501`. Setting
`CRISPR_DRAWER_BIND_ADDRESS=0.0.0.0` is a deliberate deployment decision for a trusted company
network; version 1 provides no authentication.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `CRISPR_DRAWER_SCRATCH` | `/scratch` | Disposable uploads and working data |
| `CRISPR_DRAWER_GENOMES` | `/genomes` | Durable immutable genome registry |
| `CRISPR_DRAWER_RESULTS` | `/results` | Durable completed result bundles |
| `CRISPR_DRAWER_BIND_ADDRESS` | `127.0.0.1` | Host interface used by Compose port publishing |
| `CRISPR_DRAWER_PORT` | `8501` | Published host port |

See [`docs/architecture.md`](docs/architecture.md) and
[`docs/output-conventions.md`](docs/output-conventions.md) before adding domain code.

## License and provenance

CRISPR Drawer is Apache-2.0. Vendored CHOPCHOP retains its own license and exact-source provenance
in [`vendor/chopchop/UPSTREAM.md`](vendor/chopchop/UPSTREAM.md).
