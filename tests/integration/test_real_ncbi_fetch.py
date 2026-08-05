import os
from pathlib import Path

import pytest

from crispr_drawer.bowtie import BowtieIndexBuilder
from crispr_drawer.config import StorageConfig
from crispr_drawer.fasta import GenomeLimits
from crispr_drawer.genomes import GenomeRegistry
from crispr_drawer.ncbi import NcbiDatasetsClient

ACCESSION = "GCF_000005845.2"


@pytest.mark.skipif(
    os.environ.get("CRISPR_DRAWER_RUN_NETWORK_TESTS") != "1",
    reason="explicit Docker network probe only",
)
def test_real_ncbi_accession_and_upload_converge(tmp_path: Path) -> None:
    limits = GenomeLimits(
        max_records=100,
        max_total_bases=10_000_000,
        max_input_bytes=30_000_000,
    )
    chopchop_home = Path(os.environ["CHOPCHOP_HOME"])
    accession_registry = GenomeRegistry(
        StorageConfig(
            tmp_path / "fetch-scratch",
            tmp_path / "fetch-genomes",
            tmp_path / "fetch-results",
        ),
        limits,
        BowtieIndexBuilder(chopchop_home),
        NcbiDatasetsClient(Path(os.environ["NCBI_DATASETS"]), timeout_seconds=300),
    )
    upload_registry = GenomeRegistry(
        StorageConfig(
            tmp_path / "upload-scratch",
            tmp_path / "upload-genomes",
            tmp_path / "upload-results",
        ),
        limits,
        BowtieIndexBuilder(chopchop_home),
    )

    fetched = accession_registry.add_accession(
        ACCESSION,
        genome_id="ncbi-real",
        created_at="2026-08-05T12:00:00Z",
    )
    fetched_manifest = accession_registry.inspect("ncbi-real")
    retained_fasta = fetched / "inputs/ncbi/genomic.fna"
    retained_gff = fetched / "inputs/ncbi/genomic.gff3"
    uploaded = upload_registry.add_upload(
        "upload-real",
        "Upload convergence control",
        retained_fasta,
        retained_gff if retained_gff.exists() else None,
        "2026-08-05T12:00:00Z",
    )
    uploaded_manifest = upload_registry.inspect("upload-real")

    assert fetched_manifest.source.canonical_accession == ACCESSION
    assert fetched_manifest.source.provider == "NCBI Datasets"
    assert fetched_manifest.source.metadata["package_sha256"]
    assert fetched_manifest.tools["ncbi_datasets"] == "18.34.0"
    assert (fetched / "reference/reference.fasta").read_bytes() == (
        uploaded / "reference/reference.fasta"
    ).read_bytes()
    assert fetched_manifest.sequences == uploaded_manifest.sequences
    assert fetched_manifest.capability_flags() == uploaded_manifest.capability_flags()
    assert not any(path.name.endswith(".zip") for path in fetched.rglob("*"))
    assert list(accession_registry.storage.scratch.iterdir()) == []
    assert list(upload_registry.storage.scratch.iterdir()) == []
