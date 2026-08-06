# CRISPR Drawer implementation plan

Date: 2026-08-05

Governing source: [`PROJECT_BRIEF.md`](../PROJECT_BRIEF.md)

This plan turns the design brief into independently reviewable milestones. The brief governs if
this plan is incomplete or inconsistent. Each completed milestone is committed, admitted through
Docker-only verification, and sent to the read-only reviewer with the exact commit and artifact
paths. Test artifacts live outside the checkout under
`/mnt/internal_hdd/claude_code/tmp/crispr-drawer/`; every run directory begins with a `RUN.txt` that
records commit, dirty state, start time, and purpose.

## Delivery rules

- The modern Python library is the only domain-logic source of truth. The CLI and Streamlit pages
  call it directly.
- Python 3 never imports vendored Python-2 CHOPCHOP modules. The adapter invokes the frozen
  interpreter and script as a subprocess with explicit inputs and captured outputs.
- Runtime code is non-root and has no Docker socket, internal API, job queue, database, scheduler,
  or resumable spool.
- Scratch work and expensive validation happen on the fast scratch mount. Publication copies into
  a hidden staging directory on the destination volume, verifies checksums, then atomically renames
  the staging sibling into place.
- Published genomes and completed results are immutable. Hidden `.staging` and `.partial` paths are
  never selectable. Startup and `cleanup-staging` remove abandoned publication directories.
- Genome preparation is the only library domain allowed to mutate the registry. Guide design and
  Homarm receive verified ready-genome views with no registry-write capability.
- Biological ambiguity is data. Partial, absent, repetitive, reverse, and otherwise incompatible
  evidence remains explicit rather than being coerced into a successful verdict.
- GenBank input and output are explicitly unsupported. JBrowse tracks replace annotated-guide
  GenBank files.
- Stable machine-readable outputs are deterministic. Time, tool versions, input checksums, policy,
  warnings, unavailable-score reasons, and coordinate conventions are recorded in metadata.
- No host packages or host-shell tests are used. Builds and tests run in Docker.

## Milestone 0 — repository and executable contracts

### Deliverables

- Initialize `main`, preserve the governing brief, and establish repository-local ignores for
  Python/build/runtime artifacts. Agent state directories are ignored globally.
- Add an Apache-2.0 project license, README, architecture decision record, output/coordinate
  conventions, and operator-supplied legacy deployment provenance.
- Vendor `JokingHero/chopchop` exactly at commit
  `a5638846852368ceb524241261fcfcf774942edf`, without upstream Git metadata; preserve its license
  and record URL, commit, import date, deterministic tree checksum, former deployment evidence, and
  Software Heritage snapshot `28618896b70e72d6406d686132560360f04d4c07` in `UPSTREAM.md`.
- Inspect that exact tree and the reported untracked legacy `prepare_genome_local.sh` provenance to
  enumerate every reference/index artifact the engine consumes before freezing the manifest.
- Scaffold a `src/` package with a unified `crispr-drawer` entry point, typed configuration, and
  deterministic JSON/TSV helpers; add thin placeholder Streamlit entry points without duplicating
  domain logic.
- Establish a reproducible Docker development/test image, Compose skeleton, formatting/static/unit
  commands, and a non-root runtime smoke test.
- Record dependency and base-image versions explicitly. No dependency is installed on the host.

### Acceptance

- A clean Docker build succeeds from the checkout without cloning CHOPCHOP during the build.
- The vendored tree matches its pinned source commit/tree checksum, its required genome artifacts
  are documented from code/config inspection, and no upstream Git metadata is present.
- In the container, package import, CLI help, deterministic-serialization tests, and the non-root
  smoke pass.
- Compose configuration exposes separate scratch, genome, and result mounts and binds Streamlit to
  `127.0.0.1` by default.

## Milestone 1 — genome registry and atomic publication

### Frozen manifest contract

Published genomes contain a canonical `manifest.json` with:

- `schema_version` (`crispr-drawer/genome-manifest/v1`), `genome_id`, `display_name`, `state`
  (`ready` only in a published directory), and UTC `created_at`;
- source kind (`upload` or `accession`), canonical accession when applicable, source URI/provider,
  retrieval time, and source metadata;
- normalized input records with role, relative path, byte count, and SHA-256;
- ordered sequence inventory with exact ID, description, length, alphabet validation, circularity
  when known, and sequence SHA-256;
- capability flags and validation results;
- generated artifacts with role, relative path, byte count, and SHA-256;
- exact tool/runtime versions and preparation parameters.

