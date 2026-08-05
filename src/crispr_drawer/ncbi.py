"""Pinned NCBI Datasets accession download and safe package extraction."""

from __future__ import annotations

import json
import re
import shutil
import stat
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Protocol, cast
from zipfile import BadZipFile, ZipFile, ZipInfo

from crispr_drawer.errors import InputValidationError, ToolExecutionError
from crispr_drawer.files import sha256_file

NCBI_DATASETS_VERSION = "18.34.0"
NCBI_DATASETS_PROVIDER = "NCBI Datasets"
_ASSEMBLY_ACCESSION = re.compile(r"GC[AF]_[0-9]{9}\.[0-9]+\Z", re.IGNORECASE)
_MAX_PACKAGE_MEMBERS = 1_000


@dataclass(frozen=True, slots=True)
class ProviderFile:
    relative_path: str
    role: str


@dataclass(frozen=True, slots=True)
class FetchedAssembly:
    fasta_path: Path
    gff3_path: Path | None
    canonical_accession: str
    default_display_name: str
    source_uri: str
    metadata: dict[str, str]
    input_files: tuple[ProviderFile, ...]
    artifact_files: tuple[ProviderFile, ...]
    datasets_version: str


class AccessionFetcher(Protocol):
    def fetch(
        self, accession: str, work: Path, max_input_bytes: int
    ) -> FetchedAssembly: ...


class NcbiDatasetsClient:
    """Invoke the pinned CLI without a shell and normalize its package layout."""

    def __init__(self, executable: Path, timeout_seconds: int = 900) -> None:
        if not executable.is_absolute():
            raise InputValidationError("NCBI Datasets executable path must be absolute")
        if timeout_seconds <= 0:
            raise InputValidationError("NCBI Datasets timeout must be positive")
        self.executable = executable
        self.timeout_seconds = timeout_seconds

    def version(self) -> str:
        result = self._run((str(self.executable), "version"))
        version = _parse_version(result.stdout.decode("utf-8", errors="replace"))
        if version != NCBI_DATASETS_VERSION:
            raise ToolExecutionError(
                f"NCBI Datasets version mismatch: expected {NCBI_DATASETS_VERSION}, got {version}"
            )
        return version

    def fetch(self, accession: str, work: Path, max_input_bytes: int) -> FetchedAssembly:
        requested = validate_assembly_accession(accession)
        if max_input_bytes <= 0:
            raise InputValidationError("maximum accession input bytes must be positive")
        version = self.version()
        download = work / ".ncbi-download"
        download.mkdir(parents=True, exist_ok=False)
        package = download / "ncbi_dataset.zip"
        logs = work / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        stdout_path = logs / "ncbi-datasets.stdout"
        stderr_path = logs / "ncbi-datasets.stderr"
        argv = (
            str(self.executable),
            "download",
            "genome",
            "accession",
            requested,
            "--include",
            "genome,gff3",
            "--filename",
            str(package),
            "--no-progressbar",
        )
        try:
            result = self._run(argv, cwd=work)
            stdout_path.write_bytes(result.stdout)
            stderr_path.write_bytes(result.stderr)
            if not package.is_file() or package.is_symlink():
                raise ToolExecutionError("NCBI Datasets completed without a regular data package")
            package_bytes = package.stat().st_size
            if package_bytes > max_input_bytes:
                raise ToolExecutionError(
                    "NCBI Datasets package exceeds the configured maximum input size"
                )
            package_sha256 = sha256_file(package)
            fetched = _extract_genome_package(
                package,
                work / "inputs" / "ncbi",
                requested,
                max_input_bytes,
                package_bytes,
                package_sha256,
                version,
            )
            return FetchedAssembly(
                fasta_path=fetched.fasta_path,
                gff3_path=fetched.gff3_path,
                canonical_accession=fetched.canonical_accession,
                default_display_name=fetched.default_display_name,
                source_uri=fetched.source_uri,
                metadata=fetched.metadata,
                input_files=fetched.input_files,
                artifact_files=(
                    ProviderFile("logs/ncbi-datasets.stdout", "ncbi_datasets_stdout"),
                    ProviderFile("logs/ncbi-datasets.stderr", "ncbi_datasets_stderr"),
                ),
                datasets_version=version,
            )
        finally:
            shutil.rmtree(download, ignore_errors=True)

    def _run(
        self, argv: tuple[str, ...], *, cwd: Path | None = None
    ) -> subprocess.CompletedProcess[bytes]:
        try:
            result = subprocess.run(
                argv,
                cwd=cwd,
                check=False,
                capture_output=True,
                timeout=self.timeout_seconds,
            )
        except subprocess.TimeoutExpired as error:
            raise ToolExecutionError(
                f"NCBI Datasets timed out after {self.timeout_seconds} seconds"
            ) from error
        except OSError as error:
            raise ToolExecutionError(
                f"cannot execute pinned NCBI Datasets client: {error}"
            ) from error
        if result.returncode != 0:
            detail = result.stderr.decode("utf-8", errors="replace").strip()
            if len(detail) > 2_000:
                detail = detail[-2_000:]
            suffix = f": {detail}" if detail else ""
            raise ToolExecutionError(
                f"NCBI Datasets exited with status {result.returncode}{suffix}"
            )
        return result


