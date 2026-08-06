"""Target-local guide bundles and atomic result publication."""

from __future__ import annotations

import hashlib
import html
import json
import re
import shutil
import tempfile
import uuid
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import cast
from urllib.parse import quote

from crispr_drawer import __version__
from crispr_drawer.config import StorageConfig
from crispr_drawer.errors import InputValidationError, ManifestValidationError
from crispr_drawer.fasta import FASTA_LINE_BASES, write_fai
from crispr_drawer.files import artifact_record, sha256_file
from crispr_drawer.genomes import VerifiedGuideGenome
from crispr_drawer.gff import gff3_sequence_ids, validate_gff3
from crispr_drawer.guides import (
    GuideDesigner,
    GuideParameters,
    GuideProgress,
    GuideRow,
    GuideRun,
    TargetGuideResult,
    TargetRecord,
    read_target_fasta,
)
from crispr_drawer.models import (
    ArtifactRecord,
    SequenceRecord,
    validate_relative_path,
    validate_utc_timestamp,
)
from crispr_drawer.publication import publish_tree
from crispr_drawer.serialization import JsonValue, TsvScalar, canonical_json_bytes, stable_tsv_bytes

GUIDE_RUN_SCHEMA = "crispr-drawer/guide-run/v1"
_RESULT_ID = re.compile(r"[a-z0-9](?:[a-z0-9._-]{0,62}[a-z0-9])?\Z")
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
_ZIP_TIMESTAMP = (1980, 1, 1, 0, 0, 0)
_LOCAL_ROOT_TOKEN = "__CRISPR_DRAWER_BUNDLE_ROOT__"


@dataclass(frozen=True, slots=True)
class PublishedGuideRun:
    result_id: str
    directory: Path
    archive: Path
    combined_table: Path
    metadata: Path
    rows: tuple[GuideRow, ...]
    targets: tuple[TargetGuideResult, ...]


@dataclass(frozen=True, slots=True)
class GuideWorkflow:
    designer: GuideDesigner
    results_root: Path

    @classmethod
    def from_environment(cls) -> GuideWorkflow:
        storage = StorageConfig.from_environment()
        return cls(GuideDesigner.from_environment(), storage.results)

    def run(
        self,
        targets_path: Path,
        genome: VerifiedGuideGenome,
        parameters: GuideParameters,
        *,
        annotation_path: Path | None = None,
        result_id: str | None = None,
        created_at: str | None = None,
        progress: GuideProgress | None = None,
    ) -> PublishedGuideRun:
        """Design guides, construct a complete bundle, and publish it atomically."""

        timestamp = created_at or _utc_now()
        validate_utc_timestamp(timestamp)
        stable_id = result_id or _derived_result_id(targets_path, timestamp)
        _validate_result_id(stable_id)
        original_records = read_target_fasta(targets_path, self.designer.limits)
        source_target_bytes = targets_path.read_bytes()
        records, aliases, annotation_features = _reconcile_annotation(
            original_records, annotation_path, self.designer.limits.max_input_bytes
        )
        annotation_bytes = annotation_path.read_bytes() if annotation_path is not None else None

        self.designer.scratch_root.mkdir(parents=True, exist_ok=True)
        assembly = Path(
            tempfile.mkdtemp(prefix="guide-bundle-", dir=self.designer.scratch_root)
        )
        engine_run: GuideRun | None = None
        try:
            prepared_targets = assembly / "prepared-targets.fasta"
            sequence_records = _write_target_reference(prepared_targets, records)
            engine_run = self.designer.design(
                prepared_targets, genome, parameters, progress=progress
            )
            bundle = assembly / "bundle"
            _build_bundle(
                bundle=bundle,
                result_id=stable_id,
                created_at=timestamp,
                source_targets=targets_path,
                source_target_bytes=source_target_bytes,
                prepared_targets=prepared_targets,
                sequence_records=sequence_records,
                aliases=aliases,
                annotation_path=annotation_path,
                annotation_bytes=annotation_bytes,
                annotation_features=annotation_features,
                genome=genome,
                parameters=parameters,
                run=engine_run,
            )
            published = publish_tree(
                bundle, self.results_root, stable_id, validate_guide_result_tree
            )
            published_targets = tuple(
                replace(
                    target,
                    raw_directory=published / "raw" / target.raw_directory.name,
                )
                for target in engine_run.targets
            )
            return PublishedGuideRun(
                stable_id,
                published,
                published / f"{stable_id}.jbrowse.zip",
                published / "guides.tsv",
                published / "run_metadata.json",
                engine_run.rows,
                published_targets,
            )
        finally:
            if engine_run is not None:
                shutil.rmtree(engine_run.work_directory, ignore_errors=True)
            shutil.rmtree(assembly, ignore_errors=True)


