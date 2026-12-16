# Operations

## Production Compose and browser access

The production configuration is one non-root service with a read-only root filesystem, all Linux
capabilities dropped, no Docker socket, and four distinct writable mounts. Render the exact
configuration before starting it:

```bash
cp .env.example .env
docker compose config
docker compose up --build -d
```

The tracked `.env.example` contains every supported production option and its default. Keep local
deployment changes in `.env`; Git ignores that file so host paths and network choices are not
committed accidentally.

Compose uses named volumes by default. A deployment may instead place each storage class on an
explicit host path without editing `compose.yaml`, for example in `.env`:

```text
CRISPR_DRAWER_SCRATCH_MOUNT=/fast/crispr-drawer/scratch
CRISPR_DRAWER_GENOMES_MOUNT=/durable/crispr-drawer/genomes
CRISPR_DRAWER_RESULTS_MOUNT=/durable/crispr-drawer/results
CRISPR_DRAWER_SELECTIONS_MOUNT=/durable/crispr-drawer/selections
```

The four resolved paths must be distinct and nonoverlapping. Scratch is disposable; genomes,
results, and selections are durable
and require backups. Ensure UID/GID `10001:10001` can write the selected paths before starting the
service. Deployment-specific paths and published ports belong in the environment, never as local
edits to the governed Compose file.

### Testing a second checkout

For an independent test instance, set these values in the second checkout’s `.env`:

```dotenv
COMPOSE_PROJECT_NAME=crispr-drawer-test
CRISPR_DRAWER_IMAGE=crispr-drawer:isolated
CRISPR_DRAWER_PORT=8601
```

The project name separates containers, networks and default named volumes. The image
tag keeps builds from replacing the first checkout’s image. Choose an unused host port.
If you use bind mounts, give the test instance separate host directories as well.
Check the resolved settings with `docker compose config` before starting it.

### Changing the port

Compose reads the copied `.env` file next to `compose.yaml`. To publish the application on loopback
port `8601`, for example, change:

```text
CRISPR_DRAWER_PORT=8601
```

Then render and apply the configuration:

```bash
docker compose config
docker compose up -d
```

Browse to `http://127.0.0.1:8601`. The selected host port must be available; container port `8501`
is intentionally fixed. For the Windows tunnel launcher, the last argument is the remote
application port and must match `CRISPR_DRAWER_PORT`; the preceding argument is the independently
selectable local browser port:

```bat
connect-crispr-drawer.bat user@crispr-vm 22 8601 8601
```

The default rendered host mapping is `127.0.0.1:8501`, so the UI is not reachable directly from
another machine. NiceGUI listens on the container network interface because Docker forwarding
requires it; the loopback-only host publication is the effective access boundary. On Windows,
copy [`connect-crispr-drawer.bat`](../scripts/connect-crispr-drawer.bat) and run:

```bat
connect-crispr-drawer.bat user@crispr-vm
```

Optional arguments are SSH port, local browser port, and remote application port. The launcher
opens a separate OpenSSH tunnel window, waits for the local port, and then opens the browser. Keep
the tunnel window open while using the application. The maintained usage example is:

```bat
connect-crispr-drawer.bat user@crispr-vm 22 8501 8501
```

For deliberate direct access on a trusted company network, set
`CRISPR_DRAWER_BIND_ADDRESS=0.0.0.0`, render the configuration again, start it, and browse to the
deployment host and configured port, such as `http://crispr-vm:8501`. Apply the deployment
firewall/network policy first. Version 1 has no authentication, so do not use the network override
on an untrusted or publicly reachable interface.

## Configuration reference

The following are all supported production inputs to `compose.yaml`. Put overrides in the `.env`
file next to `compose.yaml`, run `docker compose config` to inspect the resolved values, and apply
them with `docker compose up -d`. Counts, byte limits, and timeouts must be positive integers.

### Compose, network, and storage

