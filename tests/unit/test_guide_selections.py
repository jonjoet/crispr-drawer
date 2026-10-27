"""Contract tests use sealed synthetic bundles and hand-computed guide/scaffold examples."""

import csv
import fcntl
import io
import json
import multiprocessing
import os
import subprocess
import sys
from contextlib import suppress
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from test_guide_exports import _genome

import crispr_drawer.selections as selections_module
from crispr_drawer.cli import main
from crispr_drawer.config import ConfigurationError, StorageConfig
from crispr_drawer.constructs import assemble_constructs, read_scaffold
from crispr_drawer.errors import (
    CrisprDrawerError,
    InputValidationError,
    ManifestValidationError,
    PublicationError,
)
from crispr_drawer.files import artifact_record, sha256_file
from crispr_drawer.guide_exports import (
    _build_bundle,
    _write_deterministic_zip,
    _write_target_reference,
)
from crispr_drawer.guide_results import (
    guide_geometry,
    load_guide_result,
    read_tsv,
    reverse_complement,
)
from crispr_drawer.guides import (
    GuideParameters,
    GuideRow,
    GuideRun,
    TargetGuideResult,
    TargetRecord,
    _combined_table_bytes,
    table_fields,
)
from crispr_drawer.selection_exports import (
    LONG_FIELDS,
    export_selection,
    import_selection_table,
    selection_table,
    table_bytes,
)
from crispr_drawer.selections import GuideSelection, SelectionStore
from crispr_drawer.serialization import canonical_json_bytes, stable_tsv_bytes

SPACERS = (
    "ACGTCAGATCGTACGATCAGT",
    "GACTACGTCAGATGCATCGAT",
    "CGATGACTAGCTACGTAGTCA",
    "TACGATCGTAGCTAGCATGAC",
    "AGCATCGTAGATCGTACGATC",
)


def make_bundle(tmp_path: Path, enzyme: str = "cpf1") -> tuple[StorageConfig, Path]:
    parameters = GuideParameters.defaults(enzyme)
    storage = StorageConfig(
        tmp_path / "scratch", tmp_path / "genomes", tmp_path / "results", tmp_path / "selections"
    )
    raw_root = tmp_path / "raw"
    records = []
    targets = []
    all_rows = []
    for target_id in ("alpha", "beta", "failed"):
        raw = raw_root / target_id
        raw.mkdir(parents=True)
        (raw / "stderr.log").write_text("engine information\n")
        rows = []
        pieces = []
        if target_id != "failed":
            for index, spacer in enumerate(SPACERS):
                spacer = spacer[: parameters.guide_length]
                sequence = "TTTA" + spacer if enzyme == "cpf1" else spacer + "AGG"
                strand = "+" if index % 2 == 0 else "-"
                start = sum(len(piece) for piece in pieces)
                pieces.extend(
                    (sequence if strand == "+" else reverse_complement(sequence), "N" * 10)
                )
                rows.append(
                    GuideRow(
                        target_id,
                        (2, 1, 4, 3, 5)[index],
                        sequence,
                        f"{target_id}:{start + 1}",
                        start,
                        start + len(sequence),
                        strand,
                        47.0,
                        "0",
                        (None, 0.0, 12.34, -0.5, 0.5)[index],
                        "0",
                        "1",
                        "2",
                        ">=300",
                    )
                )
        else:
            pieces = ["G" * 100]
        records.append(TargetRecord(target_id, "example", "".join(pieces)))
        targets.append(
            TargetGuideResult(
                target_id,
                "succeeded" if rows else "failed",
                tuple(rows),
                None if rows else "No target sites",
                None,
                None,
                raw,
            )
        )
        all_rows.extend(rows)
    source = tmp_path / "submitted.fasta"
    sequence_records = _write_target_reference(source, records)
    combined = tmp_path / "combined.tsv"
    combined.write_bytes(_combined_table_bytes(all_rows, parameters))
    run = GuideRun(tmp_path, tuple(all_rows), tuple(targets), combined, tmp_path / "unused.json")
    bundle = storage.results / "example"
    bundle.parent.mkdir()
    _build_bundle(
        bundle=bundle,
        result_id="example",
        created_at="2026-10-23T00:00:00Z",
        source_targets=source,
        source_target_bytes=source.read_bytes(),
        prepared_targets=source,
        sequence_records=sequence_records,
        aliases={},
        annotation_path=None,
        annotation_bytes=None,
        annotation_features=0,
        genome=_genome(tmp_path),
        parameters=parameters,
        run=run,
    )
    return storage, bundle


def reseal(bundle: Path, metadata: dict | None = None) -> None:
    metadata = metadata or json.loads((bundle / "run_metadata.json").read_bytes())
    metadata["artifacts"] = [
        artifact_record(bundle, record["path"], record["role"]).to_json()
        for record in metadata["artifacts"]
    ]
    (bundle / "run_metadata.json").write_bytes(canonical_json_bytes(metadata))
    _write_deterministic_zip(bundle, "example")