def validate_guide_result_tree(root: Path) -> None:
    """Verify a copied result tree before its final publication rename."""

    metadata_path = root / "run_metadata.json"
    if metadata_path.is_symlink() or not metadata_path.is_file():
        raise ManifestValidationError("guide result lacks a regular run_metadata.json")
    try:
        value = cast(object, json.loads(metadata_path.read_text(encoding="utf-8")))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ManifestValidationError("guide result metadata is unreadable") from error
    if not isinstance(value, dict) or value.get("schema_version") != GUIDE_RUN_SCHEMA:
        raise ManifestValidationError("unsupported guide result metadata schema")
    if metadata_path.read_bytes() != canonical_json_bytes(cast(JsonValue, value)):
        raise ManifestValidationError("run_metadata.json is not canonical JSON")

    result_id = value.get("result_id")
    archive_name = value.get("download_archive")
    artifacts_value = value.get("artifacts")
    if not isinstance(result_id, str):
        raise ManifestValidationError("guide result metadata lacks result_id")
    _validate_result_id(result_id)
    if not isinstance(archive_name, str):
        raise ManifestValidationError("guide result metadata lacks download_archive")
    validate_relative_path(archive_name)
    if archive_name != f"{result_id}.jbrowse.zip":
        raise ManifestValidationError("guide result archive name does not match result_id")
    if not isinstance(artifacts_value, list):
        raise ManifestValidationError("guide result artifact inventory must be a list")
    artifacts = tuple(ArtifactRecord.from_json(item) for item in artifacts_value)
    paths = [item.path for item in artifacts]
    if len(paths) != len(set(paths)):
        raise ManifestValidationError("guide result artifact paths must be unique")
    if "run_metadata.json" in paths or archive_name in paths:
        raise ManifestValidationError("metadata/archive cannot inventory themselves")
    _validate_metadata_payload(value, {record.path: record for record in artifacts})

    actual: set[str] = set()
    for path in root.rglob("*"):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            raise ManifestValidationError(f"guide result contains a symlink: {relative}")
        if path.is_file():
            actual.add(relative)
    expected = set(paths) | {"run_metadata.json", archive_name}
    if actual != expected:
        raise ManifestValidationError(
            "guide result inventory mismatch; "
            f"missing={sorted(expected - actual)}, extra={sorted(actual - expected)}"
        )
    for record in artifacts:
        path = root / record.path
        if path.stat().st_size != record.bytes or sha256_file(path) != record.sha256:
            raise ManifestValidationError(f"guide result artifact mismatch: {record.path}")

    _validate_relative_config(root, root / "config.json")
    _validate_archive(root, result_id, archive_name, sorted(expected - {archive_name}))


