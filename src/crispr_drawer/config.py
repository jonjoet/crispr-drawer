"""Validated process configuration shared by CLI and Streamlit."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


class ConfigurationError(ValueError):
    """Raised when runtime storage configuration is unsafe or ambiguous."""


@dataclass(frozen=True, slots=True)
class StorageConfig:
    """Three workflow roots and an optional, lazily resolved selection root."""

    scratch: Path
    genomes: Path
    results: Path
    selections: Path | None = None

    @classmethod
    def from_mapping(cls, values: Mapping[str, str]) -> StorageConfig:
        config = cls(
            scratch=Path(values.get("CRISPR_DRAWER_SCRATCH", "/scratch")),
            genomes=Path(values.get("CRISPR_DRAWER_GENOMES", "/genomes")),
            results=Path(values.get("CRISPR_DRAWER_RESULTS", "/results")),
            selections=(Path(values["CRISPR_DRAWER_SELECTIONS"])
                        if "CRISPR_DRAWER_SELECTIONS" in values else None),
        )
        config.validate()
        return config

    @classmethod
    def from_environment(cls) -> StorageConfig:
        return cls.from_mapping(os.environ)

    def validate(self) -> None:
        roots: tuple[Path, ...] = (self.scratch, self.genomes, self.results)
        if self.selections is not None:
            roots += (self.selections,)
        self._validate_roots(roots)

    def selection_root(self) -> Path:
        root = self.selections if self.selections is not None else Path("/selections")
        self._validate_roots((self.scratch, self.genomes, self.results, root))
        return root

    @staticmethod
    def _validate_roots(roots: tuple[Path, ...]) -> None:
        if any(not root.is_absolute() for root in roots):
            raise ConfigurationError("storage roots must be absolute paths")

        normalized = tuple(root.resolve(strict=False) for root in roots)
        if len(set(normalized)) != len(normalized):
            raise ConfigurationError("storage roots must be distinct")
        if any(root == Path("/") for root in normalized):
            raise ConfigurationError("storage roots cannot be the filesystem root")
        if any(
            left in right.parents
            for index, left in enumerate(normalized)
            for right in normalized[index + 1 :]
        ) or any(
            right in left.parents
            for index, left in enumerate(normalized)
            for right in normalized[index + 1 :]
        ):
            raise ConfigurationError("storage roots must not overlap")
