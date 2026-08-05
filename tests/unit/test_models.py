import pytest

from crispr_drawer.errors import ManifestValidationError
from crispr_drawer.models import SourceInfo, validate_relative_path


@pytest.mark.parametrize("path", ["/absolute", "../escape", "a/../escape", "windows\\path"])
def test_manifest_paths_must_be_canonical_relative_posix(path: str) -> None:
    with pytest.raises(ManifestValidationError, match="unsafe relative"):
        validate_relative_path(path)


def test_accession_provenance_shape_is_frozen_without_selecting_a_provider() -> None:
    source = SourceInfo(
        kind="accession",
        canonical_accession="ASSEMBLY.1",
        provider="provider-chosen-later",
        source_uri="https://provider.invalid/ASSEMBLY.1",
        retrieved_at="2026-08-05T12:00:00Z",
        metadata={},
    )
    source.validate()
