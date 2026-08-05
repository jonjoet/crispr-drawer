"""Late, checksum-verified, same-volume atomic publication."""

from __future__ import annotations

import os
import shutil
import uuid
from collections.abc import Callable
from pathlib import Path

from crispr_drawer.errors import PublicationError
from crispr_drawer.files import sha256_file
from crispr_drawer.models import validate_genome_id

TreeValidator = Callable[[Path], None]


def publish_tree(
    source: Path, destination_root: Path, final_name: str, validator: TreeValidator
) -> Path:
    """Copy a completed scratch tree into late staging, verify it, then rename it."""

    validate_genome_id(final_name)
    source_snapshot = _tree_snapshot(source)
    if destination_root.is_symlink():
        raise PublicationError(f"destination root cannot be a symlink: {destination_root}")
    destination_root.mkdir(parents=True, exist_ok=True)
    if not destination_root.is_dir():
        raise PublicationError(f"destination root is not a directory: {destination_root}")
    staging_root = destination_root / ".staging"
    staging_root.mkdir(mode=0o750, exist_ok=True)
    if staging_root.is_symlink() or not staging_root.is_dir():
        raise PublicationError(f"unsafe staging root: {staging_root}")
    final_path = destination_root / final_name
    if final_path.exists() or final_path.is_symlink():
        raise PublicationError(f"destination already exists: {final_name}")

    staging_path = staging_root / f"{final_name}.{uuid.uuid4().hex}"
    try:
        shutil.copytree(source, staging_path, copy_function=shutil.copy2)
        if _tree_snapshot(staging_path) != source_snapshot:
            raise PublicationError("copied staging tree does not match completed scratch tree")
        validator(staging_path)
        if final_path.exists() or final_path.is_symlink():
            raise PublicationError(f"destination appeared during publication: {final_name}")
        try:
            os.rename(staging_path, final_path)
        except OSError as error:
            if final_path.exists() or final_path.is_symlink():
                raise PublicationError(f"destination won publication race: {final_name}") from error
            raise PublicationError(f"atomic publication failed for {final_name}") from error
        return final_path
    finally:
        if staging_path.is_symlink():
            staging_path.unlink()
        elif staging_path.exists():
            shutil.rmtree(staging_path)


def cleanup_staging(destination_root: Path) -> tuple[str, ...]:
    staging_root = destination_root / ".staging"
    if not staging_root.exists():
        return ()
    if staging_root.is_symlink() or not staging_root.is_dir():
        raise PublicationError(f"unsafe staging root: {staging_root}")
    removed: list[str] = []
    for path in sorted(staging_root.iterdir(), key=lambda item: item.name):
        if path.is_symlink() or path.is_file():
            path.unlink()
        else:
            shutil.rmtree(path)
        removed.append(path.name)
    return tuple(removed)


def _tree_snapshot(root: Path) -> dict[str, tuple[int, str]]:
    if root.is_symlink() or not root.is_dir():
        raise PublicationError(f"publication source is not a regular directory: {root}")
    snapshot: dict[str, tuple[int, str]] = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            raise PublicationError(f"publication tree contains a symlink: {relative}")
        if path.is_file():
            snapshot[relative] = (path.stat().st_size, sha256_file(path))
    if not snapshot:
        raise PublicationError("publication tree contains no files")
    return snapshot