def _build_bundle(
    *,
    bundle: Path,
    result_id: str,
    created_at: str,
    source_targets: Path,
    source_target_bytes: bytes,
    prepared_targets: Path,
    sequence_records: tuple[SequenceRecord, ...],
    aliases: Mapping[str, str],
    annotation_path: Path | None,
    annotation_bytes: bytes | None,
    annotation_features: int,
    genome: VerifiedGuideGenome,
    parameters: GuideParameters,
    run: GuideRun,
) -> None:
    bundle.mkdir()
    (bundle / "inputs").mkdir()
    (bundle / "inputs" / "submitted-targets.fasta").write_bytes(source_target_bytes)
    shutil.copyfile(prepared_targets, bundle / "targets.fasta")
    write_fai(bundle / "targets.fasta", bundle / "targets.fasta.fai", sequence_records)
    shutil.copyfile(run.combined_table, bundle / "guides.tsv")
    (bundle / "guides.gff3").write_bytes(_guide_gff3_bytes(run.rows, sequence_records))
    if annotation_path is not None:
        assert annotation_bytes is not None
        (bundle / "annotation.gff3").write_bytes(annotation_bytes)
    _copy_regular_tree(run.work_directory / "raw", bundle / "raw")
    (bundle / "warnings.tsv").write_bytes(_warnings_bytes(run.targets))
    config = _jbrowse_config(annotation_path is not None)
    (bundle / "config.json").write_bytes(canonical_json_bytes(config))
    (bundle / "local.template.jbrowse").write_bytes(
        canonical_json_bytes(_localize_config(config))
    )
    _write_compatibility_files(bundle, result_id)

    artifacts = _artifact_inventory(bundle)
    target_status = {target.target_id: target for target in run.targets}
    annotation_value: JsonValue = None
    if annotation_path is not None:
        assert annotation_bytes is not None
        annotation_value = {
            "feature_count": annotation_features,
            "path": "annotation.gff3",
            "sha256": hashlib.sha256(annotation_bytes).hexdigest(),
            "source_name": annotation_path.name,
        }
    track_ids: list[JsonValue] = ["designed-guides"]
    if annotation_path is not None:
        track_ids.append("submitted-annotation")
    jbrowse_value: JsonValue = {
        "assembly": "submitted-targets",
        "config": "config.json",
        "reference_fasta": "targets.fasta",
        "tracks": track_ids,
    }
    target_values: list[JsonValue] = []
    for record in sequence_records:
        target = target_status[record.id]
        target_values.append(
            {
                "description": record.description,
                "error": target.error,
                "execution": (
                    target.execution.to_json() if target.execution is not None else None
                ),
                "guide_count": len(target.rows),
                "id": record.id,
                "length": record.length,
                "original_fasta_id": aliases.get(record.id, record.id),
                "raw_path": "raw/" + target.raw_directory.name,
                "sequence_sha256": record.sha256,
                "status": target.status,
            }
        )
    metadata: JsonValue = {
        "aliases": [
            {"original_fasta_id": original, "target_id": target}
            for target, original in sorted(aliases.items())
        ],
        "annotation": annotation_value,
        "application_version": __version__,
        "artifacts": [record.to_json() for record in artifacts],
        "coordinate_conventions": {
            "guides_gff3": "one-based inclusive",
            "guides_tsv": "target_start_0/target_end_0 are zero-based half-open",
        },
        "created_at": created_at,
        "download_archive": f"{result_id}.jbrowse.zip",
        "engine": "vendored JokingHero/chopchop a5638846852368ceb524241261fcfcf774942edf",
        "fixed_flags": ["-F", "-SC", "-t", "WHOLE", "--rm1perfOff"],
        "genome_id": genome.genome_id,
        "genome_manifest_sha256": genome.manifest_sha256,
        "inventory_scope": "all result files except run_metadata.json and the download archive",
        "jbrowse": jbrowse_value,
        "parameters": {
            "enzyme": parameters.profile.key,
            "guide_length": parameters.guide_length,
            "max_mismatches": parameters.max_mismatches,
            "pam": parameters.pam.upper(),
            "scoring_method": parameters.scoring_method,
            "scoring_window": parameters.window_layout(),
        },
        "result_id": result_id,
        "schema_version": GUIDE_RUN_SCHEMA,
        "score": {
            "label": parameters.score_label,
            "table_rendering": "two decimal places; NA means unavailable and numeric zero is 0.00",
        },
        "source": {
            "bytes": len(source_target_bytes),
            "name": source_targets.name,
            "path": "inputs/submitted-targets.fasta",
            "sha256": hashlib.sha256(source_target_bytes).hexdigest(),
        },
        "targets": target_values,
        "warning_count": sum(1 for _ in _warning_rows(run.targets)),
    }
    (bundle / "run_metadata.json").write_bytes(canonical_json_bytes(metadata))
    _write_deterministic_zip(bundle, result_id)
    validate_guide_result_tree(bundle)


