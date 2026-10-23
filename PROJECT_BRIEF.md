# Greenfield CHOPCHOP + Homarm: current design state

Date: 2026-08-05

Status: design brief ready to become an implementation plan; no implementation has started

Destination: `/mnt/internal_hdd/claude_code/crispr-drawer`

This note preserves the decisions reached while assessing a replacement for the inherited
`ccccui`/CHOPCHOP deployment. It is not an implementation plan. Where this note conflicts with
`Webservers/ccccui/claude_context/chopchop_frontend_brief.md`, this note is newer and governs the
successor project.

## Superseded documents and requirements that survive

The user's current ruling also supersedes
`/mnt/internal_hdd/claude_code/tmp/JT_general_uploads/CRISPR_help_spec.md`. That document proposed a
standalone Homarm repository and listed CRISPR guide design, CHOPCHOP integration, genome retrieval,
database persistence, and large donor batches as non-goals. Those repository-boundary and non-goal
rules are no longer active: the successor is one combined guide-design, genome-onboarding, and
Homarm repository; accession fetch, persistence, and multi-FASTA batches are in scope.

The following technical principles from that document remain active:

- a modern Python library is the source of truth, with a thin CLI and thin Streamlit client using
  the same functions;
- raw evidence and stable TSV, GFF3, BEDPE, FASTA/FAI, JBrowse-bundle, and `run_metadata.json`
  exports;
- deterministic coordinate handling, explicit ambiguity, and no biological overclaiming;
- a real-minimap2 synthetic integration fixture containing both an intended positive-strand locus
  and an inverted duplicated locus.

The old requirement to synthesize and align separate `left`, `right`, and `joined` query records is
superseded by complete-donor split alignment. Likewise, no persistent database is planned now, but
that is a simplicity decision rather than a surviving prohibition.

## Scope and source policy

- Build a new, reproducible application rather than extending the inherited image or its
  `docker exec` architecture.
- Preserve CHOPCHOP's algorithms rather than replacing its guide enumeration or scoring models.
  Narrow, documented compatibility and failure-reporting patches to the vendored tree are permitted
  where the pinned engine does not implement its stated semantics.
- The former `bitbucket.org/valenlab/chopchop` origin is no longer publicly available (verified and
  control-tested 2026-08-05). The legacy Dockerfile clones that URL without a ref and is
  therefore unbuildable as written.
- Vendor `github.com/JokingHero/chopchop` at exact commit
  `a5638846852368ceb524241261fcfcf774942edf`. Do not clone it during the image build and do not use a
  submodule. Preserve its license and add an `UPSTREAM.md` containing the URL, commit, import date,
  tree checksum, local patches, and Software Heritage snapshot
  `28618896b70e72d6406d686132560360f04d4c07` for the former Bitbucket origin.
- The user inspected the deployed company container on 2026-08-05 by running `git rev-parse HEAD`,
  `git status --short`, and a numbered excerpt of `chopchop.py` inside `/app/chopchop`. They reported
  commit `a5638846852368ceb524241261fcfcf774942edf`, modified `config.json`, untracked
  `prepare_genome_local.sh`, and the unchanged `args.PAM in "TTTN"` gate at line 3049. This is
  operator-supplied evidence from the deployment host, not a locally reproducible inspection; keep
  the command and output in the new repository's provenance record. It establishes no hidden
  `chopchop.py` patch on that inspected image.
- Follow the MIT license in the source repository, per the user's updated 2026-08-06 decision.
- Target bacterial and yeast genomes. Large-eukaryote scale is explicitly out of scope.
- No GenBank input or output. This is an explicit user ruling: JBrowse tracks replace the old
  annotated-guide GenBank path.
- The existing company `chopchop:ATCC13032` image is already preserved; no migration or archival
  action remains for this project, and the first registered genome will be supplied afresh.

## Initial architecture

Use one non-root application container for the first version:

- Python 3 Streamlit web UI.
- A separate, frozen Python 2.7 interpreter for the pinned CHOPCHOP engine.
- Modern genome-preparation tools and Homarm/minimap2 binaries.
- Separate mounts for fast scratch, the durable genome registry, and durable completed results.
- No Docker socket, `docker exec`, internal service API, queue, spool protocol, database, or scheduler.