Unknown fields are rejected within v1. Paths are relative, POSIX, non-escaping, and checksum-bound.
The manifest itself is canonical JSON. A genome is selectable only when its directory name is a
valid stable ID, the manifest validates as `ready`, and every declared artifact verifies.

### Deliverables

- Models and validators for stable IDs, limits, FASTA/GFF inputs, manifests, paths, checksums, and
  registry entries. Configurable onboarding limits cover both sequence count and total genome
  bases so bacterial/yeast scope is enforced before indexing; large-eukaryote inputs fail clearly.
- One normalization pipeline shared by uploads and accession retrieval. It rejects duplicate
  sequence IDs, invalid/empty sequences, unsafe archives/paths, limit violations, and ambiguous
  annotation mappings.
- An accession-fetch adapter using NCBI Datasets, with the exact client/runtime version pinned and
  Docker-probed. Deployment-host outbound access is permitted. Downloads retain raw provider
  provenance before normalizing FASTA/GFF, and transport/provider failures never publish a partial
  genome.
- Preparation adapters for the exact reference/index artifacts required by the later CHOPCHOP and
  Homarm workflows, based on the pinned-engine inspection completed in Milestone 0.
- Same-filesystem publication with late durable staging, copy verification, no-overwrite final
  rename, normal-exception cleanup, startup cleanup, and explicit administrative cleanup.
- `genome add`, `fetch`, `list`, `inspect`, and `cleanup-staging` library/CLI paths.
  There is deliberately no online genome-removal command; destructive removal is an administrative
  operation performed while the application is stopped.

### Acceptance

- Unit/property tests cover manifest/path/FASTA/GFF validation and deterministic bytes.
- Negative tests reject `.gb`/`.gbk` and other GenBank inputs with a clear unsupported-format
  diagnostic, reject configured large-eukaryote scale limits, and prove no online removal surface
  exists.
- Docker integration tests prove upload and accession convergence, ready-only listing, immutable
  no-overwrite behavior, concurrent final-name collision safety, checksum failure, interrupted-copy
  residue invisibility, normal cleanup, and startup/CLI orphan cleanup.
- No failure exposes a selectable partial genome.

The accession gate was resolved on 2026-08-05 with NCBI Datasets `18.34.0`. The Linux AMD64 release
package is pinned by immutable release URL and SHA-256
`80201706460d0b97e32e33b0daa62fa6cb5093d69745170efb0531b5dec40751`. The adapter accepts one exact
versioned `GCF_`/`GCA_` assembly accession, invokes the CLI with argv and a bounded timeout, validates
every ZIP member path before selectively extracting one genomic FASTA and optional GFF3, and retains
the raw NCBI report/catalog/checksum inputs plus download logs and package checksum provenance. The
explicit Docker network probe fetched `GCF_000005845.2` and proved accession/upload convergence
through real Bowtie preparation. Unit negatives cover malformed accessions, unsafe archives,
provider mismatches, version mismatches, and failure cleanup. This completes Milestone 1 acceptance.

## Milestone 2 — pinned CHOPCHOP and guide design

### Deliverables

- Complete `vendor/chopchop/UPSTREAM.md` with the local scoring patch inventory, rationale, and test
  coverage; the exact upstream import and engine artifact inspection were completed in Milestone 0.
- Reproducibly build the separate Python 2.7 environment with pinned `keras==2.2.4`,
  `theano==1.0.5`, compatible `scikit-learn==0.18.1`, exact KIM/Doench model assets, and the engine's
  required native tools.
- Patch KIM eligibility using true IUPAC-language subset containment. `TTTM`, `TTTV`, `TTTA`, and
  `TTTN` are subsets of `TTTN`; incompatible or wrong-length PAMs fail.
- Correct KIM 3-prime context padding and isolate boundary or ambiguous-base ineligibility per
  candidate. Candidate context absence or a non-concrete model-window base produces an unavailable
  reason without abandoning the batch; selected-scorer dependency/model/load/batch failures are
  fatal and actionable. A real score of zero stays distinct from unavailable.
- Shared immutable enzyme profiles expose exactly Cpf1/Cas12a and Cas9 defaults from the brief and
  reject incompatible enzyme/PAM/scorer combinations. Both profiles freeze `-F -SC -t WHOLE
  --rm1perfOff` in addition to their enzyme-specific type, PAM, guide length, mismatch, and scorer.
  Editable Cas9 PAMs remain IUPAC subsets of `NGG`; `NGA` and `NAG` are rejected because the pinned
  Rule Set 2 model is trained on the `NGG` domain.