@pytest.fixture
def source(tmp_path: Path):
    storage, bundle = make_bundle(tmp_path)
    return storage, load_guide_result(bundle)


@pytest.mark.parametrize(
    "enzyme,pam,spacer,strand,pam_interval,spacer_interval",
    [
        ("cpf1", "TTTA", SPACERS[0], "+", (7, 11), (11, 32)),
        ("cpf1", "TTTA", SPACERS[0], "-", (28, 32), (7, 28)),
        ("cas9", "AGG", SPACERS[0][:20], "+", (27, 30), (7, 27)),
        ("cas9", "AGG", SPACERS[0][:20], "-", (7, 10), (10, 30)),
    ],
)
def test_geometry_hand_computed(enzyme, pam, spacer, strand, pam_interval, spacer_interval):
    sequence = pam + spacer if enzyme == "cpf1" else spacer + pam
    target = "N" * 7 + (sequence if strand == "+" else reverse_complement(sequence))
    geometry = guide_geometry(
        sequence, 7, len(target), strand, GuideParameters.defaults(enzyme), target
    )
    assert geometry.pam_interval == pam_interval
    assert geometry.spacer_interval == spacer_interval
    assert geometry.pam_sequence == pam
    assert geometry.spacer_sequence == spacer
    assert geometry.cut_positions is None
    assert "do not define cleavage" in geometry.cut_unavailable_reason


@pytest.mark.parametrize("enzyme", ["cpf1", "cas9"])
def test_reader_preserves_order_scores_failures_and_boundary(tmp_path, enzyme):
    _, bundle = make_bundle(tmp_path, enzyme)
    result = load_guide_result(bundle)
    assert [g.guide_id for g in result.guides[:4]] == ["alpha/2", "alpha/1", "alpha/4", "alpha/3"]
    assert [g.fields[result.parameters.score_label] for g in result.guides[:4]] == [
        "NA",
        "0.00",
        "12.34",
        "-0.50",
    ]
    assert result.guides[0].row.score is None and result.guides[1].row.score == 0
    assert result.guides[0].row.start == 0
    assert result.targets[-1].status == "failed"
    assert result.targets[-1].error == "No target sites"
    assert result.targets[0].status == "succeeded"
    assert result.warnings[0]["category"] == "engine_warning"
    assert result.guides[0].fields["off_targets_mm3"] == ">=300"
    assert "target_sequence" not in result.fieldnames
    for index, guide in enumerate(result.guides[:5]):
        assert guide.fields["spacer_sequence"] == SPACERS[index][:result.parameters.guide_length]
        assert guide.fields["pam_sequence"] == ("TTTA" if enzyme == "cpf1" else "AGG")


@pytest.mark.parametrize("enzyme", ["cpf1", "cas9"])
def test_reader_still_opens_legacy_combined_sequences(tmp_path, enzyme):
    _, bundle = make_bundle(tmp_path, enzyme)
    current = load_guide_result(bundle)
    rows = [dict(g.fields, target_sequence=g.row.sequence) for g in current.guides]
    for row in rows:
        del row["spacer_sequence"], row["pam_sequence"]
    fields = table_fields(current.parameters.score_label, legacy=True)
    (bundle / "guides.tsv").write_bytes(stable_tsv_bytes(fields, rows))
    reseal(bundle)
    legacy = load_guide_result(bundle)
    assert legacy.fieldnames == fields
    assert [g.row for g in legacy.guides] == [g.row for g in current.guides]
    assert [g.geometry for g in legacy.guides] == [g.geometry for g in current.guides]


def test_reader_rejects_moved_pam_boundary_even_with_same_combined_sequence(tmp_path):
    _, bundle = make_bundle(tmp_path)
    fields, rows = read_tsv((bundle / "guides.tsv").read_bytes())
    rows[0]["spacer_sequence"] = rows[0]["pam_sequence"][-1] + rows[0]["spacer_sequence"]
    rows[0]["pam_sequence"] = rows[0]["pam_sequence"][:-1]
    (bundle / "guides.tsv").write_bytes(stable_tsv_bytes(fields, rows))
    reseal(bundle)
    with pytest.raises(ManifestValidationError, match="spacer/PAM lengths"):
        load_guide_result(bundle)