def _reconcile_annotation(
    records: tuple[TargetRecord, ...], annotation_path: Path | None, max_bytes: int
) -> tuple[tuple[TargetRecord, ...], dict[str, str], int]:
    if annotation_path is None:
        return records, {}, 0
    annotation_ids = gff3_sequence_ids(annotation_path, max_bytes)
    aliases: dict[str, str] = {}
    reconciled = records
    if len(records) == 1:
        if len(annotation_ids) != 1:
            raise InputValidationError(
                "one-record target FASTA requires exactly one unambiguous GFF3 sequence ID"
            )
        original = records[0]
        if annotation_ids[0] != original.id:
            renamed = replace(original, id=annotation_ids[0])
            reconciled = (renamed,)
            aliases[renamed.id] = original.id
    elif set(annotation_ids) != {record.id for record in records}:
        raise InputValidationError(
            "multi-record target FASTA and GFF3 must have exactly matching sequence IDs"
        )
    sequence_records = tuple(_sequence_record(record) for record in reconciled)
    feature_count = validate_gff3(annotation_path, sequence_records, max_bytes)
    return reconciled, aliases, feature_count


def _write_target_reference(
    destination: Path, records: Sequence[TargetRecord]
) -> tuple[SequenceRecord, ...]:
    sequence_records = tuple(_sequence_record(record) for record in records)
    lines: list[str] = []
    for record in records:
        header = f">{record.id}"
        if record.description:
            header += f" {record.description}"
        lines.append(header)
        lines.extend(
            record.sequence[start : start + FASTA_LINE_BASES]
            for start in range(0, len(record.sequence), FASTA_LINE_BASES)
        )
    destination.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return sequence_records


def _sequence_record(record: TargetRecord) -> SequenceRecord:
    value = SequenceRecord(
        id=record.id,
        description=record.description,
        length=len(record.sequence),
        sha256=hashlib.sha256(record.sequence.encode("ascii")).hexdigest(),
    )
    value.validate()
    return value


def _guide_gff3_bytes(
    rows: Sequence[GuideRow], records: Sequence[SequenceRecord]
) -> bytes:
    order = {record.id: index for index, record in enumerate(records)}
    lengths = {record.id: record.length for record in records}
    lines = ["##gff-version 3"]
    lines.extend(f"##sequence-region {record.id} 1 {record.length}" for record in records)
    ordered = sorted(
        rows,
        key=lambda row: (order[row.target_id], row.start, row.end, row.strand, row.rank),
    )
    for index, row in enumerate(ordered, start=1):
        if (
            row.target_id not in lengths
            or row.start < 0
            or row.end <= row.start
            or row.end > lengths[row.target_id]
        ):
            raise ManifestValidationError(
                f"guide feature falls outside target reference: {row.location}"
            )
        if row.strand not in {"+", "-"}:
            raise ManifestValidationError(f"guide feature has invalid strand: {row.strand!r}")
        attributes = {
            "ID": f"guide-{index:06d}",
            "Name": f"{row.target_id} guide {row.rank}",
            "rank": str(row.rank),
            "target_sequence": row.sequence,
        }
        rendered_attributes = ";".join(
            f"{key}={quote(value, safe=':@|+_.-')}" for key, value in attributes.items()
        )
        score = "." if row.score is None else f"{row.score:.2f}"
        lines.append(
            "\t".join(
                (
                    row.target_id,
                    "CRISPR_Drawer",
                    "guide_RNA",
                    str(row.start + 1),
                    str(row.end),
                    score,
                    row.strand,
                    ".",
                    rendered_attributes,
                )
            )
        )
    return ("\n".join(lines) + "\n").encode()


def _warning_rows(results: Sequence[TargetGuideResult]) -> tuple[dict[str, TsvScalar], ...]:
    rows: list[dict[str, TsvScalar]] = []
    for result in results:
        stderr = result.raw_directory / "stderr.log"
        if stderr.is_file():
            for line in stderr.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.strip():
                    rows.append(
                        {
                            "target_id": result.target_id,
                            "category": "engine_warning",
                            "message": line.strip(),
                        }
                    )
        if result.error is not None:
            rows.append(
                {
                    "target_id": result.target_id,
                    "category": "target_failure",
                    "message": result.error,
                }
            )
    return tuple(rows)


def _warnings_bytes(results: Sequence[TargetGuideResult]) -> bytes:
    return stable_tsv_bytes(
        ("target_id", "category", "message"), _warning_rows(results)
    )


