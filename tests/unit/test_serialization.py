import math

import pytest

from crispr_drawer.serialization import canonical_json_bytes, stable_tsv_bytes


def test_canonical_json_is_sorted_compact_unicode_and_newline_terminated() -> None:
    value = {"z": [3, True, None], "a": "β"}

    assert canonical_json_bytes(value) == b'{"a":"\xce\xb2","z":[3,true,null]}\n'


def test_canonical_json_rejects_non_finite_numbers() -> None:
    with pytest.raises(ValueError):
        canonical_json_bytes({"value": math.nan})


def test_stable_tsv_uses_declared_order_and_rfc_quoting() -> None:
    rendered = stable_tsv_bytes(
        ("id", "note", "available"),
        ({"available": False, "note": "tab\there", "id": "guide-1"},),
    )

    assert rendered == b'id\tnote\tavailable\nguide-1\t"tab\there"\tfalse\n'


def test_stable_tsv_rejects_schema_drift() -> None:
    with pytest.raises(ValueError, match="exactly"):
        stable_tsv_bytes(("id", "score"), ({"id": "guide-1"},))