@pytest.mark.parametrize(
    "change",
    [
        "duplicate",
        "zero-rank",
        "unknown-target",
        "bounds",
        "strand",
        "pam",
        "sequence",
        "score",
        "nan",
        "short-row",
        "extra-column",
        "unknown-profile",
        "score-label",
        "count",
        "hash",
        "checksum",
        "inventory",
    ],
)
def test_reader_rejects_malformed_results(tmp_path, change):
    _, bundle = make_bundle(tmp_path)
    metadata = json.loads((bundle / "run_metadata.json").read_bytes())
    fields, *lines = (bundle / "guides.tsv").read_text().splitlines()
    rows = [line.split("\t") for line in lines]
    names = fields.split("\t")
    if change == "duplicate":
        rows[1][1] = rows[0][1]
    elif change == "zero-rank":
        rows[0][1] = "0"
    elif change == "unknown-target":
        rows[0][0] = "absent"
    elif change == "bounds":
        rows[0][names.index("target_start_0")] = "10000"
        rows[0][names.index("target_end_0")] = "10025"
        rows[0][names.index("target_location")] = "alpha:10001"
    elif change == "strand":
        rows[0][names.index("strand")] = "."
    elif change in {"pam", "sequence"}:
        field = "pam_sequence" if change == "pam" else "spacer_sequence"
        rows[0][names.index(field)] = "CCCC" if change == "pam" else "A" * 21
    elif change in {"score", "nan"}:
        rows[0][names.index(metadata["score"]["label"])] = (
            "nan" if change == "nan" else "garbage"
        )
    elif change == "short-row":
        rows[0].pop()
    elif change == "extra-column":
        names.append("extra")
        rows = [row + ["extra"] for row in rows]
    elif change == "unknown-profile":
        metadata["parameters"]["enzyme"] = "unknown"
    elif change == "score-label":
        metadata["score"]["label"] = "wrong"
    elif change == "count":
        metadata["targets"][0]["guide_count"] += 1
    elif change == "hash":
        metadata["targets"][0]["sequence_sha256"] = "a" * 64
    elif change == "inventory":
        (bundle / "unexpected").write_text("extra")
    (bundle / "guides.tsv").write_text(
        "\t".join(names) + "\n" + "\n".join("\t".join(row) for row in rows) + "\n"
    )
    if change != "checksum":
        reseal(bundle, metadata)
    else:
        (bundle / "guides.tsv").write_text("corrupt\n")
    if change == "inventory":
        # Full inventory audits are explicit/publication checks, not normal picker reads.
        from crispr_drawer.guide_exports import validate_guide_result_tree

        with pytest.raises(ManifestValidationError):
            validate_guide_result_tree(bundle)
        assert load_guide_result(bundle).guides
        return
    with pytest.raises((InputValidationError, ManifestValidationError)):
        load_guide_result(bundle)


def test_reader_alias_and_successful_zero_target(source):
    _, result = source
    bundle = result.directory
    metadata = json.loads((bundle / "run_metadata.json").read_bytes())
    metadata["targets"][0]["original_fasta_id"] = "original"
    metadata["aliases"] = [{"target_id": "alpha", "original_fasta_id": "original"}]
    metadata["targets"][2].update(status="succeeded", error=None)
    reseal(bundle, metadata)
    result = load_guide_result(bundle)
    assert result.targets[0].original_fasta_id == "original"
    assert result.targets[2].status == "succeeded" and result.targets[2].guide_count == 0


def test_selection_independent_caps_and_no_mutation(source):
    _, result = source
    selection = GuideSelection.create(result, "manual", 3)
    for guide_id in ("alpha/3", "alpha/1", "alpha/2", "beta/3", "beta/1", "beta/2"):
        selection = selection.add(result, guide_id)
    assert len(selection.guide_ids) == 6
    assert selection.add(result, "alpha/1") is selection
    for candidate in ("alpha/4", "beta/4", "unknown/1"):
        with pytest.raises(InputValidationError):
            selection.add(result, candidate)
        assert len(selection.guide_ids) == 6
    with pytest.raises(InputValidationError):
        selection.with_cap(result, 2)
    assert selection.remove(result, "alpha/1").add(result, "alpha/4")
    with pytest.raises(InputValidationError):
        GuideSelection.create(result, "manual", True)


def test_selection_store_empty_stale_invalid_and_write_failure(source, monkeypatch):
    storage, result = source
    store = SelectionStore(storage)
    loaded = store.save(GuideSelection.create(result, "empty", 2))
    path = storage.selections / f"{loaded.selection.selection_id}.json"
    assert store.load(loaded.selection.selection_id).selection.guide_ids == ()
    inode = (storage.selections / ".selections.lock").stat().st_ino
    edited = loaded.selection.add(result, "alpha/1")
    updated = store.save(edited, expected_sha256=loaded.record_sha256)
    assert (storage.selections / ".selections.lock").stat().st_ino == inode
    assert updated.selection.created_at == loaded.selection.created_at
    with pytest.raises(PublicationError, match="changed"):
        store.save(edited, expected_sha256=loaded.record_sha256)
    before = path.read_bytes()
    monkeypatch.setattr(
        selections_module.os, "replace", lambda *args: (_ for _ in ()).throw(OSError("full"))
    )
    with pytest.raises(PublicationError):
        store.save(updated.selection, expected_sha256=updated.record_sha256)
    assert path.read_bytes() == before


