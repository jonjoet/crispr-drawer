"""Checksum-bound file and manifest operations."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import cast

from crispr_drawer.errors import ManifestValidationError
from crispr_drawer.models import ArtifactRecord, GenomeManifest
from crispr_drawer.serialization import canonical_json_bytes


def read_regular_bytes(path: Path) -> bytes:
    """Read one consumed file, without trusting a surrounding tree inventory."""
    if any(part.is_symlink() for part in (path, *path.parents)) or not path.is_file():
        raise ManifestValidationError(f"input is not a regular non-symlink file: {path}")
    return path.read_bytes()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def artifact_record(root: Path, relative_path: str, role: str) -> ArtifactRecord:
    path = root / relative_path
    if not path.is_file() or path.is_symlink():
        raise ManifestValidationError(f"declared artifact is not a regular file: {relative_path}")
    record = ArtifactRecord(role, relative_path, path.stat().st_size, sha256_file(path))
    record.validate()
    return record


def write_manifest(root: Path, manifest: GenomeManifest) -> None:
    manifest.validate_capabilities_for_publication()
    path = root / "manifest.json"
    path.write_bytes(canonical_json_bytes(manifest.to_json()))


def read_manifest(root: Path) -> GenomeManifest:
    path = root / "manifest.json"
    if path.is_symlink() or not path.is_file():
        raise ManifestValidationError(f"manifest is not a regular file: {path}")
    try:
        decoded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ManifestValidationError(f"cannot read canonical manifest at {path}") from error
    manifest = GenomeManifest.from_json(cast(object, decoded))
    if path.read_bytes() != canonical_json_bytes(manifest.to_json()):
        raise ManifestValidationError("manifest.json is not canonical JSON")
    return manifest


def verify_manifest_inventory(
    root: Path, manifest: GenomeManifest, *, verify_checksums: bool = True
) -> None:
    manifest.validate()
    expected = {record.path: record for record in (*manifest.inputs, *manifest.artifacts)}
    actual: set[str] = set()
    for path in root.rglob("*"):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            raise ManifestValidationError(f"registry tree contains a symlink: {relative}")
        if path.is_file() and path.name != "manifest.json":
            actual.add(relative)
    if actual != set(expected):
        missing = sorted(set(expected) - actual)
        extra = sorted(actual - set(expected))
        raise ManifestValidationError(
            f"artifact inventory mismatch; missing={missing}, extra={extra}"
        )
    for relative, record in expected.items():
        path = root / relative
        if path.is_symlink():
            raise ManifestValidationError(f"artifact cannot be a symlink: {relative}")
        if path.stat().st_size != record.bytes:
            raise ManifestValidationError(f"artifact size mismatch: {relative}")
        if verify_checksums and sha256_file(path) != record.sha256:
            raise ManifestValidationError(f"artifact checksum mismatch: {relative}")