All version-1 operations run synchronously with respect to the submitting Streamlit session: genome
preparation, guide design, and Homarm call the shared library/local binaries directly and display
progress while they run. Runs receive unique directories. There is no global job queue or long-lived
registry lock. Other sessions may run computations concurrently and share the container's CPU and
memory. An interrupted active operation may need to be rerun, while completed results persist.

This is deliberately not a small reimplementation of SLS. If durable recovery, queuing, resource
allocation, or substantial concurrent use becomes necessary, integrate with SLS or split out a
worker then instead of growing an ad hoc scheduler here.

The discarded clean-slate alternative had separate web, prep, Python-2 engine, and Homarm services
connected by spool directories. Its privilege and independent-concurrency boundaries were real, but
they did not justify four runtimes, an asynchronous job protocol, stale-job recovery, and mixed
failure modes for this small internal workload. Prep and Homarm remain separate library/CLI domains:
prep is the only code path allowed to mutate the registry, while Homarm and guide design open ready
genomes read-only. That boundary is enforced by APIs, validation, and the publication lock rather
than separate containers in version 1.

Because accession fetch and the legacy engine share one container, version 1 does not claim process-
level egress isolation. The server should bind to `127.0.0.1` by default, with an environment-driven
Compose setting that deliberately changes it to `0.0.0.0` for deployment on the company network. No
authentication is planned initially.

When bound to loopback, retain a maintained Windows launcher equivalent to the existing `connect.bat`
so a non-technical user can open an SSH tunnel and browser without typing commands. When deliberately
bound on the company network, users connect directly in the browser and the tunnel is unnecessary.

## Storage and atomic publication

The VM's large durable storage is slow, so temporary churn and durable artifacts use different
mounts:

- **Fast scratch:** uploads in flight, downloaded archives, unpacking, minimap2 temporary files, and
  per-run working directories. It is disposable and may be empty after a restart.
- **Genome volume:** original normalized genome sources, prepared indexes, per-genome manifests, and
  a staging directory. This is the primary durable state.
- **Results volume:** completed guide tables, Homarm evidence, metadata, and JBrowse ZIPs. Submitted
  target/donor FASTA needed to reproduce a run is retained inside its completed result.

Atomic rename cannot cross filesystems. Perform all preparation and substantive validation in fast
scratch first. Only after the artifact set is complete and validated should publication copy it into
`.staging/<id>` on the destination genome or results volume, verify the copied checksums, and rename
it to its final sibling path on that same volume. The only possible durable interruption residue is
therefore a hidden partial copy from this short final transfer, never a selectable genome. The UI
must ignore `.staging`/`.partial` paths. Never treat a rename from fast scratch to slow bulk storage
as atomic.

Create durable-volume staging only for the short final-copy/publication phase, after expensive work
has completed in scratch. Normal exceptions remove their staging directory in `finally`. Container
startup removes every leftover staging directory because no operation can survive a container
restart, and the unified CLI provides an explicit `cleanup-staging` command for administrative
recovery. This is deterministic orphan cleanup, not a retention daemon or resumable job system.

Version 1 has no automatic retention daemon. Genomes persist until explicitly removed; completed
results persist according to the user-managed results mount. In-flight scratch is disposable. This
keeps the three storage areas without reviving a spool protocol or job-state service.

## Repository and CLI shape

Use one modern Python package and one unified CLI with domain subcommands, for example:

```text
crispr-drawer genome add|fetch|list|inspect|cleanup-staging
crispr-drawer guides design
crispr-drawer homarm check
```

Streamlit calls the same Python functions as the CLI; it does not duplicate domain logic or shell out
to the CLI. The modern library's CHOPCHOP adapter invokes the frozen Python-2 interpreter and vendored
script as a subprocess. Python 3 must never import the vendored Python-2 modules directly.

A reasonable starting repository shape is:

```text
src/crispr_drawer/        modern models, genomes, guides, homarm, exports, CLI, UI adapters
vendor/chopchop/          exact upstream tree, LICENSE, UPSTREAM.md, documented patches
streamlit_app/            thin entrypoint and pages
tests/                    unit, integration, real-tool fixtures, bundle/browser checks
docs/                     architecture, output formats, operations, provenance
Dockerfile                reproducible multi-stage build yielding one runtime image
compose.yaml              one service plus scratch/genome/results mounts
```

