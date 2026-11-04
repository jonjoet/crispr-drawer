"""Recognition motifs, picker membership and complete assembly share one matcher."""

import csv
import hashlib
import io
import json
import zipfile
from dataclasses import replace

import pytest
from Bio.Restriction import BsaI
from Bio.Seq import Seq
from test_guide_selections import make_bundle
from test_picker import controller, immediate

import crispr_drawer.constructs as constructs_module
from crispr_drawer.cli import main
from crispr_drawer.constructs import Scaffold, assemble_constructs
from crispr_drawer.errors import InputValidationError
from crispr_drawer.guide_results import load_guide_result
from crispr_drawer.picker import PickerController, guide_rows, matching_guide_ids
from crispr_drawer.picker_io import construct_download, construct_screening_summary
from crispr_drawer.restriction import (
    MAX_RESTRICTION_HITS,
    enzyme_names,
    restriction_hits,
    validate_enzymes,
)
from crispr_drawer.selection_exports import import_selection_table, selection_table, table_bytes
from crispr_drawer.selections import GuideSelection, SelectionStore


@pytest.mark.parametrize(
    "sequence,enzyme,expected",
    [
        ("GAATTC", "EcoRI", [(0, 6, "+", "definite")]),
        ("GGTCTC", "BsaI", [(0, 6, "+", "definite")]),
        ("GAGACC", "BsaI", [(0, 6, "-", "definite")]),
        ("AAGAGACC", "BsaI", [(2, 8, "-", "definite")]),
        ("GCGCGC", "HhaI", [(0, 4, "+", "definite"), (2, 6, "+", "definite")]),
        ("GACTC", "HinfI", [(0, 5, "+", "definite")]),
        ("GANTC", "HinfI", [(0, 5, "+", "definite")]),
        ("GANTN", "HinfI", [(0, 5, "+", "possible")]),
        ("GANTG", "HinfI", []),
        ("NAATTC", "EcoRI", [(0, 6, "+", "possible")]),
        ("ATTCGA", "EcoRI", []),  # No circular wrap or partial motifs.
        ("GGTCT", "BsaI", []),
    ],
)
def test_recognition_sites(sequence, enzyme, expected):
    hits = restriction_hits(sequence, (enzyme,))
    assert [(h.start, h.end, h.strand, h.certainty) for h in hits] == expected
    assert all(h.matched_sequence == sequence[h.start : h.end] for h in hits)


def test_catalogue_alternatives_and_validation():
    assert len(enzyme_names()) > 1000
    assert validate_enzymes(("EcoRI", "BsaI", "EcoRI")) == ("BsaI", "EcoRI")
    for name in enzyme_names():
        restriction_hits("A", (name,))  # Every catalogue motif is supported.
    assert len(restriction_hits("NNNNNNN", ("HpyUM037X",), max_hits=2)) == 2
    with pytest.raises(InputValidationError, match="unknown restriction enzyme: made-up"):
        restriction_hits("ACGT", ("made-up",))
    with pytest.raises(InputValidationError, match="IUPAC"):
        restriction_hits("ACT!", ("EcoRI",))
    assert restriction_hits("ACGT", ()) == ()


def test_type_iis_screening_uses_recognition_rather_than_cut_positions():
    # Bio.Restriction.search omits this site because its cut is outside the short DNA.
    assert BsaI.search(Seq("GGTCTC"), linear=True) == []
    assert len(restriction_hits("GGTCTC", ("BsaI",))) == 1


@pytest.mark.parametrize("over", [False, True])
def test_matcher_default_hit_limit_exact_boundary_and_one_past(over):
    sequence = "GC" * (MAX_RESTRICTION_HITS + 1 + int(over))
    if over:
        with pytest.raises(InputValidationError, match="100,000.*fewer enzymes or a smaller input"):
            restriction_hits(sequence, ("HhaI",))
    else:
        assert len(restriction_hits(sequence, ("HhaI",))) == MAX_RESTRICTION_HITS


def test_zero_hit_budget_allows_no_matches_but_rejects_next_unique_hit():
    assert restriction_hits("AAAA", ("EcoRI",), max_hits=0) == ()
    with pytest.raises(InputValidationError, match="hit budget"):
        restriction_hits("GAATTC", ("EcoRI",), max_hits=0)
    with pytest.raises(InputValidationError, match="hit budget"):
        restriction_hits("NNNNNNN", ("HpyUM037X",), max_hits=1)


@pytest.mark.parametrize("budget", [-1, MAX_RESTRICTION_HITS + 1, True])
def test_invalid_matcher_budget_is_rejected(budget):
    with pytest.raises(InputValidationError, match="hit budget must be between"):
        restriction_hits("AAAA", ("EcoRI",), max_hits=budget)