def _jbrowse_config(has_annotation: bool) -> JsonValue:
    tracks: list[JsonValue] = [
        {
            "adapter": {
                "gffLocation": {"uri": "guides.gff3"},
                "type": "Gff3Adapter",
            },
            "assemblyNames": ["submitted-targets"],
            "name": "Designed guides",
            "trackId": "designed-guides",
            "type": "FeatureTrack",
        }
    ]
    if has_annotation:
        tracks.append(
            {
                "adapter": {
                    "gffLocation": {"uri": "annotation.gff3"},
                    "type": "Gff3Adapter",
                },
                "assemblyNames": ["submitted-targets"],
                "name": "Submitted annotation",
                "trackId": "submitted-annotation",
                "type": "FeatureTrack",
            }
        )
    initial_tracks: list[JsonValue] = ["designed-guides"]
    if has_annotation:
        initial_tracks.append("submitted-annotation")
    return {
        "assemblies": [
            {
                "name": "submitted-targets",
                "sequence": {
                    "adapter": {
                        "faiLocation": {"uri": "targets.fasta.fai"},
                        "fastaLocation": {"uri": "targets.fasta"},
                        "type": "IndexedFastaAdapter",
                    },
                    "trackId": "submitted-targets-reference",
                    "type": "ReferenceSequenceTrack",
                },
            }
        ],
        "configuration": {"disableAnalytics": True},
        "defaultSession": {
            "id": "guide-design-results",
            "name": "Guide design results",
            "views": [
                {
                    "id": "target-guides-view",
                    "init": {
                        "assembly": "submitted-targets",
                        "tracks": initial_tracks,
                    },
                    "type": "LinearGenomeView",
                }
            ],
        },
        "tracks": tracks,
    }


def _localize_config(value: JsonValue) -> JsonValue:
    if isinstance(value, list):
        return [_localize_config(item) for item in value]
    if not isinstance(value, dict):
        return value
    localized = {key: _localize_config(item) for key, item in value.items()}
    uri = localized.get("uri")
    if isinstance(uri, str):
        localized.pop("uri")
        localized["localPath"] = f"{_LOCAL_ROOT_TOKEN}/{uri}"
        localized["locationType"] = "LocalPathLocation"
    return localized


def _write_compatibility_files(
    bundle: Path, result_id: str, *, workflow_label: str = "guide-design"
) -> None:
    shell = r'''#!/usr/bin/env bash
set -euo pipefail
shopt -u patsub_replacement 2>/dev/null || true
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
template="$root/local.template.jbrowse"
out="$root/{result_id}.local.jbrowse"
tmp="$out.tmp.$$"
trap 'rm -f -- "$tmp"' EXIT HUP INT TERM
escaped=$root
escaped=${{escaped//\\/\\\\}}
escaped=${{escaped//\"/\\\"}}
escaped=${{escaped//$'\\t'/\\t}}
escaped=${{escaped//$'\\r'/\\r}}
escaped=${{escaped//$'\\n'/\\n}}
while IFS= read -r line || [[ -n "$line" ]]; do
  printf '%s\\n' "${{line//{_LOCAL_ROOT_TOKEN}/$escaped}}"
done < "$template" > "$tmp"
if [[ -e "$out" ]]; then
  if cmp -s -- "$tmp" "$out"; then
    rm -f -- "$tmp"
    trap - EXIT HUP INT TERM
    printf 'Unchanged %s\\n' "$out"
    exit 0
  fi
  printf 'ERROR: refusing to replace different local config: %s\\n' "$out" >&2
  exit 2
fi
mv -- "$tmp" "$out"
trap - EXIT HUP INT TERM
printf 'Created %s\\nOpen this file in JBrowse Desktop 4.3.0.\\n' "$out"
'''
    shell = shell.replace("{{", "{").replace("}}", "}")
    shell = shell.replace("{result_id}", result_id).replace(
        "{_LOCAL_ROOT_TOKEN}", _LOCAL_ROOT_TOKEN
    )
    shell = shell.replace(r"$'\\t'", r"$'\t'")
    shell = shell.replace(r"$'\\r'", r"$'\r'")
    shell = shell.replace(r"$'\\n'", r"$'\n'")
    shell = shell.replace(r"%s\\n", r"%s\n")
    shell = shell.replace(r"4.3.0.\\n", r"4.3.0.\n")
    shell_path = bundle / "resolve-local.sh"
    shell_path.write_text(shell, encoding="utf-8", newline="\n")
    shell_path.chmod(0o755)
    powershell = f'''$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath $PSScriptRoot).Path
$template = Join-Path $root 'local.template.jbrowse'
$out = Join-Path $root '{result_id}.local.jbrowse'
$tmp = $out + '.tmp.' + $PID
$rootJson = ConvertTo-Json -Compress $root
$escaped = $rootJson.Substring(1, $rootJson.Length - 2)
$content = [IO.File]::ReadAllText($template).Replace('{_LOCAL_ROOT_TOKEN}', $escaped)
[IO.File]::WriteAllText($tmp, $content, [Text.UTF8Encoding]::new($false))
try {{
    if (Test-Path -LiteralPath $out -PathType Leaf) {{
        $existing = [IO.File]::ReadAllBytes($out)
        $candidate = [IO.File]::ReadAllBytes($tmp)
        if ([Linq.Enumerable]::SequenceEqual($existing, $candidate)) {{
            Remove-Item -LiteralPath $tmp
            Write-Host "Unchanged $out"
            exit 0
        }}
        throw "refusing to replace different local config: $out"
    }}
    Move-Item -LiteralPath $tmp -Destination $out
    Write-Host "Created $out"
    Write-Host 'Open this file in JBrowse Desktop 4.3.0.'
}} finally {{
    if (Test-Path -LiteralPath $tmp) {{ Remove-Item -LiteralPath $tmp }}
}}
'''
    (bundle / "resolve-local.ps1").write_text(
        powershell, encoding="utf-8", newline="\n"
    )
    command = """@echo off
where pwsh >nul 2>nul
if %errorlevel% equ 0 (
  pwsh -NoProfile -ExecutionPolicy Bypass -File "%~dp0resolve-local.ps1"
) else (
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0resolve-local.ps1"
)
"""
    (bundle / "resolve-local.cmd").write_text(command, encoding="utf-8", newline="\n")
    safe_id = html.escape(result_id)
    if workflow_label == "guide-design":
        title_label = "guide results"
        bundle_label = "guide-design"
        scope_html = """Guides are displayed only on the
submitted target sequences; no whole-genome back-mapping or off-target feature track is
included."""
    elif workflow_label == "Homarm":
        title_label = "Homarm results"
        bundle_label = "Homarm"
        scope_html = """Homarm terminal-hit and compatible-pair evidence is displayed on the
selected registered genome. Placement ambiguity and incompatible evidence remain in the tables."""
    else:
        raise ValueError(f"unsupported bundle workflow label: {workflow_label}")
    readme_html = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{safe_id} {title_label}</title>