def test_selection_save_rejects_backward_clock_without_replacing_record(
    source, tmp_path, monkeypatch
):
    storage, result = source
    store = SelectionStore(storage)
    loaded = store.save(GuideSelection.create(result, "Clock regression", 2, ("alpha/2",)))
    path = storage.selections / f"{loaded.selection.selection_id}.json"
    before = path.read_bytes()
    (tmp_path / "record-before.json").write_bytes(before)
    created = datetime.fromisoformat(loaded.selection.created_at)

    class EarlierClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return created - timedelta(seconds=5)

    failure = None
    with monkeypatch.context() as patch:
        patch.setattr(selections_module, "datetime", EarlierClock)
        try:
            store.save(
                loaded.selection.add(result, "alpha/1"), expected_sha256=loaded.record_sha256
            )
        except CrisprDrawerError as error:
            failure = error
    after = path.read_bytes()
    (tmp_path / "record-after.json").write_bytes(after)
    reopened = None
    with suppress(CrisprDrawerError):
        reopened = store.load(loaded.selection.selection_id)
    (tmp_path / "clock-observations.json").write_text(
        json.dumps(
            {
                "error": type(failure).__name__ if failure else None,
                "message": str(failure) if failure else None,
                "record_bytes_preserved": before == after,
                "reopened": reopened is not None,
            },
            indent=2,
        )
        + "\n"
    )
    assert isinstance(failure, ManifestValidationError)
    assert "updated_at precedes created_at" in str(failure)
    assert after == before
    assert reopened is not None
    assert reopened.selection == loaded.selection
    assert reopened.record_sha256 == loaded.record_sha256


@pytest.mark.parametrize(
    "field,value",
    [
        ("schema_version", "future"),
        ("guide_ids", ["missing/1"]),
        ("guide_ids", ["alpha/1", "alpha/1"]),
        ("max_guides_per_target", True),
        ("max_guides_per_target", 0),
        ("created_at", "yesterday"),
        ("updated_at", "2000-01-01T00:00:00Z"),
        ("run_metadata_sha256", "a" * 64),
        ("guide_ids", ["alpha/2", "alpha/1"]),
        ("selection_id", "../escape"),
    ],
)
def test_saved_selection_validation(source, field, value):
    storage, result = source
    store = SelectionStore(storage)
    loaded = store.save(GuideSelection.create(result, "manual", 1))
    path = storage.selections / f"{loaded.selection.selection_id}.json"
    record = json.loads(path.read_bytes())
    record[field] = value
    path.write_bytes(canonical_json_bytes(record))
    with pytest.raises((InputValidationError, ManifestValidationError)):
        store.load(loaded.selection.selection_id)


def _contending_save(storage, selection, checksum, ready, outcome):
    # Signal from the actual flock call, after the lock FD has been opened.
    original = fcntl.flock

    def flock(fd, operation):
        ready.set()
        return original(fd, operation)

    selections_module.fcntl.flock = flock
    try:
        SelectionStore(storage).save(selection, expected_sha256=checksum)
        outcome.put("saved")
    except PublicationError:
        outcome.put("stale")


def test_overlapping_independent_writers_across_atomic_replacement(source):
    storage, result = source
    loaded = SelectionStore(storage).save(GuideSelection.create(result, "manual", 2))
    context = multiprocessing.get_context("fork")
    outcome = context.Queue()
    ready_a, ready_b = context.Event(), context.Event()
    with (storage.selections / ".selections.lock").open("rb+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        processes = [
            context.Process(
                target=_contending_save,
                args=(
                    storage,
                    loaded.selection.add(result, guide),
                    loaded.record_sha256,
                    ready,
                    outcome,
                ),
            )
            for guide, ready in (("alpha/1", ready_a), ("beta/1", ready_b))
        ]
        for process in processes:
            process.start()
        assert ready_a.wait(10) and ready_b.wait(10)
        # Both independent writers now hold FDs on the same persistent inode.
        fcntl.flock(lock, fcntl.LOCK_UN)
    for process in processes:
        process.join(10)
        assert process.exitcode == 0
    assert sorted([outcome.get(timeout=5), outcome.get(timeout=5)]) == ["saved", "stale"]
    assert len(SelectionStore(storage).load(loaded.selection.selection_id).selection.guide_ids) == 1


def test_lazy_fourth_root_and_symlink_refusal(source, tmp_path):
    storage, result = source
    old = StorageConfig(Path("/selections/scratch"), Path("/genomes"), Path("/results"))
    old.validate()
    with pytest.raises(ConfigurationError, match="overlap"):
        old.selection_root()
    with pytest.raises(InputValidationError, match="overlap"):
        SelectionStore(old).load("test")
    with pytest.raises(ConfigurationError):
        StorageConfig.from_mapping({"CRISPR_DRAWER_SELECTIONS": "/results/selection"})
    storage.selections.symlink_to(tmp_path / "other", target_is_directory=True)
    with pytest.raises(InputValidationError, match="symlink"):
        SelectionStore(storage).save(GuideSelection.create(result, "test", 1))