async def test_equal_canonical_enzyme_choice_keeps_generation_and_selection(tmp_path):
    c, _ = controller(tmp_path)
    await c.open_result("example", "chosen", 1)
    assert await c.save()
    assert c.screen_with(c.context(), ("MboI", "EcoRI"))
    before = (c.context(), c.selection, c.dirty, dict(c.tab))
    assert not c.screen_with(c.context(), ("MboI", "EcoRI", "MboI"))
    assert (c.context(), c.selection, c.dirty, dict(c.tab)) == before


async def test_picker_flags_exclude_pam_and_removal_is_explicit_across_targets(tmp_path):
    c, _ = controller(tmp_path)
    await c.open_result("example", "chosen", 2)
    c.set_selected(c.context(), "alpha/2", True)
    c.set_selected(c.context(), "alpha/1", True)
    c.choose_target("beta")
    c.set_selected(c.context(), "beta/2", True)
    assert await c.save()
    before = c.selection
    stale = c.context()
    assert c.screen_with(stale, ("MseI",))
    assert c.selection == before and not c.dirty
    rows = guide_rows(c.result, "alpha", c.selection.guide_ids, c.restriction_enzymes)
    assert not any(r["restriction_sites"] for r in rows)
    assert restriction_hits(c.result.guides[0].row.sequence, ("MseI",))  # PAM junction only.
    assert c.screen_with(c.context(), ("MboI",))
    ids = matching_guide_ids(c.result, c.restriction_enzymes, c.selection.guide_ids)
    assert set(ids) == {"alpha/2", "beta/2"}
    assert any(
        r["restriction_sites"]
        for r in guide_rows(c.result, "alpha", c.selection.guide_ids, c.restriction_enzymes)
    )
    assert c.selection == before and not c.dirty
    assert not c.remove_matching(stale, ids)
    c.busy = True
    assert not c.remove_matching(c.context(), ids)
    assert not c.screen_with(c.context(), ())
    c.busy = False
    assert c.remove_matching(c.context(), ids)
    assert c.selection.guide_ids == ("alpha/1",) and c.dirty
    assert c.store.load(before.selection_id).selection.guide_ids == before.guide_ids
    successor = PickerController(c.tab, c.store, immediate)
    assert successor.restriction_enzymes == ("MboI",)
    assert not c.remove_matching(c.context(), ids)


def assembly_fixture(tmp_path):
    storage, bundle = make_bundle(tmp_path)
    result = load_guide_result(bundle)
    loaded = SelectionStore(storage).save(GuideSelection.create(result, "one", 1, ("alpha/2",)))
    table = selection_table(loaded)
    # A complete BsaI motif exists only across the scaffold/spacer boundary.
    scaffold = Scaffold("junction", "0" * 64, (("left", "GGTCTCNAAGGT"),), trailing_slot=True)
    rows = tuple(dict(row, spacer_sequence="CTC" + "A" * 18) for row in table.rows)
    return storage, replace(table, rows=rows), scaffold


@pytest.mark.parametrize("budget", [3, 4])
def test_assembly_hit_budget_counts_constructs_and_spacers_together(tmp_path, monkeypatch, budget):
    storage, table, _ = assembly_fixture(tmp_path)
    rows = tuple(dict(row, spacer_sequence="GATC" + "A" * 17) for row in table.rows)
    table = replace(table, rows=rows)
    scaffolds = tuple(
        Scaffold(name, "0" * 64, (("body", "A"),), trailing_slot=True) for name in ("one", "two")
    )
    monkeypatch.setattr(constructs_module, "MAX_RESTRICTION_HITS", budget)
    destination = tmp_path / "bounded"
    if budget == 3:
        with pytest.raises(InputValidationError, match="fewer enzymes or a smaller input"):
            assemble_constructs(
                table, scaffolds, destination, storage, restriction_enzymes=("MboI",)
            )
        assert not destination.exists()
    else:
        output = assemble_constructs(
            table, scaffolds, destination, storage, restriction_enzymes=("MboI",)
        )
        sites = list(
            csv.DictReader(
                (output / "restriction-sites.tsv").read_text().splitlines(), delimiter="\t"
            )
        )
        assert len(sites) == 4
        assert [s["sequence_kind"] for s in sites] == ["construct", "spacer"] * 2
        summary = json.loads((output / "provenance.json").read_text())["restriction_screening"]
        assert "2 spacer hits across constructs" in summary["summary"]