| Variable | Default | Meaning |
|---|---|---|
| `CRISPR_DRAWER_IMAGE` | `crispr-drawer:local` | Image name and tag Compose builds and runs |
| `CRISPR_DRAWER_BIND_ADDRESS` | `127.0.0.1` | Host interface used for the published UI port; use `0.0.0.0` only on a protected trusted network |
| `CRISPR_DRAWER_PORT` | `8501` | Host port for the UI; the container continues to listen on `8501` |
| `CRISPR_DRAWER_SCRATCH_MOUNT` | `scratch` | Named volume or host path mounted at `/scratch` for disposable work |
| `CRISPR_DRAWER_GENOMES_MOUNT` | `genomes` | Named volume or host path mounted at `/genomes` for the durable genome registry |
| `CRISPR_DRAWER_RESULTS_MOUNT` | `results` | Named volume or host path mounted at `/results` for durable completed runs |
| `CRISPR_DRAWER_SELECTIONS_MOUNT` | `selections` | Named volume or host path mounted at `/selections` for mutable named guide selections |
| `CRISPR_DRAWER_PRESERVE_PUBLICATION_METADATA` | `true` | Preserve file metadata during durable publication; set `false` for SMB/CIFS mounts that reject those operations |
| `CRISPR_DRAWER_VCS_REF` | `unknown` | Revision recorded in the image metadata during a Compose build |

### Genome onboarding

| Variable | Default | Meaning |
|---|---:|---|
| `CRISPR_DRAWER_MAX_GENOME_RECORDS` | `10000` | Maximum FASTA records in one uploaded genome |
| `CRISPR_DRAWER_MAX_GENOME_BASES` | `50000000` | Maximum total bases in one uploaded genome |
| `CRISPR_DRAWER_MAX_INPUT_BYTES` | `100000000` | Maximum bytes for a genome upload, fetched package, or selected package member |
| `CRISPR_DRAWER_NCBI_TIMEOUT_SECONDS` | `900` | Timeout for one NCBI Datasets accession fetch |

### Guide design

| Variable | Default | Meaning |
|---|---:|---|
| `CRISPR_DRAWER_MAX_TARGET_RECORDS` | `100` | Maximum target records in one FASTA submission |
| `CRISPR_DRAWER_MAX_TARGET_BASES` | `400000` | Maximum total target bases in one submission |
| `CRISPR_DRAWER_MAX_TARGET_INPUT_BYTES` | `2000000` | Maximum target FASTA file size in bytes |
| `CRISPR_DRAWER_MAX_TARGET_RECORD_BASES` | `40000` | Maximum bases in one target record |

### Homarm

| Variable | Default | Meaning |
|---|---:|---|
| `CRISPR_DRAWER_MAX_DONOR_RECORDS` | `1000` | Maximum complete donor records in one submission |
| `CRISPR_DRAWER_MAX_DONOR_BASES` | `20000000` | Maximum total donor bases in one submission |
| `CRISPR_DRAWER_MAX_DONOR_INPUT_BYTES` | `40000000` | Maximum complete-donor FASTA file size in bytes |
| `CRISPR_DRAWER_HOMARM_TIMEOUT_SECONDS` | `900` | Timeout for one complete multi-FASTA minimap2 alignment |

The container-internal paths `CRISPR_DRAWER_SCRATCH=/scratch`,
`CRISPR_DRAWER_GENOMES=/genomes`, `CRISPR_DRAWER_RESULTS=/results`, and
`CRISPR_DRAWER_SELECTIONS=/selections` are fixed by the supported
Compose wiring. Change their host storage locations with the corresponding `*_MOUNT` variables,
not by changing the container paths. Internal executable paths and test-only switches are image
development controls rather than supported production configuration.

### SMB/CIFS durable storage

SMB storage is supported when the share permits the container identity to create, read, rename,
and delete files and directories. Mount the share on the Docker host with deployment-appropriate
credentials and numeric ownership/mode mapping for UID/GID `10001:10001`. For example, the relevant
mount options commonly include `uid=10001,gid=10001,forceuid,forcegid,file_mode=0640,dir_mode=0750`;
server ACLs still govern access, and the exact options depend on the SMB server and host policy.

Many SMB servers reject attempts to preserve POSIX modes, timestamps, or extended attributes even
when ordinary file writes work. In that case set:

```text
CRISPR_DRAWER_PRESERVE_PUBLICATION_METADATA=false
```

This compatibility mode copies regular file bytes and directory structure without issuing metadata
preservation operations. It does not weaken artifact integrity: the copied staging tree is still
validated against its checksummed manifest before the same-share staging directory is atomically
renamed into place. The setting applies to both genome and completed-result publication. Scratch
can remain on fast local storage while `/genomes` and `/results` use SMB-backed bind mounts.

Some SMB/CIFS clients briefly read freshly written files back as zero-filled bytes of the correct
length. Publication therefore retries a failed staging validation with increasing delays (about 30
seconds in total) before rejecting the copy. The full validation runs on every attempt, so a copy
that is genuinely corrupt is still rejected and never becomes selectable.

UI operations run synchronously for the operator through I/O threads. Bounded uploads spool on
scratch and transfer to worker-owned snapshots; completed runs publish atomically. A disconnect
can leave work running, while a restart never resumes work. Check Completed Results before
resubmitting. Completed bundles and named selections do not depend on volatile tab state.

## Storage

Back up the durable genome, result, and selection volumes. Scratch is intentionally disposable. Published
genome directories are immutable. Full checksum validation at `inspect` and point of use rejects a
modified tree. The cheap `list` path checks manifest shape, inventory, and byte counts but does not
rehash every artifact, so an equal-size mutation can remain listed while still being unusable. The
CLI prints skipped-entry diagnostics to stderr; operators should investigate every such warning.

Selections are shared mutable JSON records and require their source result bundles to reopen.
Stop selection writers (normally stop the application) while taking a consistent backup. Back up
the entire `/selections` root alongside results, including its persistent `.selections.lock`; do not
unlink or replace that lock during live use. Selection storage requires atomic same-directory
rename and working filesystem `flock` across every process using it. For a network filesystem,
verify those semantics on the deployment mount before allowing concurrent edits; the metadata-copy
compatibility flag does not change selection locking. UID/GID `10001:10001` needs read, create,
write, and rename permission there. Restoring a selection without its matching source metadata
checksum is rejected. Self-contained exported long/wide tables can instead be assembled without
the source bundle, with provenance explicitly recording unverified source claims.

The new CLI workflows are described in [guide selections](guide-selections.md). They do not run
CHOPCHOP. Use a new output directory outside `/genomes` and `/results` for every export. A selection
has one positive guide count applied separately to each target; partial picks can be saved and
table-exported, while every selected target must reach that count for construct assembly.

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

## Homarm

`homarm check` accepts one complete-donor multi-FASTA and one ready genome ID. Donor record IDs must
be unique. One frozen minimap2 alignment invocation receives all records so primary, secondary, and
supplementary evidence remains associated by donor ID. The default 900-second whole-run timeout may
be changed with `CRISPR_DRAWER_HOMARM_TIMEOUT_SECONDS`.

The provisional synthetic-fixture policy uses minimap2 `asm5`, retains up to 100 secondary
alignments at score ratio zero, requires an alignment peak score of 40, treats a hit within 30 bases
of a donor end as terminal, and rejects a candidate pair whose linear or circular junction
separation exceeds 10,000 bases. Same-contig, same-strand, donor-order-compatible terminal pairs are
ranked by terminal reach, junction plausibility, primary/secondary class, mapping quality, and
stable coordinates. `descriptive_query_union_fraction` is excluded from compatibility, status, and
ranking; a novel payload absent from the unedited reference must not downgrade a supported pair.

Every mapped hit and every compatible or incompatible terminal combination remains in the output.
The complete SAM, hit/pair/status tables, GFF3, BEDPE, selected reference and submitted donor
FASTA/FAI files, frozen policy, metadata, relative JBrowse config, and deterministic ZIP publish
atomically under `/results/<result-id>`. See [`homarm-results.md`](homarm-results.md). Synthetic
tests establish implementation behavior, not representative biological fitness; record the first
real-data decision on the deployment VM checklist.

## First real data on the deployment VM

