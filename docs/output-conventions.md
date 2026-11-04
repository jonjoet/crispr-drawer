# Output and coordinate conventions

These rules apply to every modern-library artifact unless a versioned format document says more.

## Text and ordering

- Text is UTF-8 with `\n` line endings and a terminal newline.
- JSON uses sorted object keys, compact separators, finite numbers, and no ASCII escaping.
- TSV columns are fixed by schema; rows use deterministic biological keys rather than filesystem or
  dictionary iteration order. Tabs/newlines/quotes are CSV-quoted with a tab delimiter.
- FASTA record order follows validated input order. Generated feature rows use sequence order, start,
  end, strand, stable type rank, and stable ID as their final tie-breakers.
- ZIP member names are relative POSIX paths, safe from traversal, and written in sorted order with a
  frozen timestamp and permissions.
- Hashes are lowercase SHA-256 over exact stored bytes. Metadata paths are relative POSIX paths and
  cannot escape their bundle root.

Timestamps and tool versions are explicit inputs to metadata construction. Tests freeze them when
asserting deterministic bytes; production records the actual UTC event time.

## Coordinates

The internal model uses zero-based, half-open intervals `[start, end)` with `start < end`.

| Format | Convention | Conversion from internal `[start, end)` |
|---|---|---|
| TSV | Explicit per-column schema; default zero-based half-open | `start`, `end` unchanged |
| BED/BEDPE | Zero-based half-open | unchanged |
| PAF | Zero-based half-open query and target fields | unchanged |
| SAM | One-based leftmost POS plus CIGAR | parsed into an internal half-open interval |
| GFF3 | One-based inclusive | `start + 1`, `end` |

Strand is one of `+`, `-`, or `.` only where a format permits unknown. Circular-origin evidence is
represented as explicit component intervals rather than an invalid interval with `start > end`.
Every TSV schema names its coordinate convention in the corresponding format documentation and
`run_metadata.json`.

The M2 combined guide table converts CHOPCHOP's one-based printed start into explicit
`target_start_0`/`target_end_0` zero-based half-open coordinates on the submitted target record; the
public `target_location` restores the accepted target ID when an internal engine alias is needed.
Raw stdout and `raw/<target>/target-id-map.json` preserve the engine location and ID mapping.
Available CHOPCHOP score fields
use two decimal places and unavailable values render as `NA`, matching the retained raw table. A
genuine numeric zero remains `0.00`, never `NA`; the associated reason remains in captured engine
warnings/raw evidence. Other stable TSV schemas use an empty value plus a machine-readable reason
unless their versioned format explicitly declares another token. Ambiguous Homarm alternatives
remain separate ranked rows.

The M3 `guides.gff3` maps each internal interval to one-based inclusive coordinates, orders features
by submitted sequence order and interval, uses a stable generated ID, and writes an unavailable
score as `.`. Its sequence IDs are the accepted target-reference IDs after any governed one-record
GFF alias. The original ID remains in `run_metadata.json`; the exact submitted FASTA bytes are also
retained under `inputs/`.

Guide ZIPs contain one `<result-id>.jbrowse/` prefix. Members are regular files in sorted path order,
use the frozen `1980-01-01T00:00:00` ZIP timestamp, and receive fixed `0644` permissions except the
Linux resolver at `0755`. The archive is a deterministic transport wrapper over the validated result
directory: `run_metadata.json` inventories and checksums every payload file except itself and the ZIP,
whose members are independently checked byte-for-byte before publication.

## Guide geometry source trace

Source: vendored CHOPCHOP `a5638846852368ceb524241261fcfcf774942edf`,
[`chopchop.py`](../vendor/chopchop/chopchop.py), plus applied
[`0001-scoring.patch`](../vendor/chopchop/LOCAL_PATCHES/0001-scoring.patch).
The modern adapter is [`guides.py`](../src/crispr_drawer/guides.py); the reader/geometry implementation
is [`guide_results.py`](../src/crispr_drawer/guide_results.py). No vendor changes are part of Phase 1.

- `main`, upstream line 2847, adds `len(args.PAM)` to the requested spacer size. The printed
  interval therefore includes PAM and spacer; it is not just a spacer interval.
- `eval_CPF1_sequence` (1787–1880) matches the PAM at the oriented prefix, generates reverse
  complements for alignment, and retains the input-strand label in FASTA candidate names.
- `eval_CRISPR_sequence` (1895–1988) matches a suffix PAM on the oriented guide, likewise reversing
  alignment candidates while retaining strand labels. Reverse candidates match the complement
  PAM at the target slice's prefix.
- `Guide.__init__` (304–362) reads that strand, computes one-based `self.start` from the candidate
  position, and sets `strandedGuideSeq` in guide orientation according to alignment flag. The
  adapter's `_target_interval` subtracts one from the printed leftmost start and adds the full
  printed sequence length. It does not reverse the sequence.
- `Guide.__str__` and `Cpf1.__str__` print `strandedGuideSeq`. The local patch changes efficiency
  formatting and selected scorers, not orientation or coordinates. Its KIM window uses the entire
  oriented guide-plus-PAM; its Doench window explicitly separates the suffix PAM.
- `main` prints `i+1` over each invocation's `sortedOutput` (3247–3265). The adapter invokes the
  engine separately per target. Thus positive rank is unique per target within one result; it is
  not stable between searches. GFF3 `guide-000001` IDs remain a separate positional export index.

For the published interval `[s,e)` and recorded PAM length `p`:

| Profile | Strand | PAM interval | Spacer interval | Oriented sequence split |
|---|---|---|---|---|
| cpf1 | + | `[s,s+p)` | `[s+p,e)` | prefix PAM, remaining spacer |
| cpf1 | - | `[e-p,e)` | `[s,e-p)` | prefix PAM, remaining spacer |
| cas9 | + | `[e-p,e)` | `[s,e-p)` | spacer, suffix PAM |
| cas9 | - | `[s,s+p)` | `[s+p,e)` | spacer, suffix PAM |

The reader checks each full sequence against the target slice (reverse-complemented for minus),
recorded spacer length, and profile-compatible IUPAC PAM pattern. Returned PAM/spacer strings are
already guide-oriented; assembly inserts the spacer directly. The unit tests use non-palindromic,
hand-computed examples for all four cases and target edges; real-engine integration checks both
profiles and strands. These coordinates refer to submitted targets, never whole-genome mappings.

**Cut information is unavailable for both exposed profiles.** The supported argv selects
`KIM_2018` or `DOENCH_2016` and never enables `--repairPredictions`. `resultCoords` records start,
score, total guide length, and strand; the `cutcoords.json` path (3307–3336) adds rank/display tiers,
not a cleavage offset. The separate inDelphi path (3171–3193) assumes a Cas9 cut three bases before
the PAM for repair prediction, but is conditional on an option not exposed here. The local scoring
patch defines scoring windows and unavailable-score reasons, not cleavage. Neither supported
execution path provides a validated cut contract, including the staggered Cas12a event. Geometry
therefore returns `cut_positions=None` and an explicit reason; consumers omit cut markers. No
midpoint, conventional offset, or inferred stagger is substituted. Future supported cuts would use
interbase positions, not intervals over bases.
