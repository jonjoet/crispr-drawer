"""Pure helpers for the thin Streamlit presentation layer.

This module intentionally has no Streamlit dependency.  Widgets may keep form choices in
``st.session_state``, but uploaded bytes are snapshotted to the scratch filesystem before a
library workflow receives them and completed-run discovery always reads durable result trees.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import shutil
import tempfile
from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass
from pathlib import Path

from crispr_drawer.files import read_regular_bytes
from crispr_drawer.guide_exports import GUIDE_RUN_SCHEMA, validate_guide_result_tree
from crispr_drawer.guide_results import validate_guide_metadata_identity
from crispr_drawer.guides import PROFILES, GuideParameters
from crispr_drawer.homarm import HOMARM_RUN_SCHEMA, validate_homarm_result_tree
from crispr_drawer.models import _array, _object, _string, validate_utc_timestamp
from crispr_drawer.selections import refuse_symlinks

_OUTPUT_TOKEN = re.compile(r"[^a-z0-9]+")
_GUIDE_PARAMETER_KEYS = {
    "pam": "guide_pam",
    "guide_length": "guide_length",
    "max_mismatches": "guide_max_mismatches",
    "scoring_method": "guide_scoring_method",
}


def app_title() -> str:
    return "The CRISPR Drawer"


@dataclass(frozen=True, slots=True)
class UploadSnapshot:
    """One uploaded file copied into its own disposable scratch directory."""

    original_name: str
    directory: Path
    path: Path
    sha256: str


@dataclass(frozen=True, slots=True)
class CompletedResult:
    """A checksum-validated completed result suitable for download."""

    result_id: str
    workflow: str
    created_at: str
    directory: Path
    archive: Path
    metadata: Mapping[str, object]


@dataclass(frozen=True, slots=True)
class ResultIssue:
    entry_name: str
    message: str


@dataclass(frozen=True, slots=True)
class CompletedGuideSummary:
    result_id: str
    created_at: str
    enzyme: str
    target_count: int


def scan_completed_guide_results(
    results_root: Path,
) -> tuple[tuple[CompletedGuideSummary, ...], tuple[ResultIssue, ...]]:
    """Picker discovery reads metadata only; publication owns whole-bundle audits."""
    if not results_root.exists():
        return (), ()
    completed: list[CompletedGuideSummary] = []
    issues: list[ResultIssue] = []
    for path in sorted(results_root.iterdir(), key=lambda item: item.name):
        if path.name.startswith("."):
            continue
        try:
            if path.is_symlink() or not path.is_dir():
                raise ValueError("entry is not a regular directory")
            metadata = _object(
                json.loads(read_regular_bytes(path / "run_metadata.json")), "metadata"
            )
            if metadata.get("schema_version") == HOMARM_RUN_SCHEMA:
                continue
            validate_guide_metadata_identity(path, metadata)
            completed.append(
                CompletedGuideSummary(
                    _string(metadata["result_id"], "result ID"),
                    _string(metadata["created_at"], "created_at"),
                    _string(_object(metadata["parameters"], "parameters")["enzyme"], "enzyme"),
                    len(_array(metadata["targets"], "targets")),
                )
            )
        except (OSError, ValueError, KeyError) as error:
            issues.append(ResultIssue(path.name, str(error)))
    completed.sort(key=lambda result: (result.created_at, result.result_id), reverse=True)
    return tuple(completed), tuple(issues)


def snapshot_upload(
    original_name: str,
    content: bytes,
    scratch_root: Path,
    *,
    max_bytes: int,
) -> UploadSnapshot:
    """Copy browser-provided bytes to a unique scratch directory immediately."""

    if max_bytes <= 0:
        raise ValueError("upload byte limit must be positive")
    if len(content) > max_bytes:
        raise ValueError(f"upload exceeds the {max_bytes}-byte limit")
    scratch_root.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="ui-upload-", dir=scratch_root))
    try:
        path = directory / _safe_upload_name(original_name)
        with path.open("xb") as handle:
            handle.write(content)
        return UploadSnapshot(original_name, directory, path, hashlib.sha256(content).hexdigest())
    except Exception:
        shutil.rmtree(directory, ignore_errors=True)
        raise


def discard_upload(snapshot: UploadSnapshot) -> None:
    """Remove one disposable upload snapshot after its synchronous operation."""

    shutil.rmtree(snapshot.directory, ignore_errors=True)


def refresh_upload_snapshot(
    current: UploadSnapshot | None,
    original_name: str,
    content: bytes,
    scratch_root: Path,
    *,
    max_bytes: int,
) -> UploadSnapshot:
    """Reuse an identical live snapshot or replace it immediately when a widget changes."""

    if max_bytes <= 0:
        raise ValueError("upload byte limit must be positive")
    if len(content) > max_bytes:
        raise ValueError(f"upload exceeds the {max_bytes}-byte limit")
    digest = hashlib.sha256(content).hexdigest()
    if (
        current is not None
        and current.original_name == original_name
        and current.sha256 == digest
        and current.path.is_file()
        and current.path.stat().st_size == len(content)
    ):
        return current
    if current is not None:
        discard_upload(current)
    return snapshot_upload(original_name, content, scratch_root, max_bytes=max_bytes)


def derive_output_name(filename: str, workflow: str) -> str:
    """Derive a stable, editable result ID from an uploaded filename."""

    if workflow not in {"guides", "homarm"}:
        raise ValueError(f"unsupported output-name workflow: {workflow}")
    basename = filename.replace("\\", "/").rsplit("/", 1)[-1]
    stem = Path(basename).stem.lower()
    stem = _OUTPUT_TOKEN.sub("-", stem).strip("-") or "run"
    suffix = f"-{workflow}"
    return f"{stem[: 64 - len(suffix)].rstrip('-') or 'run'}{suffix}"


def initialize_guide_form_state(state: MutableMapping[str, object]) -> None:
    """Initialize guide widgets once without clobbering edits on later reruns."""

    profile_key = state.setdefault("guide_profile", "cpf1")
    if not isinstance(profile_key, str) or profile_key not in PROFILES:
        profile_key = "cpf1"
        state["guide_profile"] = profile_key
    defaults = GuideParameters.defaults(profile_key)
    for attribute, key in _GUIDE_PARAMETER_KEYS.items():
        state.setdefault(key, getattr(defaults, attribute))


def apply_selected_profile_defaults(state: MutableMapping[str, object]) -> None:
    """Apply only the selected enzyme's governed parameter defaults."""

    profile_key = state.get("guide_profile")
    if not isinstance(profile_key, str):
        profile_key = "cpf1"
    defaults = GuideParameters.defaults(profile_key)
    for attribute, key in _GUIDE_PARAMETER_KEYS.items():
        state[key] = getattr(defaults, attribute)


