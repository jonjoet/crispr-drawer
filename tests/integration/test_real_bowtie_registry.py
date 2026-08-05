import os
from pathlib import Path

from crispr_drawer.bowtie import BowtieIndexBuilder
from crispr_drawer.config import StorageConfig
from crispr_drawer.fasta import GenomeLimits
from crispr_drawer.genomes import GenomeRegistry


def test_real_bowtie_build_publishes_six_checksum_bound_indexes(tmp_path: Path) -> None:
    fasta = tmp_path / "bacterium.fa"
    fasta.write_text(">chromosome\n" + "ACGT" * 250 + "\n", encoding="utf-8")
    registry = GenomeRegistry(
        StorageConfig(tmp_path / "scratch", tmp_path / "genomes", tmp_path / "results"),
        GenomeLimits(max_records=10, max_total_bases=10_000, max_input_bytes=20_000),
        BowtieIndexBuilder(Path(os.environ["CHOPCHOP_HOME"])),
    )

    published = registry.add_upload(
        "real-bowtie", "Real Bowtie fixture", fasta, created_at="2026-08-05T12:00:00Z"
    )
    manifest = registry.inspect("real-bowtie")

    indexes = [record for record in manifest.artifacts if record.role == "bowtie_index"]
    assert len(indexes) == 6
    assert all((published / record.path).stat().st_size > 0 for record in indexes)
    assert manifest.tools["bowtie_build"].startswith("bowtie-build-s version")
