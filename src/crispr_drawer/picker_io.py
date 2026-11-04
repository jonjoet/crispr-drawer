"""Blocking picker boundaries, bounded scratch ownership and download packaging."""

from __future__ import annotations

import json
import shutil
import threading
import time
import uuid
import zipfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from crispr_drawer.config import StorageConfig
from crispr_drawer.constructs import Scaffold, assemble_constructs
from crispr_drawer.errors import InputValidationError, PublicationError
from crispr_drawer.gff import Annotation
from crispr_drawer.guide_results import CompletedGuideResult
from crispr_drawer.selection_exports import SelectionTable, export_selection, selection_table
from crispr_drawer.selections import LoadedSelection, SelectionStore, refuse_symlinks

ASSEMBLED_BASE_LIMIT = 10_000_000
TABLE_BYTE_LIMIT = 20_000_000
SCAFFOLD_BYTE_LIMIT = 2_000_000
SCAFFOLD_COUNT_LIMIT = 10
TRANSIENT_SECONDS = 24 * 60 * 60
_live_workspaces: set[Path] = set()
_workspace_lock = threading.RLock()


def hold_workspace(directory: Path) -> None:
    with _workspace_lock:
        _live_workspaces.add(directory)


def release_workspace(directory: Path) -> None:
    with _workspace_lock:
        shutil.rmtree(directory, ignore_errors=True)
        _live_workspaces.discard(directory)


def read_annotations(result: CompletedGuideResult) -> tuple[Annotation, ...]:
    return result.annotations


@dataclass(frozen=True, slots=True)
class AssemblySummary:
    total_bases: int
    issues: tuple[str, ...]


def assembly_summary(table: SelectionTable, scaffolds: tuple[Scaffold, ...]) -> AssemblySummary:
    counts = Counter(row["target_id"] for row in table.rows)
    issues = [
        f"target {key}: {count}/{table.max_guides_per_target} guides"
        for key, count in counts.items()
        if count != table.max_guides_per_target
    ]
    if not counts:
        issues.append("select at least one complete target")
    if not 1 <= len(scaffolds) <= SCAFFOLD_COUNT_LIMIT:
        issues.append("provide 1–10 scaffolds")
    if len({s.scaffold_id for s in scaffolds}) != len(scaffolds):
        issues.append("scaffold names must be unique")
    for scaffold in scaffolds:
        if scaffold.slot_count != table.max_guides_per_target:
            issues.append(
                f"scaffold {scaffold.scaffold_id}: "
                f"{scaffold.slot_count}/{table.max_guides_per_target} slots"
            )
    total = len(counts) * sum(len(seq) for s in scaffolds for _, seq in s.fragments)
    total += len(scaffolds) * sum(len(row["spacer_sequence"]) for row in table.rows)
    return AssemblySummary(total, tuple(issues))


def fresh_saved(store: SelectionStore, selection_id: str, checksum: str) -> LoadedSelection:
    loaded = store.load(selection_id)
    if loaded.record_sha256 != checksum:
        raise PublicationError("saved selection changed; reopen before exporting")
    return loaded


def zip_outputs(directory: Path, names: tuple[str, ...]) -> Path:
    archive = directory.parent / "download.zip"
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as output:
        for name in (*names, "provenance.json"):
            output.write(directory / name, name)
    return archive


def table_download(
    store: SelectionStore, selection_id: str, checksum: str, layout: str, workspace: Path
) -> Path:
    loaded = fresh_saved(store, selection_id, checksum)
    directory = export_selection(loaded, layout, workspace / "output", store.storage)
    return zip_outputs(directory, ("selected-guides.tsv",))


def construct_download(
    table: SelectionTable, scaffolds: tuple[Scaffold, ...], workspace: Path, storage: StorageConfig,
    restriction_enzymes: tuple[str, ...] = (),
) -> Path:
    summary = assembly_summary(table, scaffolds)
    if summary.total_bases > ASSEMBLED_BASE_LIMIT:
        raise InputValidationError(
            f"assembly is {summary.total_bases:,} bases; "
            f"UI limit is {ASSEMBLED_BASE_LIMIT:,} assembled bases"
        )
    if summary.issues:
        raise InputValidationError("incomplete assembly: " + "; ".join(summary.issues))
    directory = assemble_constructs(
        table, scaffolds, workspace / "output", storage, restriction_enzymes=restriction_enzymes
    )
    names: tuple[str, ...] = ("constructs.csv", "constructs.fasta")
    if restriction_enzymes:
        names += ("restriction-sites.tsv",)
    return zip_outputs(directory, names)


def construct_screening_summary(archive: Path) -> str:
    with zipfile.ZipFile(archive) as source:
        provenance = json.loads(source.read("provenance.json"))
    return str(provenance.get("restriction_screening", {}).get("summary", ""))


def saved_table(store: SelectionStore, selection_id: str, checksum: str) -> SelectionTable:
    return selection_table(fresh_saved(store, selection_id, checksum))


def new_workspace(storage: StorageConfig) -> Path:
    """Each upload/export owns a marked directory, retained for downloads for 24 hours."""
    root = storage.scratch / "picker-transients"
    refuse_symlinks(root)
    root.mkdir(parents=True, exist_ok=True)
    directory = root / uuid.uuid4().hex
    directory.mkdir(mode=0o700)
    (directory / "lease.json").write_text(
        json.dumps({"schema": "picker-transient/v1", "expires": time.time() + TRANSIENT_SECONDS})
    )
    return directory


def expire_workspaces(storage: StorageConfig) -> None:
    root = storage.scratch / "picker-transients"
    refuse_symlinks(root)
    if not root.exists():
        return
    for directory in root.iterdir():
        if directory.is_symlink() or not directory.is_dir() or len(directory.name) != 32:
            continue
        try:
            if uuid.UUID(hex=directory.name).hex != directory.name:
                continue
            marker = directory / "lease.json"
            refuse_symlinks(marker)
            lease = json.loads(marker.read_text())
            with _workspace_lock:
                if directory not in _live_workspaces and (
                    lease.get("schema") == "picker-transient/v1" and lease["expires"] < time.time()
                ):
                    shutil.rmtree(directory)
        except (OSError, ValueError, KeyError, TypeError, InputValidationError):
            continue


def snapshot_bytes(content: bytes, limit: int, storage: StorageConfig) -> Path:
    if len(content) > limit:
        raise InputValidationError(f"upload exceeds {limit:,} bytes")
    workspace = new_workspace(storage)
    path = workspace / "input"
    path.write_bytes(content)
    return path
