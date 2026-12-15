# Architecture and trust boundaries

The [original brief](development-archive/PROJECT_BRIEF.md) explains the design choices.
Version 1 is one non-root application container with
three process-local domains behind a shared modern Python library:

1. genome preparation validates and atomically publishes immutable ready genomes;
2. guide design reads one ready genome and invokes the frozen Python-2 CHOPCHOP subprocess; and
3. Homarm reads one ready genome and invokes local minimap2 for complete donor records.

The CLI and NiceGUI are adapters. They do not contain domain decisions and the UI never shells
out to the CLI. Python 3 never imports the vendored Python-2 modules. The image carries a
digest-pinned Python 2.7 interpreter and hash-locked binary scoring stack solely for the CHOPCHOP
subprocess; the modern application remains Python 3.12. The Homarm runtime copies minimap2
2.30-r1287 from a digest-pinned Biocontainers image and rejects a different observed version.

## Runtime boundary

There is no Docker socket, `docker exec`, internal HTTP service, queue, scheduler, database, worker
service or recovery spool. A submitted operation runs synchronously with its browser session. Unique scratch
directories allow independent sessions to compute concurrently, sharing container CPU and memory.
Disconnect can leave a worker running until completion. Restart never resumes work; inspect
completed results before resubmitting. Named selections and atomically published results persist.

The host-side Compose port defaults to loopback. Setting the host publish address to `0.0.0.0` is a
deployment decision, not an automatic fallback. Version 1 has no authentication and makes no claim
of process-level egress isolation between accession retrieval and the legacy engine.

## Storage boundary

- `/scratch`: fast, disposable uploads, downloads, unpacking, tool temporary files, and active runs.
- `/genomes`: durable, immutable normalized inputs, indexes, manifests, and short-lived `.staging`.
- `/results`: durable completed guide/Homarm artifacts and short-lived `.staging`.
- `/selections`: durable mutable named guide-selection JSON, separate from immutable bundles.

Selection operations resolve and validate the optional fourth root only when needed. Explicitly
configured roots must all be distinct and nonoverlapping. Existing three-root library callers keep
working even when an unused default `/selections` would overlap their roots. Selections bind to an
exact result ID and metadata checksum. Every write locks the persistent `.selections.lock` inode,
compares the caller's loaded-record checksum, and atomically replaces the JSON from a same-directory
temporary file. Stale updates fail without overwriting newer state. Stop writers for a consistent
backup of mutable selection records; retain the lock file and never replace it during live use.

`guide_results.py` validates and reads completed bundles; `selections.py` owns manual selection
state and persistence. `selection_exports.py` owns source-ordered tables and strict long/wide
imports; `constructs.py` interleaves profile-derived spacers and ordered FASTA fragments. Imported
tables carry unverified source claims and cannot create a verified saved selection. The CLI is a
thin adapter to these functions. See [guide selections](guide-selections.md).

The full NiceGUI 3.18 site shares the existing library. `web_app.py` separates process setup and route
registration; `web_shell.py` supplies navigation/style, and `web_pages.py` supplies thin workflow
forms. `web_io.py` owns counted upload transport, process-private parser/framework spool placement,
streamed leased snapshots and framework-tab-bound operation lifetimes. Accepted operations exclude
duplicate submissions in their owning tab across reload; copied operation IDs are discarded in
other tabs. Inputs transfer before an await and are released only after true worker completion or
atomic cancellation before start. Live-owned workspaces are exempt from expiry. Progress is bounded
process-local text consumed by the current page, never widget mutations from worker threads.
The image and base Compose service start the whole site with writable roots, `/healthz`,
scratch-backed NiceGUI storage and normal startup cleanup. `compose.nicegui.yaml` remains a
redundant compatibility override. `compose.picker.yaml` retains the compatible read-only picker-only launch.

For picking, `picker.py` holds a controller per connected
client and deterministic track/table projections; `picker_io.py` runs validation, snapshotting,
assembly and ZIP work in NiceGUI I/O workers. `picker_app.py` builds the page. The packaged
`picker_track.js` draws ECharts custom graphics and visible reference letters; AG Grid uses only
Community modules. Selection updates send one row transaction and a silent outline series, retaining
filters and viewport. Scores, canonical IDs and geometry come directly from the Phase 1 library.

Only the current tab controller may replace its draft. A new random ownership token is installed
before awaited restoration; every awaited completion checks it and the result/target generation.
Old saves can still finish their atomic disk write, so ownership never substitutes for the saved
record checksum. Drafts live in memory for up to 24 hours and disappear on server restart. Named
records remain durable. ZIPs contain only known export files and are served through single-use
NiceGUI download routes; storage roots are not exposed as static directories. Marked, unique picker
scratch directories expire after 24 hours, with hourly expiry and a startup pass. The UI checks a
10,000,000 assembled-base budget across all target/scaffold pairs before calling the assembler.

Expensive work completes in scratch. Publication then creates `.staging/<id>` on the destination
volume, copies the final artifact set, verifies copied checksums, and atomically renames it to a
final sibling. Normal failures remove their own staging directory. Startup and the administrative
`cleanup-staging` command remove leftovers because no operation survives a container restart.
Selectors ignore dot-prefixed staging/partial paths.

There is no long-running publication lock. The brief's more specific rule governs: a final
no-overwrite check plus same-volume atomic publication is the concurrency boundary. Concurrent
preparation of one genome ID is outside expected use; exactly one publication can win.

Only genome-preparation APIs receive a registry publication capability. Guide design receives an
immutable `VerifiedGuideGenome` containing only the exact point-of-use-verified Bowtie prefix; it
does not receive registry mutation methods or trust a stored capability flag. Homarm receives a
`VerifiedHomarmGenome` containing only the checksum-verified normalized reference and sequence
inventory. Both workflows must leave every manifest-declared checksum unchanged. No online genome
removal exists; administrators stop the application before
destructive removal.

## Pinned-engine genome artifacts

Inspection applies to CHOPCHOP commit `a5638846852368ceb524241261fcfcf774942edf`:

- Version-1 guide requests always use `-F`, so `parseFastaTarget` reads the submitted target while
  off-target enumeration still calls Bowtie 1 with `<BOWTIE_INDEX_DIR>/<genome_id>`.
- Bacterial/yeast Bowtie 1 preparation therefore publishes the six small-index files
  `.1.ebwt`, `.2.ebwt`, `.3.ebwt`, `.4.ebwt`, `.rev.1.ebwt`, and `.rev.2.ebwt` under one declared
  prefix. Large `.ebwtl` indexes are outside the governed scale limit.
- A normalized reference FASTA and `.fai` are durable source/reference artifacts used by Homarm and
  JBrowse. Homarm may additionally declare a version-bound minimap2 `.mmi` index in manifest v1.
- `.2bit` and `.gene_table` are needed by upstream coordinate/gene targeting, not the governed
  FASTA target path. Upstream also reaches `.2bit` for GenBank and non-FASTA primer output; GenBank
  and those coordinate/primer paths are not exposed in version 1.
- Isoform indexes, `.mt` files, SQL data, and transcriptome modes are not version-1 capabilities.

The Milestone 2 real-engine closure test now runs both Cpf1 and Cas9 against a genome published from
the strict manifest. It succeeds using the six declared Bowtie files and leaves every declared
checksum unchanged, so the M0 static enumeration is closed without a manifest schema change. The
Python 3 adapter invokes an argv sequence, writes a per-run CHOPCHOP config containing the verified
index directory, captures stdout/stderr, enforces a per-target timeout, and never imports Python-2
modules. Any future newly required artifact demands an explicit schema change, not an undeclared
file copied into the registry.
