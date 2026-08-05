import os
from pathlib import Path


def test_container_runs_as_non_root() -> None:
    assert os.geteuid() == 10001
    assert os.getegid() == 10001


def test_runtime_storage_roots_exist() -> None:
    for root in (Path("/scratch"), Path("/genomes"), Path("/results")):
        assert root.is_dir()
