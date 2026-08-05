import json
import subprocess
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from crispr_drawer.errors import InputValidationError, ToolExecutionError
from crispr_drawer.ncbi import (
    NCBI_DATASETS_VERSION,
    NcbiDatasetsClient,
    _extract_genome_package,
    validate_assembly_accession,
)

ACCESSION = "GCF_000005845.2"


def _package(
    path: Path, *, accession: str = ACCESSION, extra: dict[str, bytes] | None = None
) -> None:
    report = {
        "accession": accession,
        "sourceDatabase": "REFSEQ",
        "organism": {"organismName": "Escherichia coli"},
        "assemblyInfo": {"assemblyName": "ASM584v2"},
    }
    root = f"ncbi_dataset/data/{accession}"
    members = {
        "ncbi_dataset/data/assembly_data_report.jsonl": (
            json.dumps(report, separators=(",", ":")) + "\n"
        ).encode(),
        "ncbi_dataset/data/dataset_catalog.json": b"{}\n",
        f"{root}/{accession}_genomic.fna": b">chr1 chromosome\nACGTACGT\n",
        f"{root}/genomic.gff": (
            b"##gff-version 3\nchr1\tRefSeq\tgene\t1\t8\t.\t+\t.\tID=g1\n"
        ),
        "md5sum.txt": b"00000000000000000000000000000000  placeholder\n",
        "README.md": b"provider readme\n",
    }
    members.update(extra or {})
    with ZipFile(path, "w", compression=ZIP_DEFLATED) as archive:
        for name, content in members.items():
            archive.writestr(name, content)


@pytest.mark.parametrize(
    "value",
    ["GCF_000005845", "PRJNA123", "GCF_123.1", "GCF_000005845.2/../x", ""],
)
def test_only_one_versioned_assembly_accession_is_accepted(value: str) -> None:
    with pytest.raises(InputValidationError, match="versioned NCBI assembly"):
        validate_assembly_accession(value)
    assert validate_assembly_accession("gcf_000005845.2") == ACCESSION


def test_client_uses_exact_argv_and_extracts_only_governed_files(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: list[tuple[str, ...]] = []

    def fake_run(
        self: NcbiDatasetsClient, argv: tuple[str, ...], *, cwd: Path | None = None
    ) -> subprocess.CompletedProcess[bytes]:
        del self, cwd
        seen.append(argv)
        if argv[1] == "version":
            return subprocess.CompletedProcess(
                argv,
                0,
                b"datasets version: 18.34.0\nNew version of client (99.0.0) available\n",
                b"",
            )
        package = Path(argv[argv.index("--filename") + 1])
        _package(package)
        return subprocess.CompletedProcess(argv, 0, b"downloaded\n", b"")

    monkeypatch.setattr(NcbiDatasetsClient, "_run", fake_run)
    work = tmp_path / "work"
    work.mkdir()
    fetched = NcbiDatasetsClient(Path("/usr/local/bin/datasets")).fetch(
        ACCESSION, work, 100_000
    )

    assert seen[1] == (
        "/usr/local/bin/datasets",
        "download",
        "genome",
        "accession",
        ACCESSION,
        "--include",
        "genome,gff3",
        "--filename",
        str(work / ".ncbi-download/ncbi_dataset.zip"),
        "--no-progressbar",
    )
    assert fetched.canonical_accession == ACCESSION
    assert fetched.datasets_version == NCBI_DATASETS_VERSION
    assert fetched.fasta_path.read_text().startswith(">chr1")
    assert fetched.gff3_path is not None
    assert fetched.gff3_path.read_text().startswith("##gff-version 3")
    assert fetched.metadata["package_sha256"]
    assert fetched.metadata["organism_name"] == "Escherichia coli"
    assert {item.relative_path for item in fetched.input_files} == {
        "inputs/ncbi/assembly_data_report.jsonl",
        "inputs/ncbi/dataset_catalog.json",
        "inputs/ncbi/genomic.fna",
        "inputs/ncbi/genomic.gff3",
        "inputs/ncbi/md5sum.txt",
    }
    assert not (work / ".ncbi-download").exists()
    assert not (work / "inputs/ncbi/README.md").exists()


def test_archive_traversal_is_rejected_before_any_escape(tmp_path: Path) -> None:
    package = tmp_path / "unsafe.zip"
    _package(package, extra={"../escape": b"bad"})

    with pytest.raises(ToolExecutionError, match="unsafe path"):
        _extract_genome_package(
            package,
            tmp_path / "output",
            ACCESSION,
            100_000,
            package.stat().st_size,
            "0" * 64,
            NCBI_DATASETS_VERSION,
        )
    assert not (tmp_path / "escape").exists()


def test_package_for_a_different_accession_is_rejected(tmp_path: Path) -> None:
    package = tmp_path / "wrong.zip"
    _package(package, accession="GCF_000006765.1")

    with pytest.raises(ToolExecutionError, match="for requested"):
        _extract_genome_package(
            package,
            tmp_path / "output",
            ACCESSION,
            100_000,
            package.stat().st_size,
            "0" * 64,
            NCBI_DATASETS_VERSION,
        )


def test_unexpected_client_version_is_fatal(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(
        self: NcbiDatasetsClient, argv: tuple[str, ...], *, cwd: Path | None = None
    ) -> subprocess.CompletedProcess[bytes]:
        del self, cwd
        return subprocess.CompletedProcess(argv, 0, b"datasets version: 18.28.0\n", b"")

    monkeypatch.setattr(NcbiDatasetsClient, "_run", fake_run)
    with pytest.raises(ToolExecutionError, match="version mismatch"):
        NcbiDatasetsClient(Path("/usr/local/bin/datasets")).version()
