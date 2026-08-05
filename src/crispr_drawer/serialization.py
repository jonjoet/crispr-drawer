"""Canonical serializers for stable machine-readable artifacts."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterable, Mapping, Sequence

type JsonScalar = None | bool | int | float | str
type JsonValue = JsonScalar | list[JsonValue] | dict[str, JsonValue]
type TsvScalar = None | bool | int | float | str


def canonical_json_bytes(value: JsonValue) -> bytes:
    """Serialize JSON as UTF-8, sorted, compact, finite, and newline-terminated."""

    rendered = json.dumps(
        value,
        allow_nan=False,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )
    return (rendered + "\n").encode()


def stable_tsv_bytes(
    fieldnames: Sequence[str], rows: Iterable[Mapping[str, TsvScalar]]
) -> bytes:
    """Serialize exact-schema rows as deterministic UTF-8 TSV."""

    if not fieldnames or len(set(fieldnames)) != len(fieldnames):
        raise ValueError("TSV field names must be non-empty and unique")

    expected = set(fieldnames)
    output = io.StringIO(newline="")
    writer = csv.DictWriter(
        output,
        fieldnames=fieldnames,
        delimiter="\t",
        extrasaction="raise",
        lineterminator="\n",
    )
    writer.writeheader()
    for row in rows:
        if set(row) != expected:
            raise ValueError("TSV rows must match the declared fields exactly")
        writer.writerow({field: _render_tsv_scalar(row[field]) for field in fieldnames})
    return output.getvalue().encode()


def _render_tsv_scalar(value: TsvScalar) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)
