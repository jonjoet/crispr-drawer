"""Source-ordered selection tables and strict, self-contained long/wide imports."""

from __future__ import annotations

import hashlib
import tempfile
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from crispr_drawer.config import StorageConfig
from crispr_drawer.errors import InputValidationError, PublicationError
from crispr_drawer.files import sha256_file
from crispr_drawer.guide_exports import _validate_result_id
from crispr_drawer.guide_results import (
    guide_geometry,
    load_guide_result,
    parse_guide_row,
    parse_integer,
    read_tsv,
    validate_guide_id,
)
from crispr_drawer.guides import _TARGET_ID, GuideParameters
from crispr_drawer.models import _SHA256, validate_genome_id
from crispr_drawer.publication import publish_tree
from crispr_drawer.selections import LoadedSelection, refuse_symlinks, validate_cap
from crispr_drawer.serialization import JsonValue, canonical_json_bytes, stable_tsv_bytes

LONG_SCHEMA = "crispr-drawer/selected-guides-long/v1"
WIDE_SCHEMA = "crispr-drawer/selected-guides-wide/v1"
COMMON_FIELDS = (
    "schema_version",
    "result_id",
    "run_metadata_sha256",
    "selection_id",
    "selection_name",
    "max_guides_per_target",
    "target_order",
    "target_id",
    "original_fasta_id",
)
GUIDE_FIELDS = (
    "guide_order",
    "guide_id",
    "rank",
    "spacer_sequence",
    "pam_sequence",
    "enzyme",
    "pam_pattern",
    "guide_length",
    "target_start_0",
    "target_end_0",
    "strand",
    "gc_percent",
    "self_complementarity",
    "score_label",
    "score",
    "off_targets_mm0",
    "off_targets_mm1",
    "off_targets_mm2",
    "off_targets_mm3",
)
LONG_FIELDS = COMMON_FIELDS + GUIDE_FIELDS


@dataclass(frozen=True, slots=True)
class SelectionTable:
    """Normalized long rows plus explicitly labelled source provenance."""

    rows: tuple[dict[str, str], ...]
    provenance: dict[str, JsonValue]
    max_guides_per_target: int


def selection_table(loaded: LoadedSelection) -> SelectionTable:
    # Revalidate at the export boundary, including exact source metadata bytes.
    result = load_guide_result(loaded.result.directory)
    selection = loaded.selection
    selection.validate(result)
    targets = {
        target.target_id: (index, target) for index, target in enumerate(result.targets, start=1)
    }
    counts: Counter[str] = Counter()
    rows = []
    for guide in result.guides:
        if guide.guide_id not in selection.guide_ids:
            continue
        row = guide.row
        counts[row.target_id] += 1
        order, target = targets[row.target_id]
        values = {
            "schema_version": LONG_SCHEMA,
            "result_id": result.result_id,
            "run_metadata_sha256": result.run_metadata_sha256,
            "selection_id": selection.selection_id,
            "selection_name": selection.name,
            "max_guides_per_target": str(selection.max_guides_per_target),
            "target_order": str(order),
            "target_id": target.target_id,
            "original_fasta_id": target.original_fasta_id,
            "guide_order": str(counts[row.target_id]),
            "guide_id": guide.guide_id,
            "rank": guide.fields["rank"],
            "spacer_sequence": guide.geometry.spacer_sequence,
            "pam_sequence": guide.geometry.pam_sequence,
            "enzyme": result.parameters.profile.key,
            "pam_pattern": result.parameters.pam,
            "guide_length": str(result.parameters.guide_length),
            "target_start_0": guide.fields["target_start_0"],
            "target_end_0": guide.fields["target_end_0"],
            "strand": row.strand,
            "gc_percent": guide.fields["gc_percent"],
            "self_complementarity": row.self_complementarity,
            "score_label": result.parameters.score_label,
            "score": guide.fields[result.parameters.score_label],
            **{f"off_targets_mm{i}": guide.fields[f"off_targets_mm{i}"] for i in range(4)},
        }
        rows.append(values)
    provenance: dict[str, JsonValue] = {
        "schema_version": "crispr-drawer/selection-export/v1",
        "input_kind": "saved_selection",
        "selection": selection.to_json(),
        "selection_record_sha256": loaded.record_sha256,
        "targets": [
            {
                "target_id": t.target_id,
                "original_fasta_id": t.original_fasta_id,
                "status": t.status,
                "error": t.error,
                "guide_count": t.guide_count,
                "selected_count": counts[t.target_id],
            }
            for t in result.targets
        ],
    }
    return SelectionTable(tuple(rows), provenance, selection.max_guides_per_target)


def wide_fields(max_count: int, guide_fields: tuple[str, ...] = GUIDE_FIELDS) -> tuple[str, ...]:
    return (
        COMMON_FIELDS
        + ("selected_count",)
        + tuple(
            f"guide_{index}_{field}" for index in range(1, max_count + 1) for field in guide_fields
        )
    )


