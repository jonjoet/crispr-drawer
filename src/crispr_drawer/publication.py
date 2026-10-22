"""Late, checksum-verified, same-volume atomic publication."""

from __future__ import annotations

import os
import shutil
import time
import uuid
from collections.abc import Callable
from pathlib import Path

from crispr_drawer.errors import CrisprDrawerError, PublicationError
from crispr_drawer.models import validate_genome_id

TreeValidator = Callable[[Path], None]
_PRESERVE_METADATA_ENV = "CRISPR_DRAWER_PRESERVE_PUBLICATION_METADATA"
# Some SMB/CIFS clients briefly return zero-filled bytes for freshly written files,
# so a failed staging validation is retried before the publication is rejected.
_VALIDATION_RETRY_DELAYS_SECONDS: tuple[float, ...] = (0.5, 1.0, 2.0, 4.0, 8.0, 15.0)
_sleep = time.sleep


def publish_tree(
    source: Path, destination_root: Path, final_name: str, validator: TreeValidator
) -> Path:
    """Copy a completed scratch tree into late staging, verify it, then rename it."""

    validate_genome_id(final_name)
    _validate_source_tree(source)
    preserve_metadata = _preserve_publication_metadata()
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
        if preserve_metadata:
            shutil.copytree(source, staging_path, copy_function=shutil.copy2)
        else:
            _copy_tree_without_metadata(source, staging_path)
        _validate_with_retries(validator, staging_path)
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


def _validate_with_retries(validator: TreeValidator, staging_path: Path) -> None:
    for delay in _VALIDATION_RETRY_DELAYS_SECONDS:
        try:
            validator(staging_path)
        except (CrisprDrawerError, OSError):
            _sleep(delay)
        else:
            return
    validator(staging_path)


def _validate_source_tree(root: Path) -> None:
    if root.is_symlink() or not root.is_dir():
        raise PublicationError(f"publication source is not a regular directory: {root}")
    has_file = False
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            raise PublicationError(f"publication tree contains a symlink: {relative}")
        if path.is_file():
            has_file = True
        elif not path.is_dir():
            raise PublicationError(f"publication tree contains a special file: {relative}")
    if not has_file:
        raise PublicationError("publication tree contains no files")


def _preserve_publication_metadata() -> bool:
    raw = os.environ.get(_PRESERVE_METADATA_ENV, "true").strip().lower()
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    raise PublicationError(
        f"{_PRESERVE_METADATA_ENV} must be true or false, got {raw!r}"
    )


def _copy_tree_without_metadata(source: Path, destination: Path) -> None:
    """Copy regular file bytes and directories without POSIX metadata operations."""

    destination.mkdir(mode=0o750)
    for source_path in sorted(source.iterdir(), key=lambda path: path.name):
        relative = source_path.relative_to(source).as_posix()
        destination_path = destination / source_path.name
        if source_path.is_symlink():
            raise PublicationError(f"publication tree contains a symlink: {relative}")
        if source_path.is_dir():
            _copy_tree_without_metadata(source_path, destination_path)
        elif source_path.is_file():
            with (
                source_path.open("rb") as source_handle,
                destination_path.open("xb") as destination_handle,
            ):
                shutil.copyfileobj(source_handle, destination_handle)
        else:
            raise PublicationError(f"publication tree contains a special file: {relative}")