- A subprocess adapter with argv (never shell command strings), timeouts, resource/error capture,
  explicit genome paths, and normalized result parsing.
- Sequential multi-FASTA processing with unique-ID, record-count, and total-base limits, per-target
  failure isolation, retained raw output/logs, combined guide rows keyed by target ID, and
  reproducibility metadata including exact scorer-window layout. KIM output is labeled exactly
  **CHOPCHOP KIM 2018 score**, never a reference-equivalent DeepCpf1 prediction or calibrated
  editing probability. Upload normalization accepts full IUPAC DNA, while the pinned guide engine
  accepts only `A/C/G/T/N` in a target; other valid IUPAC symbols become explicit per-target
  failures and do not invalidate successful sibling targets.
- `guides design` calls the same library surface intended for Streamlit.

### Acceptance

- The scoring suite proves every fixed-value and failure requirement listed in the brief: TTTM
  enumeration, deployed 21-base compatibility value, TTTM/TTTN equality for a shared candidate,
  authors' 23-base KIM reference, independent Rule Set 2 value using the same 30-base window and
  model asset, mixed eligible/boundary candidates, per-length layout metadata, and fatal
  missing/incompatible scorer assets.
- Adapter tests inspect the actual engine argv: a selected `TTTM` is submitted as `-M TTTM`. The
  implementation must never broaden it to `TTTN` and downstream-filter `TTTT`/`TTTG` candidates.
- Docker real-engine tests prove both enzyme modes and multi-target partial success.
- A real-engine guide-design run against a genome published by the Milestone 1 registry succeeds
  using only the M0-enumerated, manifest-declared artifact set, and the published genome's declared
  checksums are identical before and after the read-only run.
- Image build uses only the vendored source; a network-disabled rebuild/test stage succeeds from a
  prepared build context/cache and never performs an engine clone.

The operator-supplied 21-base KIM gate was resolved on 2026-08-05. For `gene:581`, the pinned raw
score is `96.57281494140625` and legacy `%.0f` rendering is `97`. Across the supplied `TTTN` run, 82
eligible candidates match the deployed integers; the sole deliberate difference is boundary
candidate `gene:923`, which the corrected runtime marks `NA` because five downstream context bases
are unavailable instead of reproducing the shifted deployed score `23`. The final Rule Set 2 gate
was resolved on 2026-08-05 by independently invoking the official Azimuth 2.0 no-position predictor
with the identical `ACCTATCGATGCTGATGCTAGATAAGGTTG` window and CHOPCHOP model asset. Azimuth's
`0.518098527186258` output matches the patched engine's `51.809852718626` percentage exactly at the
frozen precision. This completes Milestone 2 acceptance.

## Milestone 3 — guide exports and target-local JBrowse bundles

### Deliverables

- Stable combined guide TSV, target-local guide GFF3, target FASTA/FAI, raw per-target evidence,
  warnings, and `run_metadata.json` with checksummed artifact inventory. Guide score fields preserve
  numeric values; rendered CHOPCHOP score columns use two decimals and reserve `NA` for unavailable
  candidates.
- Optional GFF3 handling exactly as governed: one-record unambiguous rename before design; for
  multi-record inputs, exact sequence-ID matching only; accepted aliases propagate everywhere.
- Relative-path JBrowse 2 configuration with target FASTA as reference and guide/optional original
  GFF3 tracks. No whole-genome back-mapping and no off-target track.
- Deterministic JBrowse-ready ZIP with the established local-launch compatibility files, not a copy
  of the JBrowse application.
- Atomic result publication using the shared publication primitive.

### Acceptance

- Unit and browser/config tests validate coordinate conversions, alias propagation, relative paths,
  optional annotation preservation, deterministic tables/metadata/ZIPs, and safe archive members.
- A Docker integration fixture opens the bundle configuration and verifies guide features against
  the submitted target reference.

Milestone 3 was implemented on 2026-08-05. Guide runs now retain the exact submitted FASTA,
normalize a separate target reference/FAI, emit stable guide TSV/GFF3 plus warnings and raw evidence,
and publish only after validating the canonical metadata inventory and deterministic ZIP. Optional
plain GFF3 bytes remain unchanged; a one-record alias is reconciled before engine execution, while
multi-record inputs require exact ID-set equality. Portable JBrowse configuration contains only
relative target-local FASTA/GFF3 locations and no whole-genome or off-target track. Linux resolver
tests cover hostile relocatable paths, idempotence, and divergent-output refusal, and the real-engine
Docker fixture verifies every guide feature lies on its submitted target reference.

