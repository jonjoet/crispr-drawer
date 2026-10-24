import os
import subprocess
from pathlib import Path

from crispr_drawer.ncbi import NCBI_DATASETS_VERSION


def test_container_runs_as_non_root() -> None:
    assert os.geteuid() == 10001
    assert os.getegid() == 10001


def test_runtime_storage_roots_exist() -> None:
    for root in (Path("/scratch"), Path("/genomes"), Path("/results"), Path("/selections")):
        assert root.is_dir()


def test_unused_selection_default_is_lazy_in_three_root_runtime() -> None:
    environment = dict(os.environ)
    environment.update(
        CRISPR_DRAWER_SCRATCH="/selections/scratch",
        CRISPR_DRAWER_GENOMES="/selections/genomes",
        CRISPR_DRAWER_RESULTS="/selections/results",
    )
    result = subprocess.run(
        [
            "python3",
            "-c",
            (
                "from crispr_drawer.config import StorageConfig, ConfigurationError\n"
                "config = StorageConfig.from_environment()\n"
                "assert config.selections is None\n"
                "try:\n"
                "    config.selection_root()\n"
                "except ConfigurationError:\n"
                "    print('unused default accepted; overlapping selection operation rejected')\n"
                "else:\n"
                "    raise AssertionError('overlap accepted')\n"
            ),
        ],
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )
    assert "overlapping selection operation rejected" in result.stdout


def test_pinned_ncbi_datasets_client_is_in_the_runtime() -> None:
    result = subprocess.run(
        [os.environ["NCBI_DATASETS"], "version"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert NCBI_DATASETS_VERSION in result.stdout


def test_pinned_minimap2_is_in_the_runtime() -> None:
    result = subprocess.run(
        [os.environ["MINIMAP2"], "--version"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert result.stdout.strip() == "2.30-r1287"


def test_installed_interfaces_and_assets_outside_app_workdir() -> None:
    result = subprocess.run(
        [
            "python3",
            "-c",
            (
                "from importlib import metadata, resources, util; "
                "from crispr_drawer import web_app, picker_app; "
                "assert util.find_spec('streamlit') is None; "
                "names = {d.metadata['Name'].lower() for d in metadata.distributions()}; "
                "assert 'streamlit' not in names; "
                "assert resources.files('crispr_drawer').joinpath('picker_track.js').is_file(); "
                "assert callable(web_app.main) and callable(picker_app.main); "
                "print('installed interfaces and assets')"
            ),
        ],
        cwd="/",
        check=True,
        capture_output=True,
        text=True,
    )
    assert result.stdout.strip() == "installed interfaces and assets"