def sync_derived_output_name(
    state: MutableMapping[str, object],
    filename: str | None,
    *,
    workflow: str,
    value_key: str,
    source_key: str,
) -> None:
    """Update an untouched derived name when the upload changes, preserving user edits."""

    if filename is None:
        return
    previous_source = state.get(source_key)
    previous_default = (
        derive_output_name(previous_source, workflow) if isinstance(previous_source, str) else None
    )
    current = state.get(value_key)
    if previous_source != filename and (
        current is None or current == "" or current == previous_default
    ):
        state[value_key] = derive_output_name(filename, workflow)
    state[source_key] = filename


def scan_completed_results(
    results_root: Path,
) -> tuple[tuple[CompletedResult, ...], tuple[ResultIssue, ...]]:
    """Return only fully validated, non-hidden guide/Homarm result directories."""

    if not results_root.exists():
        return (), ()
    completed: list[CompletedResult] = []
    issues: list[ResultIssue] = []
    for path in sorted(results_root.iterdir(), key=lambda item: item.name):
        if path.name.startswith("."):
            continue
        if path.is_symlink() or not path.is_dir():
            issues.append(ResultIssue(path.name, "entry is not a regular directory"))
            continue
        try:
            metadata_value = json.loads((path / "run_metadata.json").read_text(encoding="utf-8"))
            if not isinstance(metadata_value, dict):
                raise ValueError("run metadata is not an object")
            schema = metadata_value.get("schema_version")
            if schema == GUIDE_RUN_SCHEMA:
                workflow = "Guide design"
                validate_guide_result_tree(path)
            elif schema == HOMARM_RUN_SCHEMA:
                workflow = "Homarm"
                validate_homarm_result_tree(path)
            else:
                raise ValueError(f"unsupported result schema: {schema!r}")
            result_id = metadata_value.get("result_id")
            created_at = metadata_value.get("created_at")
            archive_name = metadata_value.get("download_archive")
            if (
                not isinstance(result_id, str)
                or not isinstance(created_at, str)
                or not isinstance(archive_name, str)
            ):
                raise ValueError("result identity, creation time, or archive is invalid")
            completed.append(
                CompletedResult(
                    result_id=result_id,
                    workflow=workflow,
                    created_at=created_at,
                    directory=path,
                    archive=path / archive_name,
                    metadata=metadata_value,
                )
            )
        except (OSError, ValueError, KeyError) as error:
            issues.append(ResultIssue(path.name, str(error)))
    completed.sort(key=lambda result: (result.created_at, result.result_id), reverse=True)
    return tuple(completed), tuple(issues)


