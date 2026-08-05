import hashlib
from pathlib import Path

import pytest

from crispr_drawer.errors import InputValidationError
from crispr_drawer.fasta import GenomeLimits, normalize_fasta, write_fai


def test_fasta_normalization_and_fai_are_deterministic(tmp_path: Path) -> None:
    source = tmp_path / "input.fa"
    source.write_text(">chr1 first record\nacgtNN\n>plasmid\ntttt\n", encoding="utf-8")
    normalized = tmp_path / "reference.fasta"

    records = normalize_fasta(source, normalized, GenomeLimits())
    fai = tmp_path / "reference.fasta.fai"
    write_fai(normalized, fai, records)

    assert normalized.read_bytes() == b">chr1 first record\nACGTNN\n>plasmid\nTTTT\n"
    assert [record.id for record in records] == ["chr1", "plasmid"]
    assert records[0].sha256 == hashlib.sha256(b"ACGTNN").hexdigest()
    assert fai.read_text() == "chr1\t6\t19\t6\t7\nplasmid\t4\t35\t4\t5\n"


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (">same\nACGT\n>same\nACGT\n", "duplicate FASTA ID"),
        (">bad id\nACGTZ\n", "non-IUPAC"),
        ("ACGT\n", "before the first header"),
        (">empty\n", "has no sequence"),
    ],
)
def test_fasta_rejects_malformed_inputs(tmp_path: Path, content: str, message: str) -> None:
    source = tmp_path / "input.fa"
    source.write_text(content, encoding="utf-8")
    with pytest.raises(InputValidationError, match=message):
        normalize_fasta(source, tmp_path / "out.fa", GenomeLimits())


def test_fasta_enforces_record_and_total_base_limits(tmp_path: Path) -> None:
    source = tmp_path / "input.fa"
    source.write_text(">a\nAAAA\n>b\nCCCC\n", encoding="utf-8")
    with pytest.raises(InputValidationError, match="maximum of 1 records"):
        normalize_fasta(source, tmp_path / "records.fa", GenomeLimits(max_records=1))
    with pytest.raises(InputValidationError, match="maximum of 7 bases"):
        normalize_fasta(source, tmp_path / "bases.fa", GenomeLimits(max_total_bases=7))


def test_genbank_suffix_is_rejected_even_when_content_looks_like_fasta(tmp_path: Path) -> None:
    source = tmp_path / "input.gbk"
    source.write_text(">chr1\nACGT\n", encoding="utf-8")
    with pytest.raises(InputValidationError, match="GenBank input is unsupported"):
        normalize_fasta(source, tmp_path / "out.fa", GenomeLimits())


def test_genbank_content_is_rejected_when_named_like_fasta(tmp_path: Path) -> None:
    source = tmp_path / "misnamed.fasta"
    source.write_text(
        "LOCUS       TEST 4 bp DNA\nORIGIN\n        1 acgt\n//\n", encoding="utf-8"
    )
    with pytest.raises(InputValidationError, match="GenBank input is unsupported"):
        normalize_fasta(source, tmp_path / "out.fa", GenomeLimits())
