"""Manual selection state and guarded atomic records outside immutable result bundles."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import stat
import tempfile
import uuid
from collections import Counter
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from crispr_drawer.config import ConfigurationError, StorageConfig
from crispr_drawer.errors import InputValidationError, ManifestValidationError, PublicationError
from crispr_drawer.guide_exports import _utc_now, _validate_result_id
from crispr_drawer.guide_results import CompletedGuideResult, load_guide_result, validate_guide_id
from crispr_drawer.models import (
    _SHA256,
    _array,
    _integer,
    _strict_object,
    _string,
    validate_genome_id,
    validate_utc_timestamp,
)
from crispr_drawer.serialization import JsonValue, canonical_json_bytes

SELECTION_SCHEMA = "crispr-drawer/guide-selection/v1"


def validate_cap(value: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise InputValidationError("max_guides_per_target must be a positive integer")


@dataclass(frozen=True, slots=True)
class GuideSelection:
    selection_id: str
    name: str
    result_id: str
    run_metadata_sha256: str
    max_guides_per_target: int
    guide_ids: tuple[str, ...]
    created_at: str
    updated_at: str
    schema_version: str = SELECTION_SCHEMA

    @classmethod
    def create(
        cls,
        result: CompletedGuideResult,
        name: str,
        max_guides_per_target: int,
        guide_ids: tuple[str, ...] = (),
    ) -> GuideSelection:
        now = _utc_now()
        selection = cls(
            uuid.uuid4().hex,
            name,
            result.result_id,
            result.run_metadata_sha256,
            max_guides_per_target,
            guide_ids,
            now,
            now,
        )
        selection.validate(result)
        return selection._ordered(result)

    def validate(self, result: CompletedGuideResult) -> None:
        self.validate_structure()
        if (
            self.result_id != result.result_id
            or self.run_metadata_sha256 != result.run_metadata_sha256
        ):
            raise ManifestValidationError("selection result identity/metadata checksum mismatch")
        known = {guide.guide_id: guide.row.target_id for guide in result.guides}
        if set(self.guide_ids) - known.keys():
            raise InputValidationError("selection contains unknown guide IDs")

    def validate_structure(self) -> None:
        """Validate a record summary without reopening its immutable source bundle."""
        if self.schema_version != SELECTION_SCHEMA:
            raise ManifestValidationError("unsupported guide selection schema")
        validate_genome_id(self.selection_id)
        _validate_result_id(self.result_id)
        if not self.name.strip() or len(self.name) > 200 or any(ord(c) < 32 for c in self.name):
            raise InputValidationError("selection name must contain 1-200 printable characters")
        if not _SHA256.fullmatch(self.run_metadata_sha256):
            raise ManifestValidationError("selection metadata checksum is invalid")
        validate_cap(self.max_guides_per_target)
        validate_utc_timestamp(self.created_at)
        validate_utc_timestamp(self.updated_at)
        if datetime.fromisoformat(self.updated_at) < datetime.fromisoformat(self.created_at):
            raise ManifestValidationError("selection updated_at precedes created_at")
        if len(set(self.guide_ids)) != len(self.guide_ids):
            raise InputValidationError("selection guide IDs must be unique")
        counts: Counter[str] = Counter()
        for guide_id in self.guide_ids:
            parts = guide_id.split("/")
            if len(parts) != 2 or validate_guide_id(*parts) != guide_id:
                raise InputValidationError("selection contains an invalid guide ID")
            counts[parts[0]] += 1
        if any(count > self.max_guides_per_target for count in counts.values()):
            raise InputValidationError("selection exceeds max_guides_per_target on a target")

    def _ordered(self, result: CompletedGuideResult) -> GuideSelection:
        ids = set(self.guide_ids)
        return replace(
            self, guide_ids=tuple(g.guide_id for g in result.guides if g.guide_id in ids)
        )

    def add(self, result: CompletedGuideResult, guide_id: str) -> GuideSelection:
        self.validate(result)
        if guide_id in self.guide_ids:
            return self
        candidate = replace(self, guide_ids=(*self.guide_ids, guide_id))
        candidate.validate(result)
        return candidate._ordered(result)

    def remove(self, result: CompletedGuideResult, guide_id: str) -> GuideSelection:
        self.validate(result)
        if guide_id not in {guide.guide_id for guide in result.guides}:
            raise InputValidationError("cannot remove an unknown guide ID")
        return replace(self, guide_ids=tuple(g for g in self.guide_ids if g != guide_id))

    def with_cap(self, result: CompletedGuideResult, cap: int) -> GuideSelection:
        candidate = replace(self, max_guides_per_target=cap)
        candidate.validate(result)
        return candidate

    def to_json(self) -> dict[str, JsonValue]:
        return {
            "schema_version": self.schema_version,
            "selection_id": self.selection_id,
            "name": self.name,
            "result_id": self.result_id,
            "run_metadata_sha256": self.run_metadata_sha256,
            "max_guides_per_target": self.max_guides_per_target,
            "guide_ids": list(self.guide_ids),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_json(cls, value: object) -> GuideSelection:
        data = _strict_object(
            value,
            {
                "schema_version",
                "selection_id",
                "name",
                "result_id",
                "run_metadata_sha256",
                "max_guides_per_target",
                "guide_ids",
                "created_at",
                "updated_at",
            },
            "guide selection",
        )
        return cls(
            _string(data["selection_id"], "selection ID"),
            _string(data["name"], "name"),
            _string(data["result_id"], "result ID"),
            _string(data["run_metadata_sha256"], "metadata checksum"),
            _integer(data["max_guides_per_target"], "max_guides_per_target"),
            tuple(_string(g, "guide ID") for g in _array(data["guide_ids"], "guide IDs")),
            _string(data["created_at"], "created at"),
            _string(data["updated_at"], "updated at"),
            _string(data["schema_version"], "schema version"),
        )


@dataclass(frozen=True, slots=True)
class LoadedSelection:
    selection: GuideSelection
    result: CompletedGuideResult
    record_sha256: str


@dataclass(frozen=True, slots=True)
class SelectionSummary:
    selection_id: str
    name: str
    result_id: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class SelectionIssue:
    filename: str
    message: str


def refuse_symlinks(path: Path) -> None:
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise InputValidationError(f"symlink paths are not permitted: {path}")


@dataclass(frozen=True, slots=True)
class SelectionStore:
    storage: StorageConfig

    def discover(self) -> tuple[tuple[SelectionSummary, ...], tuple[SelectionIssue, ...]]:
        """List structural summaries once; source bindings are fully checked on reopen."""
        root = self._root()
        summaries: list[SelectionSummary] = []
        issues: list[SelectionIssue] = []
        if not root.exists():
            return (), ()
        try:
            paths = sorted(root.iterdir())
        except OSError as error:
            raise PublicationError(f"cannot list selections: {error}") from error
        for path in paths:
            if path.name.startswith("."):
                continue
            try:
                if path.suffix != ".json":
                    raise InputValidationError("selection records must be JSON files")
                validate_genome_id(path.stem)
                data = _read_record(path)
                selection = GuideSelection.from_json(cast(object, json.loads(data)))
                selection.validate_structure()
                if selection.selection_id != path.stem:
                    raise ManifestValidationError("selection filename and ID disagree")
                if data != canonical_json_bytes(selection.to_json()):
                    raise ManifestValidationError("selection record is not canonical JSON")
                summaries.append(SelectionSummary(selection.selection_id, selection.name,
                                                  selection.result_id, selection.updated_at))
            except (ValueError, PublicationError, ManifestValidationError) as error:
                issues.append(SelectionIssue(path.name, str(error)))
        summaries.sort(key=lambda s: (s.updated_at, s.selection_id), reverse=True)
        return tuple(summaries), tuple(issues)

    def _root(self) -> Path:
        try:
            root = self.storage.selection_root()
        except ConfigurationError as error:
            raise InputValidationError(str(error)) from error
        refuse_symlinks(root)
        return root

    def result(self, result_id: str) -> CompletedGuideResult:
        _validate_result_id(result_id)
        path = self.storage.results / result_id
        refuse_symlinks(path)
        result = load_guide_result(path)
        if result.result_id != result_id:
            raise ManifestValidationError("result directory and result ID disagree")
        return result

    def load(self, selection_id: str) -> LoadedSelection:
        validate_genome_id(selection_id)
        path = self._root() / f"{selection_id}.json"
        data = _read_record(path)
        try:
            selection = GuideSelection.from_json(cast(object, json.loads(data)))
        except (ValueError, UnicodeError) as error:
            raise ManifestValidationError(f"unreadable selection record: {error}") from error
        if selection.selection_id != selection_id:
            raise ManifestValidationError("selection filename and ID disagree")
        result = self.result(selection.result_id)
        selection.validate(result)
        if selection.guide_ids != selection._ordered(result).guide_ids:
            raise ManifestValidationError("selection IDs are not in source table order")
        if data != canonical_json_bytes(selection.to_json()):
            raise ManifestValidationError("selection record is not canonical JSON")
        return LoadedSelection(selection, result, hashlib.sha256(data).hexdigest())

    def save(
        self, selection: GuideSelection, *, expected_sha256: str | None = None
    ) -> LoadedSelection:
        root = self._root()
        result = self.result(selection.result_id)
        selection.validate(result)
        selection = selection._ordered(result)
        try:
            root.mkdir(parents=True, exist_ok=True)
            lock_path = root / ".selections.lock"
            # The lock inode survives atomic JSON replacement and is never removed.
            fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
            with os.fdopen(fd, "rb+") as lock:
                if not stat.S_ISREG(os.fstat(lock.fileno()).st_mode):
                    raise PublicationError("selection lock must be a regular file")
                fcntl.flock(lock, fcntl.LOCK_EX)
                path = root / f"{selection.selection_id}.json"
                if path.exists() or path.is_symlink():
                    current = _read_record(path)
                    if (
                        expected_sha256 is None
                        or hashlib.sha256(current).hexdigest() != expected_sha256
                    ):
                        raise PublicationError(
                            "selection changed since it was loaded; reopen before saving"
                        )
                    previous = GuideSelection.from_json(cast(object, json.loads(current)))
                    previous.validate(result)
                    if (
                        selection.created_at != previous.created_at
                        or selection.result_id != previous.result_id
                        or selection.run_metadata_sha256 != previous.run_metadata_sha256
                    ):
                        raise PublicationError("selection creation/source identity cannot change")
                elif expected_sha256 is not None:
                    raise PublicationError("selection to update no longer exists")
                # Microsecond precision gives every successful update a fresh revision hash.
                selection = replace(
                    selection, updated_at=datetime.now(UTC).isoformat().replace("+00:00", "Z")
                )
                selection.validate(result)
                data = canonical_json_bytes(selection.to_json())
                temporary: Path | None = None
                try:
                    temp_fd, name = tempfile.mkstemp(prefix=".selection-", dir=root)
                    temporary = Path(name)
                    with os.fdopen(temp_fd, "wb") as handle:
                        handle.write(data)
                        handle.flush()
                        os.fsync(handle.fileno())
                    os.replace(temporary, path)
                finally:
                    if temporary is not None and temporary.exists():
                        temporary.unlink()
                return LoadedSelection(selection, result, hashlib.sha256(data).hexdigest())
        except OSError as error:
            raise PublicationError(f"cannot save selection: {error}") from error


def _read_record(path: Path) -> bytes:
    refuse_symlinks(path)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                raise ManifestValidationError("selection record must be a regular file")
            return handle.read()
    except OSError as error:
        raise ManifestValidationError(f"cannot read selection: {path}") from error
