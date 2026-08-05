from pathlib import Path

import pytest

from crispr_drawer.errors import InputValidationError
from crispr_drawer.gff import validate_gff3
from crispr_drawer.models import SequenceRecord

SEQUENCES = (SequenceRecord("chr1", "", 100, "0" * 64),)


def test_plain_gff3_with_matching_sequence_is_accepted(tmp_path: Path) -> None:
    path = tmp_path / "annotation.gff3"
    path.write_text(
        "##gff-version 3\nchr1\ttest\tgene\t1\t100\t.\t+\t.\tID=gene1\n",
        encoding="utf-8",
    )
    assert validate_gff3(path, SEQUENCES, 10_000) == 1


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("##gff-version 3\nother\tt\tgene\t1\t2\t.\t+\t.\tID=x\n", "absent"),
        ("##gff-version 3\nchr1\tt\tgene\t0\t2\t.\t+\t.\tID=x\n", "outside"),
        ("##gff-version 3\n##FASTA\n", "embedded FASTA"),
        ("chr1\tt\tgene\t1\t2\t.\t+\t.\tID=x\n", "gff-version"),
    ],
)
def test_gff3_rejects_ambiguous_or_unsupported_content(
    tmp_path: Path, content: str, message: str
) -> None:
    path = tmp_path / "annotation.gff3"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(InputValidationError, match=message):
        validate_gff3(path, SEQUENCES, 10_000)


def test_genbank_annotation_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "annotation.gb"
    path.write_text("##gff-version 3\n", encoding="utf-8")
    with pytest.raises(InputValidationError, match="GenBank input is unsupported"):
        validate_gff3(path, SEQUENCES, 10_000)


def test_genbank_annotation_content_is_rejected_when_misnamed(tmp_path: Path) -> None:
    path = tmp_path / "misnamed.gff3"
    path.write_text("LOCUS       TEST 4 bp DNA\nORIGIN\n        1 acgt\n//\n")
    with pytest.raises(InputValidationError, match="GenBank input is unsupported"):
        validate_gff3(path, SEQUENCES, 10_000)