def table_bytes(table: SelectionTable, layout: str) -> bytes:
    if layout == "long":
        return stable_tsv_bytes(LONG_FIELDS, table.rows)
    if layout != "wide":
        raise InputValidationError("reusable table layout must be long or wide")
    groups: dict[str, list[dict[str, str]]] = {}
    for row in table.rows:
        groups.setdefault(row["target_id"], []).append(row)
    fields = wide_fields(max((len(group) for group in groups.values()), default=0))
    rows = []
    for group in groups.values():
        values = dict.fromkeys(fields, "")
        values.update({field: group[0][field] for field in COMMON_FIELDS})
        values["schema_version"] = WIDE_SCHEMA
        values["selected_count"] = str(len(group))
        for index, row in enumerate(group, start=1):
            values.update({f"guide_{index}_{field}": row[field] for field in GUIDE_FIELDS})
        rows.append(values)
    return stable_tsv_bytes(fields, rows)


def export_selection(
    loaded: LoadedSelection,
    layout: str,
    destination: Path,
    storage: StorageConfig,
) -> Path:
    table = selection_table(loaded)
    if layout == "original":
        result = loaded.result
        fields = result.fieldnames
        selected = set(loaded.selection.guide_ids)
        data = stable_tsv_bytes(fields, (g.fields for g in result.guides if g.guide_id in selected))
    else:
        data = table_bytes(table, layout)
    provenance = dict(table.provenance)
    provenance["layout"] = layout
    return publish_export(destination, {"selected-guides.tsv": data}, provenance, storage)


def import_selection_table(path: Path, *, max_input_bytes: int = 20_000_000) -> SelectionTable:
    refuse_symlinks(path)
    if not path.is_file() or path.stat().st_size > max_input_bytes:
        raise InputValidationError("selection table must be a regular file within the size limit")
    try:
        data = path.read_bytes()
    except OSError as error:
        raise InputValidationError("cannot read selection table") from error
    fields, raw_rows = read_tsv(data)
    if not raw_rows:
        raise InputValidationError("empty selection tables cannot assemble constructs")
    legacy = "target_sequence" in fields or "guide_1_target_sequence" in fields
    guide_fields = (
        GUIDE_FIELDS[:3] + ("target_sequence",) + GUIDE_FIELDS[3:] if legacy else GUIDE_FIELDS
    )
    rows = []
    if fields == COMMON_FIELDS + guide_fields:
        if any(row["schema_version"] != LONG_SCHEMA for row in raw_rows):
            raise InputValidationError("unsupported long table schema")
        rows = list(raw_rows)
    else:
        group_width = len(fields) - len(COMMON_FIELDS) - 1
        if group_width < 0 or group_width % len(guide_fields):
            raise InputValidationError("incomplete wide guide groups")
        max_count = group_width // len(guide_fields)
        if fields != wide_fields(max_count, guide_fields):
            raise InputValidationError("unsupported selection table columns")
        seen_targets: set[str] = set()
        for raw in raw_rows:
            if raw["schema_version"] != WIDE_SCHEMA or raw["target_id"] in seen_targets:
                raise InputValidationError("unsupported wide schema or duplicate target")
            seen_targets.add(raw["target_id"])
            count = parse_integer(raw["selected_count"], "selected count", minimum=1)
            if count > max_count:
                raise InputValidationError("selected count exceeds wide groups")
            for index in range(1, max_count + 1):
                guide = {field: raw[f"guide_{index}_{field}"] for field in guide_fields}
                if index > count:
                    if any(guide.values()):
                        raise InputValidationError("unused wide groups must be empty")
                    continue
                if any(value == "" for value in guide.values()):
                    raise InputValidationError("occupied wide groups must be complete")
                if guide["guide_order"] != str(index):
                    raise InputValidationError("wide guide ordinal disagrees with group number")
                row = {field: raw[field] for field in COMMON_FIELDS}
                row.update(guide)
                row["schema_version"] = LONG_SCHEMA
                rows.append(row)
    cap = _validate_import_rows(rows)
    for row in rows:
        row.pop("target_sequence", None)
    rows.sort(key=lambda r: (int(r["target_order"]), int(r["guide_order"])))
    claims = {field: rows[0][field] for field in COMMON_FIELDS[1:6]}
    return SelectionTable(
        tuple(rows),
        {
            "schema_version": "crispr-drawer/selection-export/v1",
            "input_kind": "imported_selection_table",
            "imported_table_sha256": hashlib.sha256(data).hexdigest(),
            "source_claims": cast(dict[str, JsonValue], claims),
            "source_verified": False,
        },
        cap,
    )