def scan_result_metadata(
    results_root: Path,
) -> tuple[tuple[CompletedResult, ...], tuple[ResultIssue, ...]]:
    """Mixed NiceGUI discovery: listing never audits payloads or archives."""
    refuse_symlinks(results_root)
    if not results_root.exists():
        return (), ()
    completed: list[CompletedResult] = []
    issues: list[ResultIssue] = []
    for path in sorted(results_root.iterdir()):
        if path.name.startswith("."):
            continue
        try:
            if path.is_symlink() or not path.is_dir():
                raise ValueError("entry is not a regular directory")
            metadata = _object(
                json.loads(read_regular_bytes(path / "run_metadata.json")), "metadata"
            )
            schema = metadata.get("schema_version")
            result_id = _string(metadata.get("result_id"), "result ID")
            if not re.fullmatch(r"[a-z0-9](?:[a-z0-9._-]{0,62}[a-z0-9])?", result_id):
                raise ValueError("unsafe result ID")
            if path.name != result_id:
                raise ValueError("result directory and result ID disagree")
            created_at = _string(metadata.get("created_at"), "created_at")
            validate_utc_timestamp(created_at)
            if schema == GUIDE_RUN_SCHEMA:
                validate_guide_metadata_identity(path, metadata)
                workflow = "Guide design"
            elif schema == HOMARM_RUN_SCHEMA:
                _array(metadata.get("donors"), "donors")
                workflow = "Homarm"
            else:
                raise ValueError("unsupported result metadata schema")
            archive = _string(metadata.get("download_archive"), "archive name")
            if archive != f"{result_id}.jbrowse.zip":
                raise ValueError("result archive name disagrees with result ID")
            completed.append(
                CompletedResult(result_id, workflow, created_at, path, path / archive, metadata)
            )
        except (OSError, ValueError, KeyError) as error:
            issues.append(ResultIssue(path.name, str(error)))
    completed.sort(key=lambda result: (result.created_at, result.result_id), reverse=True)
    return tuple(completed), tuple(issues)


def validated_archive(results_root: Path, result_id: str) -> Path:
    """Resolve by discovered identity and audit exactly the explicitly requested bundle."""
    completed, _ = scan_result_metadata(results_root)
    result = next((item for item in completed if item.result_id == result_id), None)
    if result is None:
        raise ValueError("choose a discovered completed result")
    refuse_symlinks(result.directory)
    if result.workflow == "Guide design":
        validate_guide_result_tree(result.directory)
    else:
        validate_homarm_result_tree(result.directory)
    refuse_symlinks(result.archive)
    return result.archive


def read_tsv_rows(path: Path) -> tuple[dict[str, str], ...]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return tuple(dict(row) for row in csv.DictReader(handle, delimiter="\t"))


def _safe_upload_name(original_name: str) -> str:
    basename = original_name.replace("\\", "/").rsplit("/", 1)[-1]
    if not basename or basename in {".", ".."} or "\0" in basename:
        raise ValueError("upload filename is empty or unsafe")
    if len(basename.encode("utf-8")) > 240:
        raise ValueError("upload filename exceeds 240 UTF-8 bytes")
    return basename