def validate_assembly_accession(value: str) -> str:
    candidate = value.strip().upper()
    if not _ASSEMBLY_ACCESSION.fullmatch(candidate):
        raise InputValidationError(
            "accession must be one versioned NCBI assembly accession such as GCF_000005845.2"
        )
    return candidate


def _parse_version(output: str) -> str:
    matches = re.findall(
        r"^datasets version:\s*([0-9]+\.[0-9]+\.[0-9]+)\s*$", output, re.MULTILINE
    )
    if len(matches) != 1:
        raise ToolExecutionError("cannot determine the NCBI Datasets client version")
    return cast(str, matches[0])


def _extract_genome_package(
    package: Path,
    destination: Path,
    requested_accession: str,
    max_input_bytes: int,
    package_bytes: int,
    package_sha256: str,
    datasets_version: str,
) -> FetchedAssembly:
    try:
        with ZipFile(package) as archive:
            members = _validated_members(archive)
            report_info = _required_member(
                members, "ncbi_dataset/data/assembly_data_report.jsonl"
            )
            catalog_info = _required_member(
                members, "ncbi_dataset/data/dataset_catalog.json"
            )
            report_path = destination / "assembly_data_report.jsonl"
            catalog_path = destination / "dataset_catalog.json"
            _extract_file(archive, report_info, report_path, max_input_bytes)
            _extract_file(archive, catalog_info, catalog_path, max_input_bytes)
            report = _read_single_report(report_path)
            canonical = _report_string(report, ("accession",), "assembly accession").upper()
            validate_assembly_accession(canonical)
            if canonical != requested_accession:
                raise ToolExecutionError(
                    "NCBI Datasets returned accession "
                    f"{canonical} for requested {requested_accession}"
                )

            assembly_root = f"ncbi_dataset/data/{canonical}/"
            fasta_info = _single_matching_member(
                members,
                lambda name: name.startswith(assembly_root) and name.endswith("_genomic.fna"),
                "genomic FASTA",
                required=True,
            )
            gff_info = _single_matching_member(
                members,
                lambda name: name.startswith(assembly_root)
                and (name.endswith("genomic.gff") or name.endswith("_genomic.gff")),
                "genomic GFF3",
                required=False,
            )
            fasta_path = destination / "genomic.fna"
            _extract_file(archive, cast(ZipInfo, fasta_info), fasta_path, max_input_bytes)
            gff3_path: Path | None = None
            if gff_info is not None:
                gff3_path = destination / "genomic.gff3"
                _extract_file(archive, gff_info, gff3_path, max_input_bytes)

            input_files = [
                ProviderFile("inputs/ncbi/assembly_data_report.jsonl", "ncbi_assembly_report"),
                ProviderFile("inputs/ncbi/dataset_catalog.json", "ncbi_dataset_catalog"),
                ProviderFile("inputs/ncbi/genomic.fna", "accession_fasta"),
            ]
            checksum_info = members.get("md5sum.txt")
            if checksum_info is not None:
                checksum_path = destination / "md5sum.txt"
                _extract_file(archive, checksum_info, checksum_path, max_input_bytes)
                input_files.append(
                    ProviderFile("inputs/ncbi/md5sum.txt", "ncbi_package_checksums")
                )
            if gff3_path is not None:
                input_files.append(
                    ProviderFile("inputs/ncbi/genomic.gff3", "accession_gff3")
                )

            organism = _report_string(report, ("organism", "organismName"), "organism name")
            assembly_name = _report_string(
                report, ("assemblyInfo", "assemblyName"), "assembly name"
            )
            source_database = _report_string(
                report, ("sourceDatabase",), "source database"
            )
            metadata = {
                "assembly_name": assembly_name,
                "datasets_version": datasets_version,
                "organism_name": organism,
                "package_bytes": str(package_bytes),
                "package_sha256": package_sha256,
                "requested_accession": requested_accession,
                "source_database": source_database,
            }
            return FetchedAssembly(
                fasta_path=fasta_path,
                gff3_path=gff3_path,
                canonical_accession=canonical,
                default_display_name=_default_display_name(organism, assembly_name, canonical),
                source_uri=f"https://www.ncbi.nlm.nih.gov/datasets/genome/{canonical}/",
                metadata=metadata,
                input_files=tuple(input_files),
                artifact_files=(),
                datasets_version=datasets_version,
            )
    except (BadZipFile, OSError, RuntimeError) as error:
        raise ToolExecutionError(f"cannot read NCBI Datasets package: {error}") from error