## Milestone 4 — complete-donor Homarm

### Deliverables

- Inspect and selectively port donor-chain concepts from `cc_gcev` commit
  `bbc8a7f5340c90fdee051e76625450144f5cdf5d`, with provenance and independent tests; do not assume
  the code exists on that repository's `main`.
- Never port GCEV's whole-donor coverage fraction as Homarm's success criterion. A novel payload is
  expected to be absent from an unedited reference; coverage may be descriptive evidence only and
  must never determine the placement verdict.
- Accept one complete donor per unique multi-FASTA record and one ready registered genome. Invoke
  pinned minimap2 once with complete records and retain primary, secondary, and supplementary
  evidence in complete PAF/SAM-derived form.
- Model terminal hits and compatible pairs without synthesizing arms: left/right query-end reach,
  reference contig, strand, reference order, junction/separation, aligned query intervals, mapping
  quality, uniqueness/repetition, and explicit incompatibility reasons.
- Rank all compatible alternatives deterministically while keeping one-sided, opposite-strand,
  reversed-order, cross-contig, partial, repetitive, circular-boundary, and absent evidence visible.
- Produce hit TSV, pair/junction TSV, statuses/diagnostics, GFF3 tracks, BEDPE, selected-reference
  FASTA/FAI, submitted-donor multi-FASTA/FAI, complete alignment evidence, frozen policy, metadata,
  relative JBrowse configuration, and deterministic JBrowse-ready ZIP.
- `homarm check` and Streamlit use the same library call.

### Policy-freeze gate

Use the GCEV `asm5` policy only as a probe baseline. Build purpose-made real-minimap2 fixtures for
long/short/diverged/repetitive arms, large payloads, reverse placements, circular boundaries, and
the required intended-positive plus inverted-duplicate locus. Isolated terminal hits must not be
promoted to pairs. The user will not transfer representative donor data into development, so local
tests must not claim real-data policy validation. Freeze a provisional, explicit policy from the
synthetic matrix, then validate its biological fit with first real data on the deployment VM using
[`first-real-data-vm-acceptance.md`](first-real-data-vm-acceptance.md); record deviations rather than
silently changing thresholds.

### Acceptance

- Unit tests exhaust strand/order/contig/query-end compatibility and deterministic ranking.
- Real minimap2 Docker fixtures prove all evidence classes, multi-record association, intended and
  inverted alternatives, isolated-hit retention, and complete output bundles.
- A donor with an entirely novel, non-aligning payload still yields a compatible terminal pair and
  explicit junction when both terminal arms support it; no whole-donor coverage fraction downgrades
  or fails that result.
- A Homarm run leaves every declared checksum in the selected published genome unchanged.
- The synthetic matrix justifies a documented provisional policy; the first-real-data VM checklist
  records Homarm biological expectations, observed deviations, and the accept/change decision
  without transferring representative donor data into development.

Milestone 4 was implemented on 2026-08-05. The digest-pinned minimap2 2.30-r1287 adapter aligns one
normalized complete-donor multi-FASTA per run and retains the complete SAM across primary,
secondary, supplementary, partial, and unmapped records. The independently implemented interpreter
publishes every hit, compatible/incompatible terminal combination, status, junction, and
genome-scale bundle while holding only a checksum-verified read-only reference view. The provisional
synthetic policy freezes `asm5`, score 40, 100 secondaries at ratio zero, 30-base terminal reach,
and 10,000-base maximum junction separation. Real-tool fixtures cover 80-base short, long, 2%
diverged, repeated, circular, large-payload, intended/inverted, isolated, one-sided, and absent
evidence. `descriptive_query_union_fraction` is excluded from compatibility, status, ranking, and
operator-facing confidence semantics; representative biological fit remains deliberately deferred
to the first-real-data VM checklist.

## Milestone 5 — thin Streamlit application and operations

### Deliverables

- The UI title is **The CRISPR Drawer** with pages for genome onboarding/inspection, guide design,
  Homarm, and completed-result download. Pages call library functions directly.
- Uploads are copied immediately into unique scratch directories. Session state controls form UX
  only and is never treated as durable job/run state.
- Guide forms preserve user edits across unrelated reruns, Reset restores only the selected enzyme
  defaults, advanced scoring remains recorded, warnings/progress/per-target failures are visible,
  completed results remain downloadable after success, and the default output name is derived from
  the input filename.