def test_table_roundtrip_partial_unequal_order_and_exact_fields(source, tmp_path):
    storage, result = source
    ids = ("beta/1", "alpha/4", "alpha/1", "alpha/2")
    loaded = SelectionStore(storage).save(GuideSelection.create(result, "manual", 3, ids))
    for layout in ("original", "long", "wide"):
        path = export_selection(loaded, layout, tmp_path / layout, storage)
        provenance = json.loads((path / "provenance.json").read_bytes())
        assert [t["selected_count"] for t in provenance["targets"]] == [3, 1, 0]
        data = (path / "selected-guides.tsv").read_bytes()
        assert b"NA" in data and b"0.00" in data and b">=300" in data
        if layout == "original":
            lines = (result.directory / "guides.tsv").read_bytes().splitlines(keepends=True)
            assert data == b"".join([lines[0], lines[1], lines[2], lines[3], lines[7]])
        else:
            lines = data.splitlines(keepends=True)
            (path / "selected-guides.tsv").write_bytes(lines[0] + b"".join(reversed(lines[1:])))
            imported = import_selection_table(path / "selected-guides.tsv")
            assert imported.rows == selection_table(loaded).rows
            assert imported.provenance["input_kind"] == "imported_selection_table"
            assert imported.provenance["source_verified"] is False


@pytest.mark.parametrize(
    "field,value",
    [
        ("guide_order", "3"),
        ("guide_id", "beta/1"),
        ("score", "inf"),
        ("score", ""),
        ("spacer_sequence", "ACGT"),
        ("pam_sequence", "CCCC"),
        ("spacer_sequence", "XYZ"),
        ("guide_length", "0"),
        ("target_start_0", "junk"),
        ("result_id", "another"),
        ("target_order", "2"),
        ("max_guides_per_target", "1"),
    ],
)
def test_import_rejects_contradictions(source, tmp_path, field, value):
    storage, result = source
    loaded = SelectionStore(storage).save(
        GuideSelection.create(result, "manual", 2, ("alpha/2", "alpha/1", "beta/2", "beta/1"))
    )
    rows = [dict(row) for row in selection_table(loaded).rows]
    rows[0][field] = value
    path = tmp_path / "invalid.tsv"
    path.write_bytes(stable_tsv_bytes(LONG_FIELDS, rows))
    with pytest.raises(InputValidationError):
        import_selection_table(path)


@pytest.mark.parametrize("enzyme", ["cpf1", "cas9"])
@pytest.mark.parametrize("layout", ["long", "wide"])
def test_import_accepts_legacy_full_sequences_and_checks_them(tmp_path, enzyme, layout):
    storage, bundle = make_bundle(tmp_path, enzyme)
    result = load_guide_result(bundle)
    loaded = SelectionStore(storage).save(
        GuideSelection.create(result, "manual", 2, ("alpha/2", "alpha/1", "beta/2"))
    )
    table = selection_table(loaded)
    fields, rows = read_tsv(table_bytes(table, layout))
    legacy_fields = []
    for field in fields:
        if field.endswith("spacer_sequence"):
            prefix = field.removesuffix("spacer_sequence")
            legacy_fields.append(prefix + "target_sequence")
            for row in rows:
                spacer, pam = row[field], row[prefix + "pam_sequence"]
                row[prefix + "target_sequence"] = (
                    pam + spacer if enzyme == "cpf1" else spacer + pam
                )
        legacy_fields.append(field)
    path = tmp_path / "legacy.tsv"
    path.write_bytes(stable_tsv_bytes(legacy_fields, rows))
    assert import_selection_table(path).rows == table.rows
    full_sequence = "target_sequence" if layout == "long" else "guide_1_target_sequence"
    rows[0][full_sequence] = "A" * len(rows[0][full_sequence])
    path.write_bytes(stable_tsv_bytes(legacy_fields, rows))
    with pytest.raises(InputValidationError):
        import_selection_table(path)


