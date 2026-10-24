# Coordination handoff: interface overhaul

Date: 2026-10-22

From: Claude (Opus 5.5, then Opus 5) — coordinator 2026-10-19 to 2026-10-22
To: Astra (gpt-6-astra) — incoming coordinator
Branch: `interface-overhaul`, at `9c624c8`, clean, **1 commit ahead of `origin/interface-overhaul`** (not pushed)

This document hands over coordination only. It does not change any decision in
`docs/interface-overhaul/BRIEF.md`, which remains the governing document, except that
section 3 below records three user decisions made after the brief was written. Fold those
into the brief before planning; until then, this file is the newer source for them.

## 1. What governs

- `docs/interface-overhaul/BRIEF.md` (commit `17f490f`) — read first. Decisions D1–D10,
  contracts C1–C6, NiceGUI implementation rules, phases 0–4.
- `~/qbk-code/CLAUDE.md` — host rules: tmp evidence and `RUN.txt`, Paseo coordination,
  one writer per checkout, no merge/push without authorization, model name in commit bodies.
- Phase discipline: **each phase gets its own implementation plan and review before
  implementation starts.** Phase 0 is finished; nothing from phase 1 onward is planned yet.

## 2. Status

Phase 0 (prerequisites) is **complete**:

- NiceGUI reference refreshed to 3.18 and browsable: `~/qbk-code/ag-api-ref/nicegui/INDEX.md`
  (start there, then grep `nicegui/pages/`). Use AG Grid **Community** only; never
  `modules="enterprise"`.
- A real completed Cas12a result exists on this host, plus two wider-PAM variants, with
  guide density measured per target. Paths in section 4.

Commits made on this branch during the handover period:

| Commit | What |
|---|---|
| `17f490f` | the brief |
| `9c624c8` | `utils/sample_gene_fasta.py` + README layout line |

`utils/sample_gene_fasta.py` builds a seeded random multi-FASTA of protein-coding genes from a
genome FASTA + NCBI GFF3, in gene orientation, with locus-tag IDs that satisfy the guide-search
target ID rule (`_TARGET_ID` in `src/crispr_drawer/guides.py`). Standard library only; run with
`python3 -I`.

## 3. User decisions made after the brief (2026-10-22)

These came from the user directly and are not yet in `BRIEF.md`. They affect C4, C6 and the
picker. **Do not treat the detail questions below as settled; they are for the phase plan.**

### 3a. Overlapping guides are stacked, genome-browser style

The user asked whether overlapping guides can be stacked the way a genome browser stacks reads
or features. Confirmed as the intended rendering.

Assessment from the outgoing coordinator:

- This is what the brief already calls "rectangles packed into lanes, separated by strand".
  The standard approach applies directly: greedy interval row-packing, walking guides in start
  order and putting each one in the first row whose last guide ends before it starts, with the
  two strands packed as separate groups.
- It is cheap at this scale. Measured worst case on real data is **7 guides over a single
  base** (the 6.3 kb target at TTTN), so about 7 rows per strand bounds the layout. Packing is
  a one-pass computation per target and can be done in Python when a target is loaded, then
  sent to the chart once — which is also what the brief's "do not resend the whole chart on
  each click" rule requires.
- **Stacking alone does not make every guide clickable.** TTTT PAMs produce chains of guides
  offset by 1 bp in poly-T stretches (33 such chains in the TTTN run; the largest is 4
  minus-strand guides starting at target-local 5731–5734 in `CGL_RS03670`, or 5 counting an
  adjacent TTTG guide). Stacked, these are near-identical bars one pixel apart at low zoom.
  Separating them by eye needs zoom; selecting a specific one of them is a job for box-select
  plus the linked table, not for clicking the track. Worth an explicit acceptance case.

### 3b. Picking: a pre-specified number of guides

The user's words: "you can click a pre-specified number". So the operator sets a number of
guides up front and clicking selects up to that number, rather than picking freely.

Open for the plan: is the number per target or per selection; is it a hard cap (further clicks
rejected) or a target the UI counts toward; what happens on re-opening a saved selection that
exceeds a newly lowered number; does box-select respect the cap.

### 3c. Export: selected-guide tables plus real guide constructs

Two export families, both flexible:

1. **A table of selected guides per submitted gene**, in long or wide form (operator's choice).
2. **A CSV and a multi-FASTA of the actual guide constructs** — not just spacers: the guide
   inserted into a construct the operator supplies.

The operator must be able to submit the construct they want guides inserted into, so the
construct is an input, not a hard-coded cassette.

**Pending input:** the user has an existing standalone-HTML construct-assembly prototype of
their own that should serve as the starting point for the construct input, and will identify
which one it is. **Wait for it before designing the construct-input shape**, and ask if it has
not arrived by the time C6 is planned.

Also related, for context rather than reuse:
`~/qbk-code/jt-dockerfiles/Webservers/ccccui/` — the older Streamlit CHOPCHOP Cpf1 frontend for
this same organism, including `annotate_targets.sh`, which writes guides back into a GenBank
file.

This widens C6 well beyond "selected rows of `guides.tsv` in original file order". C6 and the
brief's "Open questions" entry on export formats both need rewriting.

### 3d. Automated guide selection — raised, not decided

The user asked whether there are ideas for **automated guide selection** rather than purely
manual clicking. Nothing is decided; this needs the user's ruling before C4/C6 are planned.

Candidate criteria from the outgoing coordinator, none of them endorsed yet:

- **Top-N by score per target**, which pairs naturally with the pre-specified number in 3b and
  is the obvious default.
- **A minimum spacing constraint**, so the N picks are not all drawn from one cluster. The
  1-bp-offset TTTT chains in 3a are the reason this matters: an unconstrained top-N can return
  several near-identical guides from one poly-T stretch.
- **Position within the CDS**, for example preferring the 5' portion for knockouts.
- **An off-target mismatch threshold**, using the mismatch columns the bundle already carries.
- **Strand balance**, where the biology calls for it.
- **Homopolymer and extreme-GC filters** on the spacer.

The shape worth proposing is **auto-select as a starting point the operator then adjusts by
hand**, not a one-shot answer: it fits the manual picker already being built, and it keeps the
operator responsible for the final set. Two constraints follow from the brief and from Phase 0.
First, **the selection logic belongs in the library, not in UI code** (D-series rule: NiceGUI
pages are thin adapters), so it is testable and reachable from the CLI. Second, **C5 holds** —
these are model scores, not calibrated editing probabilities, and `NA` is distinct from zero,
so any ranking must define how unavailable scores are treated rather than coercing them to 0.

## 4. Phase 0 evidence — exact paths

All three runs used image `crispr-drawer:phase0-9c624c8`
(`sha256:43ed1f566cb9beaa27dcfad3667ab61af95e6d57c7fd81d3a9e3ceab1384ff0a`), genome
`gcf_000011325.1`, targets `sampled-10-genes.fasta`, and cpf1 profile defaults except `--pam`.

**Genome and target inputs** — `~/qbk-code/tmp/cglut-atcc13032-20261022T112704Z/`

| File | What |
|---|---|
| `RUN.txt` | commit `17f490f` |
| `GCF_000011325.1_ASM1132v1_genomic.fna`, `...genomic.gff` | *C. glutamicum* ATCC 13032, the RefSeq reference assembly (one circular chromosome `NC_003450.3`, 3,309,401 bp, no plasmids) |
| `sampled-10-genes.fasta` | the 10 targets, seed `20261022` |
| `verification.txt` | independent pysam re-extraction; 10/10 match, 4 reverse complements correct |
| `download-metadata.json`, `sources.txt` | accession, URLs, SHA-256 |
| `REPORT.txt` | full worker handoff |

**PAM comparison, and copies of all three bundles** —
`~/qbk-code/tmp/cglut-cas12a-pam-compare-20261022T150407Z/`

| File | What |
|---|---|
| `RUN.txt` | commit `9c624c8` |
| `bundle/cglut-cas12a-phase0-20261022t145207z` | TTTM result (147 guides) |
| `bundle/cglut-cas12a-tttv-20261022t150407z` | TTTV result (282 guides) |
| `bundle/cglut-cas12a-tttn-20261022t150407z` | TTTN result (417 guides) |
| `summary.tsv`, `tttm-/tttv-/tttn-measurements.tsv` | per-target status, guides, guides/kb, strand split, max overlap |
| `compare_pams.py`, `comparison.json`, `matched-guides.json` | cross-PAM comparison |
| `COMMANDS.txt`, `logs/`, `REPORT.txt` | every command, its output, full handoff |

The earlier TTTM-only run directory `~/qbk-code/tmp/cglut-cas12a-phase0-20261022T145207Z/`
(232M, `measurements.json`, `measure_bundle.py`, its own bundle copy) is still present but
redundant with the comparison directory above.

**These directories are under the dated tmp sweep.** Nothing outside tmp depends on them, and
the results themselves live in the Docker volume (section 7), but if any of this must survive,
drop a `.nosweep` file in the top-level run directory. Per CLAUDE.md, never cite one of these
artifacts unless its `RUN.txt` matches the tree you are reasoning about.

## 5. Measured facts that bear on the contracts

- **Density is modest.** 5–21 guides/kb at TTTM; worst single-base overlap 3 (TTTM), 4 (TTTV),
  7 (TTTN). Lane packing is not a performance problem at this scale.
- **Guide totals:** TTTM 147, TTTV 282, TTTN 417. By actual PAM: TTTA 44, TTTC 103, TTTG 135,
  TTTT 135.
- **The PAM sets nest.** Every TTTM guide appears in TTTV and every TTTV guide in TTTN, same
  target, strand, interval and sequence, with identical published scores and mismatch counts.
- **TTTT PAMs create 1-bp-offset chains** in poly-T stretches: 33 chains at TTTN, largest 4–5
  guides. See 3a for why this matters to the track and to acceptance.
- **C1: `rank` is unique within every non-empty target** in all three runs — the brief's
  precondition for `<target_id>/<rank>` holds on real data.
- **C1 caveat: rank is not stable across runs.** 133 of 147 TTTM guides have a different rank
  in the TTTV run; 48 of 282 change between TTTV and TTTN. A `<target_id>/<rank>` ID is
  therefore meaningful **only within one result**, which is what the brief already requires —
  but it also means a saved selection cannot be carried to a re-run by rank. If selections
  should ever transfer between runs (TTTM to TTTV, say), they must match on position and
  sequence instead. Decide this in C1/C4; it is not decided.
- **C1 caveat: the GFF3 `Name` format differs from the brief's assumption.** It is
  `CGL_RS14600 guide 1`, not `CGL_RS14600/1`.
- **A real zero-guide failure exists in the fixture.** `CGL_RS06015` fails with "No target
  sites" in all three runs; it genuinely contains no TTTM, TTTV or TTTN site (verified
  independently). Good for the navigator requirement that failed and zero-guide targets stay
  visible and distinguishable.