- One non-root production container with separate frozen Python runtimes and local binaries; one
  Compose service with scratch/genome/result mounts and environment-driven bind address.
- Default loopback bind; deliberate deployment override to `0.0.0.0`; no initial authentication.
  Development defaults use container paths `/scratch`, `/genomes`, `/results`, Streamlit port 8501,
  and named/local volumes. Deployment-specific host paths and port overrides remain environment
  configuration and are documented rather than hard-coded.
- Maintained Windows SSH-tunnel/browser launcher and direct-network instructions.

### Acceptance

- Browser tests cover profile/reset semantics, onboarding ready-only selection, guide partial
  success and warnings, Homarm ambiguity presentation, progress, disconnect limitations, and ZIP
  downloads.
- Container security smoke proves non-root execution, writable mounts only where intended, no
  Docker socket, and loopback/network Compose rendering.

Milestone 5 was implemented on 2026-08-05. The multipage Streamlit client calls the registry,
guide, and Homarm library surfaces directly; upload widgets immediately snapshot bytes into unique
disposable scratch directories, while session state retains only form and upload-reference UX.
Guide profile changes and Reset apply only governed enzyme defaults, completed outputs remain
filesystem-derived downloads, and Homarm presents all statuses and alternatives without adding a
confidence field or allowing descriptive coverage to determine a verdict. The production Compose
service runs as UID/GID 10001 on a read-only root with all capabilities dropped, three configurable
writable mounts, loopback host publication by default, and an explicit trusted-network override.
Chromium fixtures exercise the real renderers and publication validators across ready-only genome
selection, guide partial success, ambiguity, progress, reruns, disconnect limitations, and ZIP
downloads; separate probes cover production navigation, Compose rendering, and runtime security.

## Milestone 6 — release acceptance and handoff

### Deliverables

- Architecture, schemas, coordinate/output formats, provenance, vendored patches, scoring caveats,
  registry administration, backup/restore expectations, staging cleanup, deployment, launcher,
  troubleshooting, and resource/concurrency limitations are fully documented.
- Capture exact image digests/tool versions and generate an SBOM/license inventory.
- Run the complete Docker acceptance matrix from a clean committed tree and preserve every artifact
  directory with its commit-matched `RUN.txt`.
- Provide and complete the first-real-data VM checklist for real genome/guide smoke, Homarm
  biological expectations, checksums/provenance, restart persistence, resources, and deviations.
- Resolve all blocking reviewer findings. Record any user-approved deferrals without silently
  weakening acceptance criteria.

### Acceptance

- Clean rebuild and all unit, integration, real-tool, bundle/browser, negative, deterministic-byte,
  and security tests pass.
- Guide-design and Homarm acceptance runs verify the selected published genome's declared artifact
  checksums are byte-for-byte unchanged before and after each read-only workflow.
- Reviewer approval applies to the exact release commit and cites the exact inspected artifacts.
- The first real genome registration remains an operator action after deployment, as governed.

## Decision ledger

| Decision | Current ruling | Revisit trigger |
|---|---|---|
| Registry manifest | Strict `crispr-drawer/genome-manifest/v1` contract above | Only a demonstrated missing capability; use a schema version change |
| Accession provider | NCBI Datasets 18.34.0, release-package SHA-256 pinned and Docker-probed; deployment-host outbound access is permitted | Provider/API incompatibility, pinned-client update, or deployment network-policy change |
| Deployed 21-base KIM value | Resolved by operator fixture: raw `96.57281494140625`, deployed integer `97`; 82 eligible rows agree and one boundary row is intentionally corrected from `23` to `NA` | Only a different deployed image/source commit or fixture checksum |
| Homarm policy | Provisional policy from the synthetic matrix; representative donor validation is deliberately deferred to the first-real-data VM checklist | First-VM deviations, especially circular/repetitive or arm-length cases |
| Container mount paths | `/scratch`, `/genomes`, `/results`; host paths are Compose environment values | Company deployment constraint |
| Web binding | `127.0.0.1:8501` by default; explicit `0.0.0.0` override | Authentication/network architecture changes |
| Persistence | Immutable filesystem registry/results, no database | Need for online deletion, durable recovery, queues, or substantial concurrency |

The brief mentions a “publication lock” once, but its more specific registry rule rejects a
long-running claim/lock and requires only a final no-overwrite existence check. This plan follows
the specific no-lock rule: late staging plus atomic no-overwrite publication is the concurrency
boundary.
