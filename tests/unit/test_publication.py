import shutil
import threading
from pathlib import Path

import pytest

import crispr_drawer.publication as publication
from crispr_drawer.errors import ManifestValidationError, PublicationError
from crispr_drawer.publication import cleanup_staging, publish_tree


def _source(tmp_path: Path, name: str = "source") -> Path:
    source = tmp_path / name
    source.mkdir()
    (source / "manifest.json").write_text("{}\n", encoding="utf-8")
    return source


@pytest.fixture(autouse=True)
def recorded_sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    sleeps: list[float] = []
    monkeypatch.setattr(publication, "_sleep", sleeps.append)
    return sleeps


def test_publish_tree_retries_transiently_unreadable_staging(
    tmp_path: Path, recorded_sleeps: list[float]
) -> None:
    source = _source(tmp_path)
    destination = tmp_path / "results"
    attempts: list[Path] = []

    def eventually_consistent(path: Path) -> None:
        attempts.append(path)
        if len(attempts) < 3:
            raise ManifestValidationError("artifact mismatch: manifest.json")

    result = publish_tree(source, destination, "result-1", eventually_consistent)

    assert result == destination / "result-1"
    assert len(attempts) == 3
    assert recorded_sleeps == list(publication._VALIDATION_RETRY_DELAYS_SECONDS[:2])
    assert list((destination / ".staging").iterdir()) == []


def test_publish_tree_rejects_staging_that_never_validates(
    tmp_path: Path, recorded_sleeps: list[float]
) -> None:
    source = _source(tmp_path)
    destination = tmp_path / "results"
    attempts: list[Path] = []

    def always_corrupt(path: Path) -> None:
        attempts.append(path)
        raise ManifestValidationError("artifact mismatch: manifest.json")

    with pytest.raises(ManifestValidationError, match="artifact mismatch"):
        publish_tree(source, destination, "result-1", always_corrupt)

    assert len(attempts) == len(publication._VALIDATION_RETRY_DELAYS_SECONDS) + 1
    assert recorded_sleeps == list(publication._VALIDATION_RETRY_DELAYS_SECONDS)
    assert not (destination / "result-1").exists()
    assert list((destination / ".staging").iterdir()) == []


def test_publish_tree_copies_verifies_and_renames(tmp_path: Path) -> None:
    source = _source(tmp_path)
    destination = tmp_path / "genomes"
    validated: list[Path] = []

    result = publish_tree(source, destination, "genome-1", validated.append)

    assert result == destination / "genome-1"
    assert (result / "manifest.json").read_text() == "{}\n"
    assert len(validated) == 1
    assert list((destination / ".staging").iterdir()) == []


def test_publish_tree_can_skip_metadata_for_smb(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _source(tmp_path)
    nested = source / "nested"
    nested.mkdir()
    (nested / "artifact.bin").write_bytes(b"artifact\x00bytes")
    (source / "empty").mkdir()
    destination = tmp_path / "genomes"
    monkeypatch.setenv("CRISPR_DRAWER_PRESERVE_PUBLICATION_METADATA", "false")

    def reject_copytree(*args: object, **kwargs: object) -> Path:
        raise OSError(1, "metadata preservation is unavailable")

    monkeypatch.setattr(publication.shutil, "copytree", reject_copytree)

    result = publish_tree(source, destination, "smb-safe", lambda path: None)

    assert (result / "manifest.json").read_text(encoding="utf-8") == "{}\n"
    assert (result / "nested" / "artifact.bin").read_bytes() == b"artifact\x00bytes"
    assert (result / "empty").is_dir()
    assert list((destination / ".staging").iterdir()) == []


def test_publish_tree_rejects_invalid_metadata_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _source(tmp_path)
    destination = tmp_path / "genomes"
    monkeypatch.setenv("CRISPR_DRAWER_PRESERVE_PUBLICATION_METADATA", "sometimes")

    with pytest.raises(PublicationError, match="must be true or false"):
        publish_tree(source, destination, "genome-1", lambda path: None)

    assert not destination.exists()


@pytest.mark.parametrize("preserve_metadata", ["true", "false"])
def test_copy_corruption_never_becomes_selectable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, preserve_metadata: str
) -> None:
    source = _source(tmp_path)
    destination = tmp_path / "genomes"
    monkeypatch.setenv("CRISPR_DRAWER_PRESERVE_PUBLICATION_METADATA", preserve_metadata)

    if preserve_metadata == "true":
        real_copytree = shutil.copytree

        def corrupting_copytree(src: Path, dst: Path, **kwargs: object) -> Path:
            result = real_copytree(src, dst, **kwargs)
            (result / "manifest.json").write_text("corrupt\n", encoding="utf-8")
            return result

        monkeypatch.setattr(publication.shutil, "copytree", corrupting_copytree)
    else:
        real_content_copy = publication._copy_tree_without_metadata

        def corrupting_content_copy(src: Path, dst: Path) -> None:
            real_content_copy(src, dst)
            (dst / "manifest.json").write_text("corrupt\n", encoding="utf-8")

        monkeypatch.setattr(
            publication, "_copy_tree_without_metadata", corrupting_content_copy
        )

    def validate_copy(path: Path) -> None:
        if (path / "manifest.json").read_text(encoding="utf-8") != "{}\n":
            raise PublicationError("copied staging tree failed validation")

    with pytest.raises(PublicationError, match="failed validation"):
        publish_tree(source, destination, "genome-1", validate_copy)
    assert not (destination / "genome-1").exists()
    assert list((destination / ".staging").iterdir()) == []


def test_concurrent_final_name_has_exactly_one_winner(tmp_path: Path) -> None:
    destination = tmp_path / "genomes"
    sources = (_source(tmp_path, "one"), _source(tmp_path, "two"))
    barrier = threading.Barrier(2)
    outcomes: list[str] = []

    def attempt(source: Path) -> None:
        try:
            publish_tree(source, destination, "same-id", lambda path: barrier.wait(timeout=5))
        except PublicationError:
            outcomes.append("lost")
        else:
            outcomes.append("won")

    threads = [threading.Thread(target=attempt, args=(source,)) for source in sources]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert sorted(outcomes) == ["lost", "won"]
    assert (destination / "same-id" / "manifest.json").is_file()
    assert list((destination / ".staging").iterdir()) == []


def test_cleanup_staging_removes_directories_files_and_symlinks(tmp_path: Path) -> None:
    root = tmp_path / "genomes"
    staging = root / ".staging"
    (staging / "partial").mkdir(parents=True)
    (staging / "partial" / "data").write_text("x")
    (staging / "file").write_text("x")
    (staging / "link").symlink_to(tmp_path / "outside")

    assert cleanup_staging(root) == ("file", "link", "partial")
    assert list(staging.iterdir()) == []


def test_publication_rejects_symlinked_destination_root(tmp_path: Path) -> None:
    source = _source(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    destination = tmp_path / "genomes"
    destination.symlink_to(outside, target_is_directory=True)
    with pytest.raises(PublicationError, match="cannot be a symlink"):
        publish_tree(source, destination, "genome-1", lambda path: None)