<style>
body{{font:16px system-ui,sans-serif;max-width:52rem;margin:3rem auto;padding:0 1rem;
line-height:1.5}}code,pre{{background:#f4f4f4;padding:.15rem .3rem}}
pre{{padding:1rem;overflow:auto}}
</style></head>
<body><h1>{safe_id} {bundle_label} bundle</h1>
<p>This directory is relocatable. Keep its contents together. {scope_html}</p>
<h2>JBrowse Desktop 4.3.0</h2>
<p>Run the resolver in this directory, then open <code>{safe_id}.local.jbrowse</code>:</p>
<pre>./resolve-local.sh</pre>
<p>On Windows, double-click <code>resolve-local.cmd</code>. The resolver never modifies
<code>config.json</code>.</p>
<h2>JBrowse Web</h2>
<p>Serve this directory over HTTP and select
<a href="config.json"><code>config.json</code></a>. Every URI in the portable config is
relative.</p>
</body></html>
'''
    (bundle / "README.html").write_text(
        readme_html, encoding="utf-8", newline="\n"
    )
    (bundle / "README.txt").write_text(
        f"{result_id} {bundle_label} bundle\n\n"
        "JBrowse Desktop 4.3.0: run resolve-local.sh on Linux or "
        "resolve-local.cmd on Windows, then open "
        f"{result_id}.local.jbrowse. The portable config.json is not modified.\n",
        encoding="utf-8",
        newline="\n",
    )


def _copy_regular_tree(source: Path, destination: Path) -> None:
    for path in source.rglob("*"):
        if path.is_symlink():
            raise ManifestValidationError(
                f"raw guide evidence contains a symlink: {path.relative_to(source)}"
            )
    shutil.copytree(source, destination, copy_function=shutil.copy2)


def _artifact_inventory(root: Path) -> tuple[ArtifactRecord, ...]:
    records: list[ArtifactRecord] = []
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        relative = path.relative_to(root).as_posix()
        top = PurePosixPath(relative).parts[0]
        role = {
            "README.html": "readme",
            "README.txt": "readme",
            "annotation.gff3": "annotation_gff3",
            "config.json": "jbrowse_config",
            "guides.gff3": "guide_gff3",
            "guides.tsv": "guide_table",
            "inputs": "submitted_input",
            "local.template.jbrowse": "jbrowse_local_template",
            "resolve-local.cmd": "jbrowse_resolver",
            "resolve-local.ps1": "jbrowse_resolver",
            "resolve-local.sh": "jbrowse_resolver",
            "targets.fasta": "target_fasta",
            "targets.fasta.fai": "target_fai",
            "warnings.tsv": "warnings",
            "raw": "raw_evidence",
        }[top]
        records.append(artifact_record(root, relative, role))
    return tuple(records)


def _write_deterministic_zip(root: Path, result_id: str) -> None:
    archive = root / f"{result_id}.jbrowse.zip"
    files = sorted(path for path in root.rglob("*") if path.is_file() and path != archive)
    with zipfile.ZipFile(
        archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
    ) as handle:
        for path in files:
            relative = path.relative_to(root).as_posix()
            info = zipfile.ZipInfo(f"{result_id}.jbrowse/{relative}", _ZIP_TIMESTAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            mode = 0o755 if relative == "resolve-local.sh" else 0o644
            info.external_attr = (0o100000 | mode) << 16
            handle.writestr(info, path.read_bytes(), compresslevel=9)


def _validate_metadata_payload(
    value: Mapping[object, object], records: Mapping[str, ArtifactRecord]
) -> None:
    paths = set(records)
    expected_keys = {
        "aliases",
        "annotation",
        "application_version",
        "artifacts",
        "coordinate_conventions",
        "created_at",
        "download_archive",
        "engine",
        "fixed_flags",
        "genome_id",
        "genome_manifest_sha256",
        "inventory_scope",
        "jbrowse",
        "parameters",
        "result_id",
        "schema_version",
        "score",
        "source",
        "targets",
        "warning_count",
    }
    if set(value) != expected_keys:
        raise ManifestValidationError("guide result metadata fields do not match schema v1")
    created_at = value["created_at"]
    if not isinstance(created_at, str):
        raise ManifestValidationError("guide result created_at must be a string")
    validate_utc_timestamp(created_at)
    if not isinstance(value["application_version"], str) or not value["application_version"]:
        raise ManifestValidationError("guide result application_version must be non-empty")
    genome_sha = value["genome_manifest_sha256"]
    if not isinstance(genome_sha, str) or not _SHA256.fullmatch(genome_sha):
        raise ManifestValidationError("guide result genome manifest SHA-256 is invalid")
    warning_count = value["warning_count"]
    if not isinstance(warning_count, int) or isinstance(warning_count, bool) or warning_count < 0:
        raise ManifestValidationError("guide result warning_count must be non-negative")

    source = value["source"]
    if not isinstance(source, dict) or set(source) != {"bytes", "name", "path", "sha256"}:
        raise ManifestValidationError("guide result source fields do not match schema v1")
    source_path = source["path"]
    source_sha = source["sha256"]
    source_bytes = source["bytes"]
    if not isinstance(source_path, str) or source_path not in paths:
        raise ManifestValidationError("guide result source path is not inventoried")
    if not isinstance(source_sha, str) or not _SHA256.fullmatch(source_sha):
        raise ManifestValidationError("guide result source SHA-256 is invalid")
    if not isinstance(source_bytes, int) or isinstance(source_bytes, bool) or source_bytes < 0:
        raise ManifestValidationError("guide result source byte count is invalid")
    if records[source_path].sha256 != source_sha or records[source_path].bytes != source_bytes:
        raise ManifestValidationError("guide result source provenance disagrees with inventory")

    annotation = value["annotation"]
    if annotation is not None:
        annotation_keys = {"feature_count", "path", "sha256", "source_name"}
        if not isinstance(annotation, dict) or set(annotation) != annotation_keys:
            raise ManifestValidationError("guide result annotation fields do not match schema v1")
        annotation_path = annotation["path"]
        annotation_sha = annotation["sha256"]
        if not isinstance(annotation_path, str) or annotation_path not in paths:
            raise ManifestValidationError("guide result annotation path is not inventoried")
        if not isinstance(annotation_sha, str) or not _SHA256.fullmatch(annotation_sha):
            raise ManifestValidationError("guide result annotation SHA-256 is invalid")
        if records[annotation_path].sha256 != annotation_sha:
            raise ManifestValidationError(
                "guide result annotation provenance disagrees with inventory"
            )

    targets = value["targets"]
    if not isinstance(targets, list) or not targets:
        raise ManifestValidationError("guide result must record at least one target")
    target_ids: set[str] = set()
    target_keys = {
        "description",
        "error",
        "execution",
        "guide_count",
        "id",
        "length",
        "original_fasta_id",
        "raw_path",
        "sequence_sha256",
        "status",
    }
    for target in targets:
        if not isinstance(target, dict) or set(target) != target_keys:
            raise ManifestValidationError("guide result target fields do not match schema v1")
        target_id = target["id"]
        raw_path = target["raw_path"]
        status = target["status"]
        if not isinstance(target_id, str) or target_id in target_ids:
            raise ManifestValidationError("guide result target IDs must be unique strings")
        target_ids.add(target_id)
        if not isinstance(raw_path, str) or not any(
            path == raw_path or path.startswith(raw_path + "/") for path in paths
        ):
            raise ManifestValidationError("guide result target raw path is not inventoried")
        if status not in {"succeeded", "failed"}:
            raise ManifestValidationError("guide result target status is invalid")


def _validate_relative_config(root: Path, path: Path) -> None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ManifestValidationError("JBrowse config is unreadable") from error

    def visit(node: object) -> None:
        if isinstance(node, list):
            for item in node:
                visit(item)
        elif isinstance(node, dict):
            for key, item in node.items():
                if key == "uri":
                    if not isinstance(item, str):
                        raise ManifestValidationError("JBrowse URI must be a string")
                    validate_relative_path(item)
                    target = root / item
                    if target.is_symlink() or not target.is_file():
                        raise ManifestValidationError(
                            f"JBrowse URI does not resolve to a result file: {item}"
                        )
                visit(item)

    visit(value)


def _validate_archive(
    root: Path, result_id: str, archive_name: str, expected_paths: Sequence[str]
) -> None:
    archive = root / archive_name
    if archive.is_symlink() or not archive.is_file():
        raise ManifestValidationError("guide result archive is not a regular file")
    expected_names = [f"{result_id}.jbrowse/{path}" for path in expected_paths]
    try:
        with zipfile.ZipFile(archive) as handle:
            infos = handle.infolist()
            names = [info.filename for info in infos]
            if names != expected_names or names != sorted(names):
                raise ManifestValidationError("guide result archive inventory/order mismatch")
            for info, relative in zip(infos, expected_paths, strict=True):
                if info.flag_bits & 0x1:
                    raise ManifestValidationError("guide result archive contains encryption")
                if info.date_time != _ZIP_TIMESTAMP:
                    raise ManifestValidationError("guide result archive timestamp is not frozen")
                expected_mode = 0o755 if relative == "resolve-local.sh" else 0o644
                if (info.external_attr >> 16) & 0o777 != expected_mode:
                    raise ManifestValidationError(
                        f"guide result archive member mode mismatch: {relative}"
                    )
                if info.compress_type != zipfile.ZIP_DEFLATED:
                    raise ManifestValidationError(
                        f"guide result archive member compression mismatch: {relative}"
                    )
                if handle.read(info) != (root / relative).read_bytes():
                    raise ManifestValidationError(
                        f"guide result archive member mismatch: {relative}"
                    )
    except (OSError, zipfile.BadZipFile) as error:
        raise ManifestValidationError("guide result archive is unreadable") from error


def _validate_result_id(value: str) -> None:
    if not _RESULT_ID.fullmatch(value):
        raise InputValidationError(
            "result ID must be 1-64 lowercase ASCII letters, digits, dots, underscores, or hyphens"
        )


def _derived_result_id(path: Path, created_at: str) -> str:
    stem = re.sub(r"(?i)\.(?:fasta|fna|fa)$", "", path.name)
    stem = re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-") or "guide-run"
    stamp = created_at.replace("-", "").replace(":", "").replace("T", "-").rstrip("Z")
    return f"{stem[:35]}-{stamp}-{uuid.uuid4().hex[:8]}"


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