@pytest.mark.parametrize("field", ["guide_order", "max_guides_per_target"])
def test_cli_assemble_rejects_oversized_table_integer(source, tmp_path, field):
    storage, result = source
    loaded = SelectionStore(storage).save(
        GuideSelection.create(result, "Oversized integer", 1, ("alpha/2",))
    )
    rows = [dict(row) for row in selection_table(loaded).rows]
    rows[0][field] = "9" * 5000
    table = tmp_path / "oversized-integer.tsv"
    table.write_bytes(stable_tsv_bytes(LONG_FIELDS, rows))
    assert table.stat().st_size < 20_000_000
    assert 0 < sys.get_int_max_str_digits() < 5000
    scaffold = tmp_path / "scaffold.fasta"
    scaffold.write_text(">first\nAA\n>last\nCC\n")
    output = tmp_path / "invalid-output"
    command = [
        sys.executable,
        "-m",
        "crispr_drawer.cli",
        "guides",
        "assemble",
        "--selection-table",
        str(table),
        "--scaffold",
        f"example={scaffold}",
        "--output-dir",
        str(output),
    ]
    environment = dict(os.environ)
    for key, path in (
        ("SCRATCH", storage.scratch),
        ("GENOMES", storage.genomes),
        ("RESULTS", storage.results),
        ("SELECTIONS", storage.selections),
    ):
        environment["CRISPR_DRAWER_" + key] = str(path)
    completed = subprocess.run(command, env=environment, capture_output=True, text=True)
    (tmp_path / "integer-cli.stdout").write_text(completed.stdout)
    (tmp_path / "integer-cli.stderr").write_text(completed.stderr)
    (tmp_path / "integer-observations.json").write_text(
        json.dumps(
            {
                "argv": command,
                "field": field,
                "returncode": completed.returncode,
                "traceback": "Traceback" in completed.stderr,
                "published": output.exists(),
                "int_max_str_digits": sys.get_int_max_str_digits(),
            },
            indent=2,
        )
        + "\n"
    )
    assert completed.returncode == 2
    assert completed.stderr.startswith("error: ")
    assert "must be an integer" in completed.stderr
    assert "Traceback" not in completed.stderr
    assert not output.exists()


@pytest.mark.parametrize(
    "change",
    [
        "missing-column",
        "missing-value",
        "unused-value",
        "duplicate-target",
        "group-order",
        "duplicate-id",
    ],
)
def test_wide_import_rejects_incomplete_or_conflicting_groups(source, tmp_path, change):
    storage, result = source
    loaded = SelectionStore(storage).save(
        GuideSelection.create(result, "wide", 2, ("alpha/2", "alpha/1", "beta/2"))
    )
    text = table_bytes(selection_table(loaded), "wide").decode()
    reader = csv.DictReader(io.StringIO(text), delimiter="\t")
    fields = list(reader.fieldnames)
    rows = list(reader)
    if change == "missing-column":
        fields.remove("guide_2_score")
        for row in rows:
            row.pop("guide_2_score")
    elif change == "missing-value":
        rows[0]["guide_2_score"] = ""
    elif change == "unused-value":
        rows[1]["guide_2_score"] = "0.00"
    elif change == "duplicate-target":
        rows.append(dict(rows[0]))
    elif change == "group-order":
        rows[0]["guide_2_guide_order"] = "1"
    elif change == "duplicate-id":
        rows[0]["guide_2_guide_id"] = rows[0]["guide_1_guide_id"]
        rows[0]["guide_2_rank"] = rows[0]["guide_1_rank"]
    path = tmp_path / "bad-wide.tsv"
    path.write_bytes(stable_tsv_bytes(fields, rows))
    with pytest.raises(InputValidationError):
        import_selection_table(path)


def test_omitted_targets_keep_original_ordinals(source, tmp_path):
    storage, result = source
    loaded = SelectionStore(storage).save(
        GuideSelection.create(result, "beta only", 2, ("beta/1",))
    )
    for layout in ("long", "wide"):
        path = tmp_path / f"{layout}.tsv"
        path.write_bytes(table_bytes(selection_table(loaded), layout))
        imported = import_selection_table(path)
        assert imported.rows[0]["target_order"] == "2"
        assert imported.rows[0]["guide_order"] == "1"


def test_assembly_reports_all_incomplete_counts_and_preserves_partial_tables(source, tmp_path):
    storage, result = source
    loaded = SelectionStore(storage).save(
        GuideSelection.create(result, "partial", 3, ("alpha/2", "beta/1", "beta/2"))
    )
    path = tmp_path / "one.fa"
    path.write_text(">one\nAC\n")
    with pytest.raises(InputValidationError) as caught:
        assemble_constructs(
            selection_table(loaded), (read_scaffold(path, "one"),), tmp_path / "incomplete", storage
        )
    assert "target alpha: 1/3" in str(caught.value)
    assert "target beta: 2/3" in str(caught.value)
    assert "scaffold one: 0/3" in str(caught.value)
    assert not (tmp_path / "incomplete").exists()
    assert export_selection(loaded, "wide", tmp_path / "partial", storage).is_dir()