Representative donor data is not transferred into development. Use
[`first-real-data-vm-acceptance.md`](first-real-data-vm-acceptance.md) on the VM to record real
genome/guide smoke, Homarm biological expectations, checksums and provenance, restart persistence,
resource observations, and every deviation. Local synthetic tests do not claim that this
deployment-specific biological policy has already been validated.

## Completed-result guide picker

The optional picker-only launch reads completed results without running search workflows. See
[guide-picker.md](guide-picker.md) for the one-service Compose override, the simultaneous nonroot
container recipe, read-only input mounts, shared-save conflicts, draft lifetime, downloads and
verification. Set `CRISPR_DRAWER_PORT=8502` with `compose.picker.yaml`; its health endpoint is
`/healthz` and it bypasses staging cleanup.

## Full NiceGUI site

The full NiceGUI site is the image and plain Compose default, in one `app` service:

```bash
# Keep the existing project, .env, deployment overrides and storage mounts.
docker compose config
docker compose up -d --build
```

Keep the configured host port as well as the same project, `.env`, mounts and deployment
override files. Both commands above use those settings. Explicit `-f` lists bypass
automatic override loading; include every deployment file. The compatible
`docker compose -f compose.yaml -f compose.nicegui.yaml up -d --build app` invocation remains
available but is redundant. Rebuild/recreate adopts the new image; merely restarting an old
container does not. Keep existing volumes: no migration or volume deletion is required. The default
retains `container-entrypoint` staging cleanup, nonroot execution, a read-only root filesystem,
dropped capabilities, no-new-privileges, loopback binding and all four writable storage roots.
Its command is `crispr-drawer-ui --host 0.0.0.0 --port 8501`; health checks use `/healthz`.
The CLI command defaults to loopback port 8502; the image command listens on container port 8501.
`NICEGUI_STORAGE_PATH=/scratch/nicegui-storage` is set in the image and Compose so read-only-root
standalone launches work without another environment override.

Only one writable interface may serve a genomes/results pair. Startup removes staging children,
so a second writer could destroy another instance's in-flight publication. Concurrent writable
previews require distinct scratch, genomes, results, selections and loopback ports. The read-only
picker may accompany the full site with separate scratch. Never remove volumes when switching interfaces.

The full site provides Home, Genomes (upload/accession/inspection), Guide Design, Guide Picker,
Homarm and mixed Completed Results. New guide runs offer **Open in Guide Picker**, a one-shot
result-ID link that retains an existing same-result draft and confirms replacement of dirty work.
Completed Results reads metadata only, isolates invalid entries, and opens guide results through
the same picker path. **Validate and download ZIP** explicitly audits only the chosen bundle before
using NiceGUI's built-in file download. Normal picking retains the minimal consumed-file checks.

Long operations run synchronously in I/O threads. Reload excludes duplicate submission in the
owning framework tab while its worker remains active. Reconnection after page release reloads the
page to restore that state, without resubmitting work. Copied tabs receive no upload handles or
ownership of that operation. Disconnect does not cancel a running thread: work may finish while
the server lives. Restart loses volatile drafts/operations and does not resume work; inspect durable
Completed Results before resubmitting. Scalar form choices survive page changes within the running
server; uploads must be repeated after leaving/reloading. Expected errors restore controls visibly.

Widgets and counted streaming snapshots enforce the workflow environment byte limits. An upload
receive guard also counts actual HTTP body bytes before multipart parsing, allowing at most 64 KiB
multipart overhead beyond that widget's file limit, including requests without Content-Length.
NiceGUI's Python process sets `tempfile.tempdir` to `/scratch/nicegui-upload-spool`; it does not set
`TMPDIR`, so engine subprocess temporary-file environments are unchanged. A process lock prevents
two live NiceGUI processes from sharing this spool. Startup removes only its orphan spool files.
Reserve scratch capacity for parser spool, framework copy and snapshot concurrently (about three
times a permitted file's size, plus workflow scratch); the spool directory is not a disk quota.
NiceGUI storage lives separately at `/scratch/nicegui-storage`. Keep the 64 MiB `/tmp` tmpfs.