def _validate_import_rows(rows: Sequence[Mapping[str, str]]) -> int:
    if not rows:
        raise InputValidationError("selection table contains no guides")
    first = rows[0]
    _validate_result_id(first["result_id"])
    validate_genome_id(first["selection_id"])
    if not _SHA256.fullmatch(first["run_metadata_sha256"]):
        raise InputValidationError("invalid source metadata checksum claim")
    name = first["selection_name"]
    if not name.strip() or len(name) > 200 or any(ord(c) < 32 for c in name):
        raise InputValidationError("invalid selection name")
    cap = parse_integer(first["max_guides_per_target"], "max_guides_per_target", minimum=1)
    validate_cap(cap)
    ids: set[str] = set()
    target_orders: dict[int, str] = {}
    target_info: dict[str, tuple[str, str]] = {}
    ordinals: dict[str, set[int]] = {}
    shared = COMMON_FIELDS[1:6] + ("enzyme", "pam_pattern", "guide_length", "score_label")
    for raw in rows:
        if any(not value for value in raw.values()):
            raise InputValidationError("selection table contains incomplete guide rows")
        if any(raw[field] != first[field] for field in shared):
            raise InputValidationError("conflicting selection provenance/profile metadata")
        target_id = raw["target_id"]
        if not _TARGET_ID.fullmatch(raw["original_fasta_id"]):
            raise InputValidationError("invalid original FASTA ID")
        guide_id = validate_guide_id(target_id, raw["rank"])
        if raw["guide_id"] != guide_id or guide_id in ids:
            raise InputValidationError("duplicate or contradictory guide identity")
        ids.add(guide_id)
        target_order = parse_integer(raw["target_order"], "target order", minimum=1)
        if target_order in target_orders and target_orders[target_order] != target_id:
            raise InputValidationError("target ordinals must be unique")
        target_orders[target_order] = target_id
        info = (raw["target_order"], raw["original_fasta_id"])
        if target_id in target_info and target_info[target_id] != info:
            raise InputValidationError("target metadata is inconsistent")
        target_info[target_id] = info
        guide_order = parse_integer(raw["guide_order"], "guide order", minimum=1)
        occupied = ordinals.setdefault(target_id, set())
        if guide_order in occupied:
            raise InputValidationError("duplicate guide ordinal")
        occupied.add(guide_order)
        defaults = GuideParameters.defaults(raw["enzyme"])
        parameters = GuideParameters(
            defaults.profile,
            raw["pam_pattern"],
            parse_integer(raw["guide_length"], "guide length", minimum=1),
            defaults.max_mismatches,
            defaults.scoring_method,
        )
        parameters.validate()
        if raw["score_label"] != parameters.score_label:
            raise InputValidationError("score label disagrees with enzyme")
        original = dict(raw)
        original[parameters.score_label] = raw["score"]
        start = parse_integer(raw["target_start_0"], "guide start")
        original["target_location"] = f"{target_id}:{start + 1}"
        parsed = parse_guide_row(original, parameters)
        geometry = guide_geometry(
            parsed.sequence, parsed.start, parsed.end, parsed.strand, parameters
        )
        if (
            geometry.spacer_sequence != raw["spacer_sequence"]
            or geometry.pam_sequence != raw["pam_sequence"]
        ):
            raise InputValidationError("spacer/PAM disagree with oriented full guide sequence")
    for occupied in ordinals.values():
        if len(occupied) > cap or occupied != set(range(1, len(occupied) + 1)):
            raise InputValidationError(
                "guide ordinals must be contiguous and within per-target cap"
            )
    return cap


def publish_export(
    destination: Path,
    files: Mapping[str, bytes],
    provenance: dict[str, JsonValue],
    storage: StorageConfig,
) -> Path:
    """Stage every byte, verify it, and publish a new directory without overwriting."""
    destination = destination.absolute()
    refuse_symlinks(destination)
    destination = destination.resolve()
    for root in (storage.results, storage.genomes):
        normalized = root.resolve()
        if destination == normalized or normalized in destination.parents:
            raise InputValidationError("export directory must be outside immutable storage trees")
    if any(
        (parent / "run_metadata.json").exists() or (parent / "manifest.json").exists()
        for parent in destination.parents
    ):
        raise InputValidationError("export directory must be outside immutable bundle trees")
    if destination.exists():
        raise PublicationError("export directory already exists")
    validate_genome_id(destination.name)
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(
            prefix=".selection-export-", dir=destination.parent
        ) as temp:
            source = Path(temp)
            for name, data in files.items():
                (source / name).write_bytes(data)
            provenance = dict(provenance)
            provenance["outputs"] = {
                name: hashlib.sha256(data).hexdigest() for name, data in files.items()
            }
            encoded_provenance = canonical_json_bytes(provenance)
            (source / "provenance.json").write_bytes(encoded_provenance)
            hashes = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
            hashes["provenance.json"] = hashlib.sha256(encoded_provenance).hexdigest()

            def validate(root: Path) -> None:
                if {p.name for p in root.iterdir()} != set(hashes):
                    raise PublicationError("incomplete export inventory")
                if any(sha256_file(root / name) != digest for name, digest in hashes.items()):
                    raise PublicationError("export checksum mismatch")

            return publish_tree(source, destination.parent, destination.name, validate)
    except OSError as error:
        raise PublicationError(f"cannot publish selection export: {error}") from error