The finalized repository and CLI name is `crispr-drawer`, the Python package is `crispr_drawer`, and
the UI title is **The CRISPR Drawer**. The name is a deliberate crisper-drawer joke while still
describing one place that holds guide design, genome onboarding, Homarm, and result bundles. Do not
use `ZebraCHOP`: that name is already used by a current zebrafish-specific CHOPCHOP wrapper and
[PyPI package](https://pypi.org/project/zebrachop/).

## Genome onboarding

- Users can upload genome data or fetch a genome by accession.
- Genome preparation is separate from the Python 2 CHOPCHOP runtime even though both initially ship
  in the same container.
- Prepared genomes live in a persistent registry, not in the image.
- Preparation must validate inputs and publish atomically. A failed or partial preparation must
  never become selectable.
- Upload and accession fetch converge on one normalized FASTA/GFF/provenance input contract.
- Only a fully validated `ready` genome is published into the registry. Work-in-progress and failure
  diagnostics stay outside the selectable registry; retry starts a fresh staging directory.
- Concurrent preparation of the same genome ID is explicitly outside the expected usage. Version 1
  performs a final no-overwrite existence check rather than maintaining a long-running claim/lock.
  An existing ID is rejected; a changed assembly receives a new ID. Published genome directories are
  immutable to guide-design and Homarm runs. Version 1 exposes no online removal; destructive removal
  is an administrative operation performed while the application is stopped, so it cannot race a
  reader.
- Each published genome manifest must at least record its stable ID and display name, source and
  canonical accession when applicable, input checksums, sequence inventory, available capabilities,
  generated artifacts, tool versions, creation time, and schema version. Exact field names remain to
  be specified in the implementation plan.

## Guide-design workflow

- Accept a single FASTA or multi-FASTA. Each record is an independent target and is processed
  sequentially with one shared genome, nuclease, and parameter set.
- Require unique FASTA record IDs and configurable limits on record count and total bases.
- A failure is recorded per target; successful targets remain usable.
- Produce a combined guide table containing the target record ID and retain useful per-target raw
  CHOPCHOP output/logs.

Expose exactly two enzyme modes in version 1: **Cpf1 (Cas12a)** and **Cas9**. Enzyme profiles live in
the shared library, not only in Streamlit, so CLI and UI defaults cannot drift. Selecting an enzyme
autofills its profile; PAM, guide length, maximum mismatches, and scoring method remain editable. A
Reset button restores the selected enzyme's defaults without overwriting user changes on unrelated
Streamlit reruns.

The form retains the current `ccccui` baseline: target FASTA upload, PAM, guide length, maximum
mismatches, captured warnings, result-table preview/download, and an output name derived from the
input. It adds the registered-genome dropdown and enzyme selector; scoring method may live under
advanced options but remains part of the recorded run configuration.

The initial profiles are:

| Setting | Cpf1 (Cas12a) | Cas9 |
|---|---:|---:|
| CHOPCHOP type | `-T 3` | `-T 1` |
| PAM | `TTTM` | `NGG` |
| Guide length | `21` | `20` |
| Maximum mismatches | `3` | `3` |
| Scoring method | `KIM_2018` | `DOENCH_2016` |

The Cpf1 values preserve the current `ccccui` behavior. The 21-base Cpf1 guide is intentional, not
a legacy accident: an optimization study of FnCpf1 editing in *Corynebacterium glutamicum* found its
highest activity with a [21-base crRNA spacer](https://pmc.ncbi.nlm.nih.gov/articles/PMC6432761/).
The Cas9 PAM, guide length, and scoring defaults follow CHOPCHOP's documented traditional Cas9
profile. Both retain the current FASTA,
self-complementarity, whole-target, and one-perfect-off-target-removal behavior (`-F -SC -t WHOLE
--rm1perfOff`). CHOPCHOP's `-g` value is the protospacer length and excludes the PAM. Version 1 adds
no external scoring models: it exposes the pinned KIM 2018 and Doench 2016 implementations, named
as model scores rather than species-calibrated editing probabilities. KIM/DeepCpf1 was trained on
AsCpf1 human-cell data rather than the lab's FnCpf1 bacterial system, and Doench 2016 is not
specifically calibrated for bacteria or yeast; those limits must be visible in the documentation.
Incompatible enzyme/PAM/scoring combinations must be rejected rather than run with a meaningless
score.

### Required vendored CHOPCHOP scoring patches

The pinned engine does **not** currently score the default `TTTM` Cpf1 profile with KIM 2018. The
model was introduced in commit `93bb73b580acaeca34aaed9af8866728bc28694c` with an exact
`args.PAM == "TTTN"` gate. Commit `ea67dac742969ac1e3db16794cfae1237bb207bc` changed that test to
Python string containment, `args.PAM in "TTTN"`, which still rejects `TTTM`; the same line remains at
the pinned commit. This is a longstanding bug, not a regression in the new GitHub publication, and
the unmodified live container reproduces it.

Patch the gate in the vendored tree using real IUPAC-language containment. A requested PAM is
supported when it has the same length as the model PAM and, at every position, the concrete bases
represented by the requested IUPAC symbol are a subset of those represented by the model symbol.
Reuse CHOPCHOP's existing IUPAC expansion table where practical. Thus `TTTM`, `TTTV`, `TTTA`, and
`TTTN` are valid subsets of the model's `TTTN` domain, while an incompatible or differently sized
PAM is rejected. KIM receives the already-concrete guide sequence, so this changes eligibility only,
not the model input or algorithm.

Do not implement this by submitting `TTTN` to CHOPCHOP and filtering `TTTT`/`TTTG` results later.
That would broaden candidate enumeration and off-target analysis, require downstream reranking and
artifact filtering, and fail to preserve the user's selected PAM throughout the run.

The same KIM block has a separate boundary-padding defect. When fewer than six 3-prime context bases
are available, it prepends `N` bases to `prim5` instead of right-padding `prim3`. A moderate shortfall
therefore shifts the 34-base model window; a larger shortfall raises during encoding, and the block's
single bare exception then abandons scoring for every candidate. Fix the padding target and process
context eligibility per candidate so one boundary-adjacent candidate cannot invalidate the batch.

The scorer paths must distinguish two failure classes. A missing weight/model file, incompatible
dependency, model-load failure, or batch-level inference failure is fatal when the user explicitly
selected that scorer and must terminate the run with an actionable diagnostic. A candidate that
lacks the scorer's required flanking context is not a broken run: mark that candidate's score
unavailable with a reason, continue scoring eligible candidates, and surface a warning. A genuine
model output of zero must remain distinguishable from unavailable. Record all vendored patches,
their rationale, and their tests in `vendor/chopchop/UPSTREAM.md`.

The legacy `ccccui` Cpf1 invocation that prompted this investigation is:

```text
-Target <target.fasta> -F -G <genome> -SC -scoringMethod KIM_2018 -T 3
-M TTTM --maxMismatches 3 -g 21 -t WHOLE --rm1perfOff
```

The user reconfirmed on 2026-08-05 that the deployed GUI emits nonzero KIM scores at `-g 21` when
the existing KIM PAM gate is satisfied. The source supports that observation: CHOPCHOP adds the PAM
length to `-g`, constructs a sequence from four upstream bases, the PAM/protospacer, and six
downstream bases, and passes its first 34 bases to the network. With a four-base PAM and `-g 21`, the
actual model window is therefore four upstream, four PAM, 21 protospacer, and five downstream bases.

That differs from the KIM authors' [34-base reference
input](https://github.com/MyungjaeSong/Paired-Library/blob/DeepCRISPR.info/DeepCpf1/input_example.txt),
which uses four upstream, four PAM, 23 protospacer, and three downstream bases. This distinction is a
calibration caveat, not evidence that CHOPCHOP fails to compute a score. Preserve the current
21-base guide default and CHOPCHOP's exact 34-base assembly as a ranking heuristic for the lab's
FnCpf1/*C. glutamicum* workflow. Label it **CHOPCHOP KIM 2018 score**, not a reference-equivalent
DeepCpf1 prediction or a calibrated editing probability. Do not silently change the guide to 23
bases or change the 21-base window while fixing the `TTTM` eligibility gate. If the editable guide
length is changed from 21, record the resulting 34-base window layout and show the same calibration
caveat.

The frozen Python-2 runtime must prove the KIM_2018 path with pinned `keras==2.2.4`,
`theano==1.0.5`, and the vendored `models/Seq_deepCpf1_weights.h5`; preserving a generic model
directory is not sufficient. It must likewise prove Doench 2016 with the compatible pinned
scikit-learn runtime and `models/Doench_2016_18.01_model_nopos.pickle`. The legacy image
did not install scikit-learn even though the upstream Python-2 requirements pin
`scikit-learn==0.18.1`, so starting the Cas9 mode is not evidence that scoring works. Candidates too
close to a short target FASTA boundary to supply either model's required flanking context must be
identified as unscorable rather than reported as a scored zero; other eligible candidates in the
same target must still receive scores. At the default 21-base Cpf1 setting, eligibility requires the
complete four-upstream/four-PAM/21-protospacer/five-downstream window.

The scoring acceptance suite must establish all of the following with fixed inputs and expected
values:

- `TTTM` enumeration returns only `TTTA`/`TTTC` PAM candidates, never `TTTT`/`TTTG` candidates;
- a 21-base `TTTN` fixture matches the exact nonzero KIM output of the deployed `ccccui`, establishing
  backward compatibility before freezing that value as a local regression baseline;
- a concrete 21-base candidate present in both patched `TTTM` and existing `TTTN` runs receives the
  identical KIM score;
- a separate 23-base fixture matches the authors' reference implementation for the identical
  34-base window, proving that the vendored model and runtime are loaded correctly without changing
  the 21-base application default;
- at least one known Cas9 candidate matches a separately invoked upstream Rule Set 2/no-position
  reference using the same 30-base window and model asset, followed by a frozen local regression
  value;
- a target containing an eligible candidate plus a boundary-adjacent candidate scores the former,
  marks only the latter unavailable, and proves the corrected 3-prime padding cannot shift a model
  window or abandon the batch;
- the stored metadata identifies the exact 34-base input layout used for every supported guide
  length; and
- deliberately missing or incompatible scorer dependencies/models fail clearly instead of yielding
  zeros or an apparently successful result.

The guide-design JBrowse bundle is target-local:

- The submitted target FASTA records are the JBrowse reference sequences.
- A generated guide GFF3 is placed on those target sequences only.
- Do not back-map guides onto the registered whole-genome assembly.
- Do not create guide off-target tracks. Off-target scores and counts remain in the guide table.
- An optional user GFF3 may be included as an annotation track and must otherwise remain untouched.
  Plain GFF3 is supported by JBrowse. For a one-record target, the FASTA record may be renamed to
  the one unambiguous GFF sequence ID. For multi-record input, require the GFF sequence IDs to match
  the FASTA IDs rather than guessing a mapping. Any accepted rename happens before guide design and
  propagates to the guide table, guide GFF3, and JBrowse configuration; `run_metadata.json` records
  the original FASTA ID as an alias.

The downloadable ZIP is a JBrowse-ready result directory, not a bundled copy of the JBrowse
application. It contains relative-path configuration, target FASTA/FAI, guide GFF3, optional original
annotation GFF3, guide table, run metadata, and the local-launch compatibility files established by
the `cc_gcev`/`reannot` bundle pattern.

## Homarm workflow: complete donors, not supplied arms

Accept a complete linear donor sequence, including its insert/payload. A multi-FASTA contains one
complete donor design per record. All records in a submission are compared with one selected genome.

Do not require separate left, right, or joined sequences. Do not synthesize a joined sequence. Align
each complete donor as supplied and retain its split alignment evidence. A single minimap2 invocation
can align all multi-FASTA records; the query record ID keeps every segment associated with its donor.
Version 1 intentionally has no separate left/right input mode; complete donor records are required.

### Existing evidence in GCEV

This approach is already implemented and tested for donor placement in the sibling `cc_gcev`
repository at commit `bbc8a7f5340c90fdee051e76625450144f5cdf5d`. As inspected on 2026-08-05,
that commit is on `feature/igv-nearest-feature-stopgap` (and its matching origin branch), not on
`main`; reuse must therefore cite the commit rather than assume donor handling is present on main.

- `modules/local/donor_align/main.nf` aligns complete donor multi-FASTA records with minimap2 2.30
  using the `asm5` preset while preserving primary, secondary, and supplementary alignments.
- `bin/summarize_donor_placements.py` reconstructs split chains from reciprocal SAM `SA` links and
  retains partial, ambiguous, reverse-strand, and absent evidence.
- Its deterministic `donor_exact` fixture is a 3,600 bp complete donor consisting of a 300 bp left
  arm, a 3,000 bp cassette, and a 300 bp right arm. It aligns end-to-end to the edited query assembly.
  Against the parent, where the payload is absent, minimap2 reports the left arm as the primary
  segment and the right arm as a supplementary segment at the adjacent genomic locus.
- The fixture suite also exercises mismatches, reverse placement, repeated full placements, partial
  placement, absent donors, low-scoring short sequence, and terminal arms whose hits are at unrelated
  loci.

This establishes that complete-donor alignment is viable and that a multi-FASTA does not require
left/right/join input bookkeeping.

The surviving inverted-duplication integration fixture must be adapted to this model: submit one
complete donor containing its payload and verify that terminal split evidence finds both the intended
positive-strand locus and a compatible inverted duplicate, while isolated one-sided terminal hits
remain visible but are not promoted to pairs.

### Homarm interpretation differs from GCEV's placement verdict

GCEV asks whether most of the complete donor is present in an assembled genome. It therefore labels
a chain by the fraction of the whole donor covered by aligned intervals. That is appropriate for
edit verification but wrong as Homarm's primary success criterion: a deliberately novel insert is
expected not to align to the unedited reference.

Homarm should instead identify and report compatible terminal split alignments for each donor:

- one segment reaches the donor's left end and another reaches its right end;
- both map to the same reference contig;
- their strands and genomic order are compatible with one donor placement;
- the genomic separation/junction is reported explicitly;
- repeats and alternative compatible pairs remain visible and ranked rather than silently discarded.

How well this works depends mainly on the arms. Long, distinctive arms should align robustly even
with a large non-genomic insert between them. Short arms may fall below minimap2's seed or score
threshold, and repetitive arms may yield many alternatives. Opposite-strand, reversed-order,
different-contig, one-sided, and absent evidence must be classified rather than forced into a pair.
The GCEV policy is a strong starting point, but Homarm needs fixtures representative of real donor
lengths, arm lengths, divergence, repeats, circular-reference boundaries, and payload sizes before
freezing its preset and thresholds.

### Homarm outputs

Retain a complete, auditable result bundle:

- selected reference FASTA and index;
- submitted donor multi-FASTA and index;
- complete PAF/alignment evidence;
- combined hit and candidate-pair tables keyed by donor record ID;
- GFF3 placement tracks and BEDPE pair/junction representation where useful;
- per-donor status and diagnostics;
- run metadata and frozen alignment policy;
- a relative-path JBrowse configuration and one downloadable JBrowse-ready ZIP.

Unlike guide design, Homarm's genome-scale placement tracks are central output and remain in scope.

## Streamlit fit

The interface-overhaul [brief](docs/interface-overhaul/BRIEF.md) now governs UI direction. Phase 3
provides a full NiceGUI site for genome management, guide submission, manual picking, Homarm and
completed results in one service/container. Its sidebar and form grouping follow the Streamlit
site. Streamlit remains the default until Phase 4; the picker-only entrypoint stays compatible.
Both UIs call the same library and preserve engine/scorer, immutable publication and selection
contracts. NiceGUI executes blocking work via I/O threads with tab-bound duplicate exclusion,
worker-owned snapshots and visible errors; disconnect may leave work running until completion,
while restart never resumes it. Result discovery reads metadata only; a full ZIP audit is explicit.
See [operations](docs/operations.md#full-nicegui-site-phase-3) for switching, isolation and upload
spool/capacity requirements. The following describes the retained Streamlit baseline.

The current workload remains suitable for Streamlit:

- upload FASTA/GFF inputs;
- invoke pinned command-line programs on the server;
- show per-record progress and result tables;
- persist completed run directories;
- offer the finished JBrowse/result directory as one ZIP download.

Uploads and generated archives are expected to stay comfortably within the bacterial/yeast-scale
limits. The UI must copy uploads immediately into a unique run directory and must not treat
Streamlit session state as durable job storage. A browser disconnect or container restart does not
resume an in-flight operation; the absence of a spool and recovery state is an intentional version-1
tradeoff.

## Open decisions before implementation

1. Finalize the genome-registry manifest schema within the publication lifecycle above.
2. Define Homarm terminal-anchor compatibility, ranking, and default minimap2 policy using real donor
   examples and purpose-built fixtures.
3. Confirm deployment-specific mount paths, ports, and accession sources.
4. Write the implementation plan and acceptance criteria in the new repository rather than extending
   the stale `ccccui` implementation.
