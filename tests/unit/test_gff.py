from dataclasses import replace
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


@pytest.mark.parametrize("from_bytes", [False, True])
@pytest.mark.parametrize("landmark_first", [False, True])
def test_circular_landmark_allows_origin_crossing(tmp_path, from_bytes, landmark_first):
    path = tmp_path / "circular.gff3"
    region = "chr1\tRefSeq\tregion\t1\t100\t.\t+\t.\tID=chr1;Is_circular=true\n"
    gene = "chr1\tRefSeq\tgene\t90\t118\t.\t-\t.\tID=wrapped\n"
    data = ("##gff-version 3\n" + (region + gene if landmark_first else gene + region)).encode()
    path.write_bytes(data)
    assert validate_gff3(path, SEQUENCES, 10_000, data=data if from_bytes else None) == 2


def test_explicit_sequence_topology_allows_origin_crossing(tmp_path):
    path = tmp_path / "circular.gff3"
    path.write_text("##gff-version 3\nchr1\tt\tgene\t90\t118\t.\t+\t.\tID=x\n")
    assert validate_gff3(path, (replace(SEQUENCES[0], circular=True),), 10_000) == 1
    with pytest.raises(InputValidationError, match="explicitly circular"):
        validate_gff3(path, SEQUENCES, 10_000)


@pytest.mark.parametrize("start,end", [(0, 18), (101, 118), (90, 89), (90, 190)])
def test_circularity_does_not_allow_invalid_or_multiple_lap_coordinates(tmp_path, start, end):
    path = tmp_path / "bad.gff3"
    path.write_text(
        "##gff-version 3\nchr1\tt\tregion\t1\t100\t.\t+\t.\tIs_circular=true\n"
        f"chr1\tt\tgene\t{start}\t{end}\t.\t+\t.\tID=x\n"
    )
    with pytest.raises(InputValidationError, match="outside"):
        validate_gff3(path, SEQUENCES, 10_000)


@pytest.mark.parametrize("attributes", ["Is_circular=false", "Note=Is_circular=true"])
def test_only_explicit_circular_landmark_allows_wrapping(tmp_path, attributes):
    path = tmp_path / "bad.gff3"
    path.write_text(
        f"##gff-version 3\nchr1\tt\tregion\t1\t100\t.\t+\t.\t{attributes}\n"
        "chr1\tt\tgene\t90\t118\t.\t+\t.\tIs_circular=true\n"
    )
    with pytest.raises(InputValidationError, match="explicitly circular"):
        validate_gff3(path, SEQUENCES, 10_000)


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
