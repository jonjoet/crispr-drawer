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

Unavailable scores are represented by an empty/tabular value plus a machine-readable reason; a
genuine numeric zero remains `0`. Ambiguous Homarm alternatives remain separate ranked rows.