def _validated_members(archive: ZipFile) -> dict[str, ZipInfo]:
    infos = archive.infolist()
    if not infos or len(infos) > _MAX_PACKAGE_MEMBERS:
        raise ToolExecutionError("NCBI Datasets package has an invalid member count")
    members: dict[str, ZipInfo] = {}
    for info in infos:
        name = info.filename
        path = PurePosixPath(name)
        if (
            not name
            or "\\" in name
            or path.is_absolute()
            or ".." in path.parts
            or "." in path.parts
            or path.as_posix() != name.rstrip("/")
        ):
            raise ToolExecutionError(f"NCBI Datasets package contains unsafe path: {name!r}")
        canonical = name.rstrip("/")
        if canonical in members:
            raise ToolExecutionError(
                f"NCBI Datasets package contains duplicate member: {canonical}"
            )
        mode = info.external_attr >> 16
        if stat.S_ISLNK(mode):
            raise ToolExecutionError(
                f"NCBI Datasets package contains a symbolic link: {canonical}"
            )
        if info.flag_bits & 0x1:
            raise ToolExecutionError(
                f"NCBI Datasets package contains an encrypted member: {canonical}"
            )
        members[canonical] = info
    return members


def _required_member(members: dict[str, ZipInfo], name: str) -> ZipInfo:
    try:
        return members[name]
    except KeyError as error:
        raise ToolExecutionError(f"NCBI Datasets package is missing {name}") from error


def _single_matching_member(
    members: dict[str, ZipInfo],
    predicate: Callable[[str], bool],
    label: str,
    *,
    required: bool,
) -> ZipInfo | None:
    matches = [
        info
        for name, info in members.items()
        if not info.is_dir() and predicate(name)
    ]
    if not matches and not required:
        return None
    if len(matches) != 1:
        raise ToolExecutionError(
            f"NCBI Datasets package must contain exactly one {label}; found {len(matches)}"
        )
    return matches[0]


def _extract_file(archive: ZipFile, info: ZipInfo, destination: Path, max_bytes: int) -> None:
    if info.is_dir() or info.file_size > max_bytes:
        raise ToolExecutionError(
            f"NCBI Datasets member exceeds the configured maximum or is not a file: {info.filename}"
        )
    destination.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    with archive.open(info, "r") as source, destination.open("xb") as output:
        while chunk := source.read(1024 * 1024):
            written += len(chunk)
            if written > max_bytes:
                raise ToolExecutionError(
                    f"NCBI Datasets member exceeds the configured maximum: {info.filename}"
                )
            output.write(chunk)
    if written != info.file_size:
        raise ToolExecutionError(f"NCBI Datasets member size mismatch: {info.filename}")


def _read_single_report(path: Path) -> dict[str, object]:
    try:
        lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        if len(lines) != 1:
            raise ToolExecutionError(
                f"NCBI Datasets package must describe one assembly; found {len(lines)} reports"
            )
        value = json.loads(lines[0])
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ToolExecutionError("NCBI assembly report is not valid JSON Lines") from error
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise ToolExecutionError("NCBI assembly report must contain a JSON object")
    return cast(dict[str, object], value)


def _report_string(report: dict[str, object], path: tuple[str, ...], label: str) -> str:
    value: object = report
    for key in path:
        if not isinstance(value, dict) or key not in value:
            raise ToolExecutionError(f"NCBI assembly report is missing {label}")
        value = cast(dict[str, object], value)[key]
    if not isinstance(value, str) or not value.strip():
        raise ToolExecutionError(f"NCBI assembly report has invalid {label}")
    return value.strip()


def _default_display_name(organism: str, assembly_name: str, accession: str) -> str:
    value = f"{organism} — {assembly_name} ({accession})"
    if len(value) <= 200:
        return value
    suffix = f" ({accession})"
    return organism[: 200 - len(suffix)].rstrip() + suffix