def test_scaffold_limits_and_symlink_records_locks(source, tmp_path):
    path = tmp_path / "scaffold.fa"
    path.write_text(">one\nAC\n>two\nGT\n")
    for options in ({"max_input_bytes": 1}, {"max_fragments": 1}):
        with pytest.raises(InputValidationError):
            read_scaffold(path, "one", **options)
    storage, result = source
    store = SelectionStore(storage)
    loaded = store.save(GuideSelection.create(result, "manual", 1))
    record = storage.selections / f"{loaded.selection.selection_id}.json"
    moved = record.with_suffix(".backup")
    record.rename(moved)
    record.symlink_to(moved)
    with pytest.raises(InputValidationError):
        store.load(loaded.selection.selection_id)
    # A distinct root tests the lock without unlinking the live store's persistent inode.
    other = SelectionStore(replace(storage, selections=tmp_path / "other-selections"))
    other.storage.selections.mkdir()
    (other.storage.selections / ".selections.lock").symlink_to(moved)
    with pytest.raises(PublicationError):
        other.save(GuideSelection.create(result, "manual", 1))


def test_empty_export_and_missing_source(source, tmp_path):
    storage, result = source
    store = SelectionStore(storage)
    loaded = store.save(GuideSelection.create(result, "empty", 1))
    for layout in ("original", "long", "wide"):
        path = export_selection(loaded, layout, tmp_path / layout, storage)
        assert len((path / "selected-guides.tsv").read_text().splitlines()) == 1
    result.directory.rename(result.directory.with_name("unavailable"))
    with pytest.raises(ManifestValidationError):
        store.load(loaded.selection.selection_id)


@pytest.mark.parametrize(
    "leading,trailing,count,expected",
    [
        (False, False, 3, "AA{s0}CC{s1}GG{s2}TT"),
        (True, False, 4, "{s0}AA{s1}CC{s2}GG{s3}TT"),
        (False, True, 4, "AA{s0}CC{s1}GG{s2}TT{s3}"),
        (True, True, 5, "{s0}AA{s1}CC{s2}GG{s3}TT{s4}"),
    ],
)
def test_four_fragments_slot_configurations(source, tmp_path, leading, trailing, count, expected):
    storage, result = source
    scaffold_path = tmp_path / "scaffold.fa"
    scaffold_path.write_text(">a\nAA\n>b\nCC\n>c\nGG\n>d\nTT\n")
    scaffold = read_scaffold(
        scaffold_path, "scaffold", leading_slot=leading, trailing_slot=trailing
    )
    assert scaffold.slot_count == count
    ids = tuple(g.guide_id for g in result.guides if g.row.target_id == "alpha")[:count]
    loaded = SelectionStore(storage).save(GuideSelection.create(result, "test", count, ids))
    output = assemble_constructs(
        selection_table(loaded), (scaffold,), tmp_path / "assembled", storage
    )
    row = next(csv.DictReader(io.StringIO((output / "constructs.csv").read_text())))
    assert row["sequence"] == expected.format(**{f"s{i}": s for i, s in enumerate(SPACERS)})


@pytest.mark.parametrize(
    "leading,trailing,count,expected",
    [
        (True, False, 1, SPACERS[0] + "AC"),
        (False, True, 1, "AC" + SPACERS[0]),
        (True, True, 2, SPACERS[0] + "AC" + SPACERS[1]),
        (False, False, 1, None),
    ],
)
def test_single_fragment_exact_placement(source, tmp_path, leading, trailing, count, expected):
    storage, result = source
    path = tmp_path / "one.fa"
    path.write_text(">only\na c\n")
    scaffold = read_scaffold(path, "one", leading_slot=leading, trailing_slot=trailing)
    loaded = SelectionStore(storage).save(
        GuideSelection.create(
            result, "test", count, tuple(g.guide_id for g in result.guides[:count])
        )
    )
    if expected is None:
        with pytest.raises(InputValidationError, match="0/1 slots"):
            assemble_constructs(selection_table(loaded), (scaffold,), tmp_path / "output", storage)
    else:
        output = assemble_constructs(
            selection_table(loaded), (scaffold,), tmp_path / "output", storage
        )
        row = next(csv.DictReader(io.StringIO((output / "constructs.csv").read_text())))
        assert row["sequence"] == expected


