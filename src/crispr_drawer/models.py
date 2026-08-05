"""Strict versioned models for the immutable genome registry."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import cast

from crispr_drawer.bowtie import BOWTIE_SMALL_INDEX_SUFFIXES
from crispr_drawer.errors import ManifestValidationError
from crispr_drawer.serialization import JsonValue

GENOME_MANIFEST_SCHEMA = "crispr-drawer/genome-manifest/v1"
_GENOME_ID = re.compile(r"[a-z0-9](?:[a-z0-9._-]{0,62}[a-z0-9])?\Z")
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")


def validate_genome_id(value: str) -> str:
    if not _GENOME_ID.fullmatch(value):
        raise ManifestValidationError(
            "genome ID must be 1-64 lowercase ASCII letters, digits, dots, underscores, or hyphens"
        )
    return value


def validate_relative_path(value: str) -> str:
    path = PurePosixPath(value)
    if (
        not value
        or "\\" in value
        or path.is_absolute()
        or ".." in path.parts
        or "." in path.parts
    ):
        raise ManifestValidationError(f"unsafe relative artifact path: {value!r}")
    if path.as_posix() != value:
        raise ManifestValidationError(f"artifact path is not canonical POSIX: {value!r}")
    return value


def validate_utc_timestamp(value: str) -> str:
    if not value.endswith("Z"):
        raise ManifestValidationError("timestamps must use UTC Z form")
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as error:
        raise ManifestValidationError(f"invalid timestamp: {value!r}") from error
    if parsed.tzinfo != UTC:
        raise ManifestValidationError("timestamps must use UTC")
    return value


@dataclass(frozen=True, slots=True)
class ArtifactRecord:
    role: str
    path: str
    bytes: int
    sha256: str

    def validate(self) -> None:
        if not self.role or not re.fullmatch(r"[a-z][a-z0-9_]*", self.role):
            raise ManifestValidationError(f"invalid artifact role: {self.role!r}")
        validate_relative_path(self.path)
        if self.bytes < 0:
            raise ManifestValidationError("artifact byte count cannot be negative")
        if not _SHA256.fullmatch(self.sha256):
            raise ManifestValidationError("artifact SHA-256 must be 64 lowercase hex characters")

    def to_json(self) -> dict[str, JsonValue]:
        return {"bytes": self.bytes, "path": self.path, "role": self.role, "sha256": self.sha256}

    @classmethod
    def from_json(cls, value: object) -> ArtifactRecord:
        data = _strict_object(value, {"bytes", "path", "role", "sha256"}, "artifact")
        record = cls(
            role=_string(data["role"], "artifact role"),
            path=_string(data["path"], "artifact path"),
            bytes=_integer(data["bytes"], "artifact bytes"),
            sha256=_string(data["sha256"], "artifact sha256"),
        )
        record.validate()
        return record


@dataclass(frozen=True, slots=True)
class SequenceRecord:
    id: str
    description: str
    length: int
    sha256: str
    circular: bool | None = None
    alphabet: str = "DNA_IUPAC"

    def validate(self) -> None:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]*", self.id):
            raise ManifestValidationError(f"unsafe FASTA sequence ID: {self.id!r}")
        if self.length <= 0:
            raise ManifestValidationError("sequence length must be positive")
        if self.alphabet != "DNA_IUPAC":
            raise ManifestValidationError("manifest v1 supports only DNA_IUPAC sequences")
        if not _SHA256.fullmatch(self.sha256):
            raise ManifestValidationError("sequence SHA-256 must be 64 lowercase hex characters")

    def to_json(self) -> dict[str, JsonValue]:
        return {
            "alphabet": self.alphabet,
            "circular": self.circular,
            "description": self.description,
            "id": self.id,
            "length": self.length,
            "sha256": self.sha256,
        }

    @classmethod
    def from_json(cls, value: object) -> SequenceRecord:
        data = _strict_object(
            value,
            {"alphabet", "circular", "description", "id", "length", "sha256"},
            "sequence",
        )
        circular_value = data["circular"]
        if circular_value is not None and not isinstance(circular_value, bool):
            raise ManifestValidationError("sequence circular must be boolean or null")
        record = cls(
            id=_string(data["id"], "sequence id"),
            description=_string(data["description"], "sequence description"),
            length=_integer(data["length"], "sequence length"),
            sha256=_string(data["sha256"], "sequence sha256"),
            circular=circular_value,
            alphabet=_string(data["alphabet"], "sequence alphabet"),
        )
        record.validate()
        return record


@dataclass(frozen=True, slots=True)
class SourceInfo:
    kind: str
    canonical_accession: str | None
    provider: str | None
    source_uri: str | None
    retrieved_at: str | None
    metadata: dict[str, str]

    def validate(self) -> None:
        provenance = (
            self.canonical_accession,
            self.provider,
            self.source_uri,
            self.retrieved_at,
        )
        if self.kind == "upload":
            if any(value is not None for value in provenance):
                raise ManifestValidationError(
                    "upload source cannot claim accession retrieval provenance"
                )
        elif self.kind == "accession":
            if any(value is None or not value for value in provenance):
                raise ManifestValidationError(
                    "accession source requires accession, provider, URI, and retrieval time"
                )
            validate_utc_timestamp(cast(str, self.retrieved_at))
        else:
            raise ManifestValidationError(f"unsupported source kind: {self.kind!r}")
        if any(not key or not isinstance(value, str) for key, value in self.metadata.items()):
            raise ManifestValidationError("source metadata must map non-empty strings to strings")

    def to_json(self) -> dict[str, JsonValue]:
        return {
            "canonical_accession": self.canonical_accession,
            "kind": self.kind,
            "metadata": dict(sorted(self.metadata.items())),
            "provider": self.provider,
            "retrieved_at": self.retrieved_at,
            "source_uri": self.source_uri,
        }

    @classmethod
    def upload(cls, original_fasta_name: str, original_gff3_name: str | None) -> SourceInfo:
        metadata = {"original_fasta_name": original_fasta_name}
        if original_gff3_name is not None:
            metadata["original_gff3_name"] = original_gff3_name
        return cls("upload", None, None, None, None, metadata)

    @classmethod
    def from_json(cls, value: object) -> SourceInfo:
        keys = {
            "canonical_accession",
            "kind",
            "metadata",
            "provider",
            "retrieved_at",
            "source_uri",
        }
        data = _strict_object(value, keys, "source")
        metadata_object = _object(data["metadata"], "source metadata")
        metadata = {
            _string(key, "source metadata key"): _string(item, "source metadata value")
            for key, item in metadata_object.items()
        }
        source = cls(
            kind=_string(data["kind"], "source kind"),
            canonical_accession=_optional_string(
                data["canonical_accession"], "canonical accession"
            ),
            provider=_optional_string(data["provider"], "source provider"),
            source_uri=_optional_string(data["source_uri"], "source URI"),
            retrieved_at=_optional_string(data["retrieved_at"], "retrieved at"),
            metadata=metadata,
        )
        source.validate()
        return source


@dataclass(frozen=True, slots=True)
class PreparationInfo:
    bowtie_index_prefix: str
    fasta_line_bases: int
    max_records: int
    max_total_bases: int
    max_input_bytes: int

    def validate(self) -> None:
        validate_relative_path(self.bowtie_index_prefix)
        if self.fasta_line_bases != 60:
            raise ManifestValidationError("manifest v1 normalized FASTA line width must be 60")
        if min(self.max_records, self.max_total_bases, self.max_input_bytes) <= 0:
            raise ManifestValidationError("preparation limits must be positive")

    def to_json(self) -> dict[str, JsonValue]:
        return {
            "bowtie_index_prefix": self.bowtie_index_prefix,
            "fasta_line_bases": self.fasta_line_bases,
            "limits": {
                "max_input_bytes": self.max_input_bytes,
                "max_records": self.max_records,
                "max_total_bases": self.max_total_bases,
            },
        }

    @classmethod
    def from_json(cls, value: object) -> PreparationInfo:
        data = _strict_object(
            value, {"bowtie_index_prefix", "fasta_line_bases", "limits"}, "preparation"
        )
        limits = _strict_object(
            data["limits"], {"max_input_bytes", "max_records", "max_total_bases"}, "limits"
        )
        result = cls(
            bowtie_index_prefix=_string(data["bowtie_index_prefix"], "bowtie index prefix"),
            fasta_line_bases=_integer(data["fasta_line_bases"], "FASTA line width"),
            max_records=_integer(limits["max_records"], "maximum records"),
            max_total_bases=_integer(limits["max_total_bases"], "maximum total bases"),
            max_input_bytes=_integer(limits["max_input_bytes"], "maximum input bytes"),
        )
        result.validate()
        return result


@dataclass(frozen=True, slots=True)
class GenomeManifest:
    genome_id: str
    display_name: str
    created_at: str
    source: SourceInfo
    inputs: tuple[ArtifactRecord, ...]
    sequences: tuple[SequenceRecord, ...]
    artifacts: tuple[ArtifactRecord, ...]
    tools: dict[str, str]
    preparation: PreparationInfo
    annotation_available: bool
    guide_design_available: bool
    homarm_available: bool
    schema_version: str = GENOME_MANIFEST_SCHEMA
    state: str = "ready"

    def validate(self) -> None:
        if self.schema_version != GENOME_MANIFEST_SCHEMA:
            raise ManifestValidationError(f"unsupported genome manifest: {self.schema_version!r}")
        validate_genome_id(self.genome_id)
        if not self.display_name.strip() or len(self.display_name) > 200:
            raise ManifestValidationError(
                "display name must contain 1-200 non-whitespace characters"
            )
        if self.state != "ready":
            raise ManifestValidationError("published manifest state must be ready")
        validate_utc_timestamp(self.created_at)
        self.source.validate()
        self.preparation.validate()
        if not all(
            isinstance(value, bool)
            for value in (
                self.annotation_available,
                self.guide_design_available,
                self.homarm_available,
            )
        ):
            raise ManifestValidationError("capabilities must be boolean")
        if not self.inputs or not self.sequences or not self.artifacts:
            raise ManifestValidationError(
                "manifest inputs, sequences, and artifacts cannot be empty"
            )
        for record in (*self.inputs, *self.artifacts):
            record.validate()
        for sequence in self.sequences:
            sequence.validate()
        paths = [record.path for record in (*self.inputs, *self.artifacts)]
        if len(set(paths)) != len(paths):
            raise ManifestValidationError("manifest artifact paths must be unique")
        sequence_ids = [record.id for record in self.sequences]
        if len(set(sequence_ids)) != len(sequence_ids):
            raise ManifestValidationError("manifest sequence IDs must be unique")
        if not {"bowtie_build", "crispr_drawer"}.issubset(self.tools):
            raise ManifestValidationError(
                "manifest must identify Bowtie and CRISPR Drawer versions"
            )
        if any(
            not re.fullmatch(r"[a-z][a-z0-9_]*", name) or not value
            for name, value in self.tools.items()
        ):
            raise ManifestValidationError("tool names and versions must be non-empty and canonical")

    def to_json(self) -> dict[str, JsonValue]:
        self.validate()
        return {
            "artifacts": [record.to_json() for record in self.artifacts],
            "capabilities": cast(dict[str, JsonValue], self.capability_flags()),
            "created_at": self.created_at,
            "display_name": self.display_name,
            "genome_id": self.genome_id,
            "inputs": [record.to_json() for record in self.inputs],
            "preparation": self.preparation.to_json(),
            "schema_version": self.schema_version,
            "sequences": [record.to_json() for record in self.sequences],
            "source": self.source.to_json(),
            "state": self.state,
            "tools": dict(sorted(self.tools.items())),
        }

    @classmethod
    def from_json(cls, value: object) -> GenomeManifest:
        keys = {
            "artifacts",
            "capabilities",
            "created_at",
            "display_name",
            "genome_id",
            "inputs",
            "preparation",
            "schema_version",
            "sequences",
            "source",
            "state",
            "tools",
        }
        data = _strict_object(value, keys, "genome manifest")
        capabilities = _strict_object(
            data["capabilities"], {"annotations", "guide_design", "homarm"}, "capabilities"
        )
        parsed_capabilities: dict[str, bool] = {}
        for name, capability in capabilities.items():
            if not isinstance(capability, bool):
                raise ManifestValidationError(f"{name} capability must be boolean")
            parsed_capabilities[name] = capability
        tools_object = _object(data["tools"], "tools")
        tools = {
            _string(key, "tool name"): _string(item, "tool version")
            for key, item in tools_object.items()
        }
        result = cls(
            genome_id=_string(data["genome_id"], "genome id"),
            display_name=_string(data["display_name"], "display name"),
            created_at=_string(data["created_at"], "created at"),
            source=SourceInfo.from_json(data["source"]),
            inputs=tuple(
                ArtifactRecord.from_json(item) for item in _array(data["inputs"], "inputs")
            ),
            sequences=tuple(
                SequenceRecord.from_json(item) for item in _array(data["sequences"], "sequences")
            ),
            artifacts=tuple(
                ArtifactRecord.from_json(item) for item in _array(data["artifacts"], "artifacts")
            ),
            tools=tools,
            preparation=PreparationInfo.from_json(data["preparation"]),
            annotation_available=parsed_capabilities["annotations"],
            guide_design_available=parsed_capabilities["guide_design"],
            homarm_available=parsed_capabilities["homarm"],
            schema_version=_string(data["schema_version"], "schema version"),
            state=_string(data["state"], "manifest state"),
        )
        result.validate()
        return result

    def validate_capabilities_for_publication(self) -> None:
        """Check current preparation policy only while creating a new immutable manifest."""

        if self.capability_flags() != self.derived_capability_flags():
            raise ManifestValidationError(
                "capabilities do not match the manifest's declared artifact set"
            )

    def capability_flags(self) -> dict[str, bool]:
        """Return the immutable capability claims stored in this manifest."""

        return {
            "annotations": self.annotation_available,
            "guide_design": self.guide_design_available,
            "homarm": self.homarm_available,
        }

    def derived_capability_flags(self) -> dict[str, bool]:
        """Apply current preparation policy to a manifest being newly published."""

        return derive_capability_flags(
            inputs=self.inputs,
            artifacts=self.artifacts,
            preparation=self.preparation,
            annotation_available=self.annotation_available,
        )


def derive_capability_flags(
    *,
    inputs: tuple[ArtifactRecord, ...],
    artifacts: tuple[ArtifactRecord, ...],
    preparation: PreparationInfo,
    annotation_available: bool,
) -> dict[str, bool]:
    """Derive capabilities for a new manifest from its declared data artifacts."""

    paths_by_role: dict[str, set[str]] = {}
    for record in (*inputs, *artifacts):
        paths_by_role.setdefault(record.role, set()).add(record.path)
    required_bowtie = {
        preparation.bowtie_index_prefix + suffix for suffix in BOWTIE_SMALL_INDEX_SUFFIXES
    }
    return {
        "annotations": annotation_available,
        "guide_design": required_bowtie.issubset(paths_by_role.get("bowtie_index", set())),
        "homarm": bool(paths_by_role.get("normalized_fasta")),
    }


def _strict_object(value: object, keys: set[str], label: str) -> dict[str, object]:
    data = _object(value, label)
    if set(data) != keys:
        missing = sorted(keys - set(data))
        extra = sorted(set(data) - keys)
        raise ManifestValidationError(f"{label} keys mismatch; missing={missing}, extra={extra}")
    return data


def _object(value: object, label: str) -> dict[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise ManifestValidationError(f"{label} must be a JSON object with string keys")
    return cast(dict[str, object], value)


def _array(value: object, label: str) -> list[object]:
    if not isinstance(value, list):
        raise ManifestValidationError(f"{label} must be a JSON array")
    return cast(list[object], value)


def _string(value: object, label: str) -> str:
    if not isinstance(value, str):
        raise ManifestValidationError(f"{label} must be a string")
    return value


def _optional_string(value: object, label: str) -> str | None:
    if value is None:
        return None
    return _string(value, label)


def _integer(value: object, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ManifestValidationError(f"{label} must be an integer")
    return value
