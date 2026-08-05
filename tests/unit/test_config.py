from pathlib import Path

import pytest

from crispr_drawer.config import ConfigurationError, StorageConfig


def test_storage_defaults_are_separate_absolute_roots() -> None:
    config = StorageConfig.from_mapping({})

    assert config == StorageConfig(Path("/scratch"), Path("/genomes"), Path("/results"))


def test_storage_roots_must_be_absolute() -> None:
    with pytest.raises(ConfigurationError, match="absolute"):
        StorageConfig.from_mapping({"CRISPR_DRAWER_SCRATCH": "relative"})


def test_storage_roots_must_be_distinct_after_normalization() -> None:
    with pytest.raises(ConfigurationError, match="distinct"):
        StorageConfig.from_mapping(
            {
                "CRISPR_DRAWER_SCRATCH": "/data/../genomes",
                "CRISPR_DRAWER_GENOMES": "/genomes",
            }
        )


def test_storage_roots_must_not_overlap_or_use_filesystem_root() -> None:
    with pytest.raises(ConfigurationError, match="overlap"):
        StorageConfig.from_mapping(
            {
                "CRISPR_DRAWER_SCRATCH": "/data",
                "CRISPR_DRAWER_GENOMES": "/data/genomes",
            }
        )
    with pytest.raises(ConfigurationError, match="filesystem root"):
        StorageConfig.from_mapping({"CRISPR_DRAWER_SCRATCH": "/"})