def test_assembly_exhausted_budget_allows_following_sequences_without_hits(tmp_path, monkeypatch):
    storage, table, scaffold = assembly_fixture(tmp_path)
    monkeypatch.setattr(constructs_module, "MAX_RESTRICTION_HITS", 2)
    output = assemble_constructs(
        table, (scaffold,), tmp_path / "exact", storage, restriction_enzymes=("BsaI",)
    )
    assert len((output / "restriction-sites.tsv").read_text().splitlines()) == 3
    with pytest.raises(InputValidationError, match="hit budget"):
        assemble_constructs(
            table,
            (scaffold, replace(scaffold, scaffold_id="two")),
            tmp_path / "overflow",
            storage,
            restriction_enzymes=("BsaI",),
        )
    assert not (tmp_path / "overflow").exists()


def test_assembly_reports_full_junctions_scaffold_ambiguity_and_default_compatibility(tmp_path):
    storage, table, scaffold = assembly_fixture(tmp_path)
    plain = assemble_constructs(table, (scaffold,), tmp_path / "plain", storage)
    screened = assemble_constructs(
        table, (scaffold,), tmp_path / "screened", storage, restriction_enzymes=("BsaI", "EcoRI")
    )
    assert {p.name for p in plain.iterdir()} == {
        "constructs.csv",
        "constructs.fasta",
        "provenance.json",
    }
    assert "restriction_screening" not in json.loads((plain / "provenance.json").read_text())
    for name in ("constructs.csv", "constructs.fasta"):
        assert (plain / name).read_bytes() == (screened / name).read_bytes()
    sites = list(
        csv.DictReader(
            io.StringIO((screened / "restriction-sites.tsv").read_text()), delimiter="\t"
        )
    )
    assert [(s["start_0"], s["end_0"], s["certainty"]) for s in sites] == [
        ("0", "6", "definite"),
        ("9", "15", "definite"),
    ]
    assert all(
        s["construct_id"] == "construct-000001"
        and s["target_id"] == "alpha"
        and s["scaffold_id"] == "junction"
        for s in sites
    )
    assert all(s["sequence_kind"] == "construct" for s in sites)
    ambiguous = Scaffold("ambiguous", "0" * 64, (("left", "NAATTC"),), trailing_slot=True)
    workspace = tmp_path / "archive"
    workspace.mkdir()
    archive = construct_download(table, (ambiguous,), workspace, storage, ("EcoRI",))
    with zipfile.ZipFile(archive) as source:
        assert "restriction-sites.tsv" in source.namelist()
        report = source.read("restriction-sites.tsv")
        assert b"possible" in report
        provenance = json.loads(source.read("provenance.json"))
        assert provenance["outputs"]["restriction-sites.tsv"] == hashlib.sha256(report).hexdigest()
        screening = provenance["restriction_screening"]
        assert screening["biopython_version"] == "1.86"
        assert screening["enzymes"] == [{"name": "EcoRI", "recognition_motif": "GAATTC"}]
        assert "possible" in screening["ambiguity"]
    assert "1/1 constructs flagged" in construct_screening_summary(archive)
    assert "All constructs retained" in construct_screening_summary(archive)


@pytest.mark.parametrize("layout", ["long", "wide"])
def test_imported_assembly_reports_are_deterministic_and_cli_exposes_screening(
    tmp_path, monkeypatch, layout
):
    storage, table, scaffold = assembly_fixture(tmp_path)
    path = tmp_path / f"{layout}.tsv"
    path.write_bytes(table_bytes(table, layout))
    imported = import_selection_table(path)
    saved = assemble_constructs(
        table, (scaffold,), tmp_path / "saved", storage, restriction_enzymes=("BsaI",)
    )
    external = assemble_constructs(
        imported, (scaffold,), tmp_path / "imported", storage, restriction_enzymes=("BsaI", "BsaI")
    )
    assert (saved / "restriction-sites.tsv").read_bytes() == (
        external / "restriction-sites.tsv"
    ).read_bytes()
    assert (
        json.loads((external / "provenance.json").read_text())["input_kind"]
        == "imported_selection_table"
    )
    for name in ("scratch", "genomes", "results", "selections"):
        monkeypatch.setenv("CRISPR_DRAWER_" + name.upper(), str(getattr(storage, name)))
    fasta = tmp_path / "scaffold.fasta"
    fasta.write_text(">left\nGGTCTCNAAGGT\n")
    args = [
        "guides",
        "assemble",
        "--selection-table",
        str(path),
        "--scaffold",
        f"one={fasta}",
        "--trailing-slot",
        "one",
        "--restriction-enzyme",
        "BsaI",
        "--output-dir",
        str(tmp_path / "cli"),
    ]
    assert main(args) == 0
    assert (tmp_path / "cli" / "restriction-sites.tsv").exists()
    args[args.index("BsaI")] = "unknown"
    assert main(args) == 2