def test_two_targets_two_scaffolds_import_without_bundle(source, tmp_path):
    storage, result = source
    hashes = {
        p.relative_to(result.directory).as_posix(): sha256_file(p)
        for p in result.directory.rglob("*")
        if p.is_file()
    }
    ids = ("beta/1", "beta/2", "alpha/1", "alpha/2")
    loaded = SelectionStore(storage).save(GuideSelection.create(result, "test", 2, ids))
    record_before = (storage.selections / f"{loaded.selection.selection_id}.json").read_bytes()
    first, second = tmp_path / "first.fa", tmp_path / "second.fa"
    first.write_text(">a\nAA\n>b\nCC\n>c\nGG\n")
    second.write_text(">a\nTT\n")
    scaffolds = (
        read_scaffold(first, "first"),
        read_scaffold(second, "second", leading_slot=True, trailing_slot=True),
    )
    table = selection_table(loaded)
    verified = assemble_constructs(table, scaffolds, tmp_path / "verified", storage)
    rows = list(csv.DictReader(io.StringIO((verified / "constructs.csv").read_text())))
    assert [(r["target_id"], r["scaffold_id"]) for r in rows] == [
        ("alpha", "first"),
        ("alpha", "second"),
        ("beta", "first"),
        ("beta", "second"),
    ]
    assert rows[0]["sequence"] == "AA" + SPACERS[0] + "CC" + SPACERS[1] + "GG"
    assert rows[1]["sequence"] == SPACERS[0] + "TT" + SPACERS[1]
    for layout in ("long", "wide"):
        exported = export_selection(loaded, layout, tmp_path / layout, storage)
        result.directory.rename(result.directory.with_name("unavailable"))
        imported = import_selection_table(exported / "selected-guides.tsv")
        output = assemble_constructs(
            imported, scaffolds, tmp_path / (layout + "-constructs"), storage
        )
        assert (output / "constructs.csv").read_bytes() == (
            verified / "constructs.csv"
        ).read_bytes()
        assert (output / "constructs.fasta").read_bytes() == (
            verified / "constructs.fasta"
        ).read_bytes()
        assert (
            json.loads((output / "provenance.json").read_bytes())["input_kind"]
            == "imported_selection_table"
        )
        result.directory.with_name("unavailable").rename(result.directory)
    assert (
        record_before == (storage.selections / f"{loaded.selection.selection_id}.json").read_bytes()
    )
    assert hashes == {
        p.relative_to(result.directory).as_posix(): sha256_file(p)
        for p in result.directory.rglob("*")
        if p.is_file()
    }


@pytest.mark.parametrize(
    "contents", ["", ">one\n", ">one\nAC\n>two\n", ">one\nX\n", ">one\nAC\n>one\nGT\n", "ACGT\n"]
)
def test_invalid_scaffolds(tmp_path, contents):
    path = tmp_path / "scaffold.fa"
    path.write_text(contents)
    with pytest.raises(InputValidationError):
        read_scaffold(path, "test")


def test_no_partial_export_on_failure_or_immutable_destination(source, tmp_path, monkeypatch):
    import crispr_drawer.selection_exports as exports

    storage, result = source
    loaded = SelectionStore(storage).save(GuideSelection.create(result, "test", 1, ("alpha/2",)))
    destination = tmp_path / "output"
    original = exports.publish_tree

    def fail(source, root, name, validator):
        (source / "selected-guides.tsv").write_bytes(b"truncated")
        return original(source, root, name, validator)

    monkeypatch.setattr(exports, "publish_tree", fail)
    with pytest.raises(PublicationError):
        export_selection(loaded, "long", destination, storage)
    assert not destination.exists()
    assert not tuple((tmp_path / ".staging").iterdir())
    with pytest.raises(InputValidationError, match="immutable"):
        export_selection(loaded, "long", result.directory / "export", storage)


def test_cli_empty_save_reopen_export_and_assembly(source, tmp_path, monkeypatch, capsys):
    storage, result = source
    for key, path in (
        ("SCRATCH", storage.scratch),
        ("GENOMES", storage.genomes),
        ("RESULTS", storage.results),
        ("SELECTIONS", storage.selections),
    ):
        monkeypatch.setenv("CRISPR_DRAWER_" + key, str(path))
    assert (
        main(
            [
                "guides",
                "selection",
                "save",
                "--result-id",
                result.result_id,
                "--name",
                "empty",
                "--max-guides-per-target",
                "1",
            ]
        )
        == 0
    )
    record = json.loads(capsys.readouterr().out)
    selection_id = record["selection_id"]
    assert record["guide_ids"] == []
    assert main(["guides", "selection", "inspect", selection_id]) == 0
    assert json.loads(capsys.readouterr().out)["guide_ids"] == []
    assert (
        main(
            [
                "guides",
                "selection",
                "export",
                selection_id,
                "--layout",
                "long",
                "--output-dir",
                str(tmp_path / "empty"),
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert (
        main(
            [
                "guides",
                "selection",
                "save",
                "--result-id",
                result.result_id,
                "--name",
                "filled",
                "--max-guides-per-target",
                "1",
                "--guide-id",
                "alpha/2",
            ]
        )
        == 0
    )
    selection_id = json.loads(capsys.readouterr().out)["selection_id"]
    path = tmp_path / "scaffold.fa"
    path.write_text(">only\nAC\n")
    args = [
        "guides",
        "assemble",
        "--selection-id",
        selection_id,
        "--scaffold",
        f"one={path}",
        "--leading-slot",
        "one",
        "--output-dir",
        str(tmp_path / "assembled"),
    ]
    assert main(args) == 0
    capsys.readouterr()
    assert main(args) == 2
    assert "already exists" in capsys.readouterr().err
    args[-1] = str(tmp_path / "unknown")
    args[args.index("--leading-slot") + 1] = "unknown"
    assert main(args) == 2
    assert "unknown scaffold" in capsys.readouterr().err