- Every successful target carries two harmless engine warnings (Theano backend selection,
  NumPy C-API BLAS use). The picker must not present these as target problems.

## 6. Agents

Paseo agents in this project, as of this handoff. Reach them with `send_agent_prompt` by ID;
list them with `list_agents` filtered on `cwd=/home/qbk/qbk-code/crispr-drawer`.

| ID | Model | Status | Role |
|---|---|---|---|
| `10d6c72c-7d4f-4190-b5d3-0101a332f162` | codex/gpt-6.1-sol, high, fast tier | idle | did all Phase 0 work; holds that context |
| `72e81c58-8387-4a4d-98c7-1fdb3a96a418` | claude/claude-opus-5 (was 5.5) | running | the outgoing coordinator session |
| `a57559d9-5044-4066-ae93-9ac662905f00` | claude/claude-opus-5-5, high | idle | asked whether the original Cpf1 paper specified TTN; **blocked by an Opus 5.5 `[bio]` safeguard, never answered** |
| `dc4029de-45e8-4826-919f-2e5275fb16fa` | claude/claude-opus-5-5, high | idle | investigated the agentic backup; found that the HDD backup does include `tmp` (correcting the SSD-only claim) |
| `d3e8e4e5-b359-4bfd-8892-7af7140db910` | claude/claude-opus-5-5, high | closed | earlier turn of the same backup investigation |
| `2bcfb140-16c9-46fa-aa5d-15ab4caad3f8` | codex/gpt-6.1-sol, xhigh | archived | reviewed `BRIEF.md` on 2026-10-19 |

The three Opus 5.5 agents are side chats off the coordinator session, but they are **not**
empty — `dc4029de` produced a real correction, and `a57559d9` holds an unanswered C3-relevant
question. Read them before assuming a topic is fresh.

`10d6c72` is the one worth keeping: it still has the genome, accessions, gene list, bundle
layout and measurement scripts in context, and it has been reliable — its reported numbers
matched independent checks every time. It is labelled a child of `72e81c58`, so finish
notifications were routed to the outgoing coordinator; after handoff, send to it yourself so
the notification comes back to you. Several short "side chat" agents also exist and carry no
task state.

Worker conventions that have worked: give the exact commit, the exact input paths, an explicit
evidence directory with `RUN.txt` written first, explicit limits (no repo edits, no commits, no
container/image/volume removal, what network use is allowed), and a required report-back list
of exact paths. Ask for verification that does not reuse the implementation's own code.

## 7. Operational cautions

- **Docker volumes are not disposable.** `crispr-drawer_genomes` holds `gcf_000011325.1` and an
  older yeast `gca_000146045.2`; `crispr-drawer_results` holds the three new results plus older
  `cln3-guides` and `cln32`. They are unattached between CLI runs, so **`docker volume prune`
  would delete them.** The yeast genome and its results predate this work and may be a useful
  second fixture.
- **Images are shared with another account on this host.** Prune only tags you recognise as
  this project's; never `docker system prune -a`.
- The branch is **1 ahead of origin and unpushed**. Do not push, merge or delete branches
  without the user's say-so.
- **Disk space:** the user cleared the root volume on 2026-10-22 (109G free, was 23G). The user
  does all cleanup personally — investigate and report, but never delete or move files to free
  space.
- `~/qbk-code/disk-cleanup.sh` gained a "Codex release installs" section on 2026-10-19. It is
  not under version control and its pre-edit backup was swept. The edit is additive.
- The old `crispr-drawer:local` image (September, revision `unknown`) is stale; build from HEAD.

## 8. Next step

The Phase 1 plan: library contracts C1–C6 with unit tests and a CLI command to export a saved
selection. Before drafting it:

1. Get the user's answer on automated guide selection (3d).
2. Settle the open detail questions in 3b and 3c.
3. Fold 3a–3c into `BRIEF.md` (C6 and Open questions especially). Follow CLAUDE.md's rules for
   editing planning documents: re-read immediately before editing, prefer a targeted edit with
   a unique anchor over a range replacement, and check `git status`/`git diff` for the file
   first — the user edits these documents between turns.
4. C3 (PAM, protospacer and cut-site semantics per enzyme profile and strand) still has to come
   from the engine, not from sequence length. Nothing in Phase 0 settled it.

Then plan, review, and only then implement.
