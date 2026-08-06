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
original engine `target_location` string remains as raw provenance. Available CHOPCHOP score fields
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
