"""Full NiceGUI form flows, with real publication and deterministic external providers."""

import asyncio
import json
import threading
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

import pytest
from nicegui import ui
from nicegui.elements.upload_files import SmallFileUpload
from test_genomes import FakeAccessionFetcher, FakeIndexBuilder
from test_guide_exports import TargetAwareRunner, _workflow

from crispr_drawer.config import StorageConfig
from crispr_drawer.fasta import GenomeLimits
from crispr_drawer.genomes import GenomeRegistry
from crispr_drawer.guide_exports import GuideWorkflow
from crispr_drawer.web_io import live_operation

pytest_plugins = ["nicegui.testing.user_plugin"]
pytestmark = pytest.mark.nicegui_main_file("tests/browser/site_user_app.py")


@pytest.fixture(autouse=True)
def services(tmp_path, monkeypatch):
    storage = StorageConfig(
        tmp_path / "scratch", tmp_path / "genomes", tmp_path / "results", tmp_path / "selections"
    )
    registry = GenomeRegistry(
        storage, GenomeLimits(10, 10000, 10000), FakeIndexBuilder(), FakeAccessionFetcher()
    )
    runner = TargetAwareRunner()
    workflow = _workflow(tmp_path / "engine", runner)
    workflow = replace(
        workflow,
        designer=replace(workflow.designer, scratch_root=storage.scratch),
        results_root=storage.results,
    )
    monkeypatch.setattr(GenomeRegistry, "from_environment", lambda: registry)
    monkeypatch.setattr(GuideWorkflow, "from_environment", lambda: workflow)
    for name in ("scratch", "genomes", "results", "selections"):
        monkeypatch.setenv("CRISPR_DRAWER_" + name.upper(), str(getattr(storage, name)))
    return registry, workflow, runner


async def upload(user, label, name, data):
    widget = next(e for e in user.find(ui.upload).elements if e.label.startswith(label))
    await widget.handle_uploads([SmallFileUpload(name, "text/plain", data)])
    for _ in range(100):
        if any(e.text.startswith(name + " ·") for e in user.find(ui.label).elements):
            return
        await asyncio.sleep(0.01)


def set_value(user, label, value):
    with user.client:
        next(e for e in user.find(label).elements if getattr(e, "label", None) == label).set_value(
            value
        )


async def test_genome_upload_inventory_inspect_duplicate_invalid_and_fetch(user, services):
    registry, _, _ = services
    await user.open("/genomes")
    await user.should_see("No ready genomes")
    user.find("Inspect genome").click()
    await user.should_see("Choose a ready genome first")
    await upload(user, "Genome FASTA", "genome.fa", b">chr\nACGTACGT\n")
    set_value(user, "Genome ID", "sample")
    set_value(user, "Display name", "Sample genome")
    user.find("Prepare and publish uploaded genome").click()
    await user.should_see("Published ready genome sample", retries=30)
    assert registry.inspect("sample").display_name == "Sample genome"
    set_value(user, "Ready genome", "sample")
    user.find("Inspect genome").click()
    await user.should_see(ui.json_editor)
    await upload(user, "Genome FASTA", "again.fa", b">chr\nACGTACGT\n")
    user.find("Prepare and publish uploaded genome").click()
    await user.should_see("already exists", retries=30)
    assert registry.inspect("sample").display_name == "Sample genome"
    await upload(user, "Genome FASTA", "invalid.fa", b"broken")
    set_value(user, "Genome ID", "invalid")
    user.find("Prepare and publish uploaded genome").click()
    await user.should_see("FASTA sequence occurs before", retries=30)
    assert not (registry.storage.genomes / "invalid").exists()
    set_value(user, "Versioned assembly accession", "GCF_000005845.2")
    user.find("Fetch, prepare, and publish accession").click()
    await user.should_see("Published ready genome gcf_000005845.2", retries=30)


async def test_guide_profile_reset_names_publication_and_one_shot_link(user, services):
    registry, workflow, runner = services
    fasta = registry.storage.scratch / "genome.fa"
    fasta.parent.mkdir(parents=True)
    fasta.write_text(">chr\nACGTACGT\n")
    registry.add_upload("sample", "Sample", fasta)
    await user.open("/guides")
    await user.should_see("Ready guide-design genome")
    set_value(user, "Enzyme", "cas9")
    await user.should_see("NGG")
    assert next(iter(user.find("Guide length").elements)).value == 20
    set_value(user, "PAM", "NAG")
    user.find("Reset selected enzyme defaults").click()
    assert next(iter(user.find("PAM").elements)).value == "NGG"
    set_value(user, "Enzyme", "cpf1")
    assert next(iter(user.find("Guide length").elements)).value == 21
    sequence = b"AAAA" + b"TTTA" + b"C" * 21 + b"A" * 51
    await upload(
        user, "Target FASTA", "first.fa", b">one\n" + sequence + b"\n>two\n" + sequence + b"\n"
    )
    assert next(iter(user.find("Output name").elements)).value == "first-guides"
    set_value(user, "Output name", "custom-output")
    await upload(
        user, "Target FASTA", "second.fa", b">one\n" + sequence + b"\n>two\n" + sequence + b"\n"
    )
    assert next(iter(user.find("Output name").elements)).value == "custom-output"
    for enzyme, length, pam in (("cas9", 20, "NGG"), ("cpf1", 21, "TTTM")):
        set_value(user, "Enzyme", enzyme)
        assert next(iter(user.find("Guide length").elements)).value == length
        assert next(iter(user.find("PAM").elements)).value == pam
        assert next(iter(user.find("Output name").elements)).value == "custom-output"
    user.find(content="Design guides", kind=ui.button).click()
    await user.should_see("Completed custom-output", retries=30)
    await user.should_see("Open in Guide Picker", retries=30)
    table = next(t for t in user.find(ui.table).elements if "spacer_sequence" in t.rows[0])
    assert [column["field"] for column in table.columns][2:4] == [
        "spacer_sequence", "pam_sequence"
    ]
    assert table.rows[0]["spacer_sequence"] == "C" * 21
    assert table.rows[0]["pam_sequence"] == "TTTA"
    assert "sequence" not in table.rows[0] and "target_sequence" not in table.rows[0]
    assert len(runner.calls) == 2
    assert (workflow.results_root / "custom-output" / "run_metadata.json").is_file()
    await user.open("/picker?result=custom-output")
    await user.should_see("Choose individual guides", retries=30)
    assert len(runner.calls) == 2
    user.find(ui.aggrid).trigger("cellEditRequest", {"guide_id": "one/1", "selected": True})
    await user.should_see("1 selected")
    user.find(content="Save", kind=ui.button).click()
    await user.should_see("Selection saved")


async def test_guide_summary_failure_warning_and_form_scorer(user, services, monkeypatch):
    registry, workflow, _ = services
    fasta = registry.storage.scratch / "genome.fa"
    fasta.parent.mkdir(parents=True)
    fasta.write_text(">chr\nACGTACGT\n")
    registry.add_upload("sample", "Sample", fasta)

    class FailingTargetRunner(TargetAwareRunner):
        def run(self, argv, **kwargs):
            execution = super().run(argv, **kwargs)
            target = Path(argv[argv.index("-Target") + 1]).read_text().splitlines()[0]
            if target == ">bad":
                kwargs["stderr_path"].write_text("fixture target failure\n")
                return replace(execution, return_code=1)
            output = kwargs["stdout_path"]
            output.write_text(
                output.read_text().replace("TTTACCCCCCCCCCCCCCCCCCCCC", "C" * 20 + "AGG")
            )
            return execution

    runner = FailingTargetRunner()
    workflow = replace(workflow, designer=replace(workflow.designer, runner=runner))
    monkeypatch.setattr(GuideWorkflow, "from_environment", lambda: workflow)
    await user.open("/guides")
    await user.should_see("Ready guide-design genome")
    set_value(user, "Enzyme", "cas9")
    set_value(user, "Scoring method", "KIM_2018")
    set_value(user, "Scoring method", "DOENCH_2016")
    sequence = b"AAAA" + b"C" * 20 + b"AGG" + b"A" * 51
    await upload(user, "Target FASTA", "mixed.fa", b">good\n" + sequence + b"\n>bad\n" + sequence)
    user.find(content="Design guides", kind=ui.button).click()
    await user.should_see("Completed mixed-guides", retries=30)
    await user.should_see("candidate warning", retries=30)
    tables = [e.rows for e in user.find(ui.table).elements]
    status = next(rows for rows in tables if rows and "Status" in rows[0])
    failed = next(row for row in status if row["Target"] == "bad")
    assert failed["Status"] == "failed"
    assert failed["Failure"] == "CHOPCHOP exited with status 1"
    await user.should_see("fixture target failure")
    metadata = json.loads(
        (workflow.results_root / "mixed-guides" / "run_metadata.json").read_text()
    )
    assert metadata["parameters"]["scoring_method"] == "DOENCH_2016"


@pytest.mark.parametrize(
    "route,label", [("/guides", "Ready guide-design genome"), ("/homarm", "Ready Homarm genome")]
)
async def test_broken_registry_sibling_is_excluded_from_choices(user, services, route, label):
    registry, _, _ = services
    fasta = registry.storage.scratch / "genome.fa"
    fasta.parent.mkdir(parents=True)
    fasta.write_text(">chr\nACGTACGT\n")
    registry.add_upload("sample", "Sample", fasta)
    broken = registry.storage.genomes / "broken"
    broken.mkdir()
    (broken / "manifest.json").write_text("{}")
    await user.open(route)
    await user.should_see(label)
    widget = next(e for e in user.find(ui.select).elements if e.label == label)
    assert set(widget.options) == {"sample"}
    assert widget.value == "sample"


async def test_delayed_run_excludes_duplicate_and_other_page_remains_responsive(
    user, services, monkeypatch
):
    registry, _, _ = services
    started, finish = threading.Event(), threading.Event()
    original = registry.add_accession
    calls = Mock()

    def delayed(*args, **kwargs):
        calls()
        started.set()
        assert finish.wait(10)
        return original(*args, **kwargs)

    monkeypatch.setattr(registry, "add_accession", delayed)
    await user.open("/genomes")
    await user.should_see("Versioned assembly accession", retries=30)
    set_value(user, "Versioned assembly accession", "GCF_000005845.2")
    user.find("Fetch, prepare, and publish accession").click()
    for _ in range(100):
        if started.is_set():
            break
        await asyncio.sleep(0.01)
    assert started.is_set()
    button = next(iter(user.find("Fetch, prepare, and publish accession").elements))
    assert not button.enabled
    from nicegui import app

    with user.client:
        op = live_operation(app.storage.tab, str(user.client.tab_id))
    assert op and op.live
    # An unrelated HTTP page is served while the thread is blocked.
    response = await user.http_client.get("/")
    assert response.status_code == 200
    finish.set()
    await user.should_see("Published ready genome", retries=30)
    calls.assert_called_once()


async def test_homarm_published_ambiguity_absence_and_metadata_results(
    user, services, tmp_path, monkeypatch
):
    from test_homarm import FakeAligner, _genome, _row, _sam

    from crispr_drawer.homarm import HomarmWorkflow

    registry, _, _ = services
    fasta = registry.storage.scratch / "genome.fa"
    fasta.parent.mkdir(parents=True)
    fasta.write_text(">chr\nACGTACGT\n")
    registry.add_upload("sample", "Sample", fasta)
    root = tmp_path / "homarm-fixture"
    root.mkdir()
    verified = _genome(root)
    resolve = Mock(return_value=verified)
    monkeypatch.setattr(registry, "resolve_for_homarm", resolve)

    class AmbiguousAligner(FakeAligner):
        def align(self, reference, donors, sam_path, stderr_path, policy):
            result = super().align(reference, donors, sam_path, stderr_path, policy)
            _sam(
                sam_path,
                [
                    _row("novel", 0, 101, 60, "100M900S"),
                    _row("novel", 2048, 201, 60, "900S100M"),
                    _row("novel", 256, 20001, 60, "400M600S"),
                    _row("novel", 2304, 20401, 60, "600S400M"),
                ],
            )
            return result

    workflow = HomarmWorkflow(
        registry.storage.scratch, registry.storage.results, AmbiguousAligner()
    )
    monkeypatch.setattr(HomarmWorkflow, "from_environment", lambda: workflow)
    await user.open("/homarm")
    await user.should_see("Ready Homarm genome")
    await upload(
        user,
        "Complete-donor FASTA",
        "donors.fa",
        b">novel\n" + b"A" * 1000 + b"\n>absent\n" + b"C" * 1000 + b"\n",
    )
    set_value(user, "Output name", "homarm-ui")
    user.find(content="Run Homarm", kind=ui.button).click()
    await user.should_see("Completed homarm-ui", retries=30)
    await user.should_see("novel: 2 compatible alternatives")
    await user.should_see("absent: 0 compatible alternatives")
    await user.should_see("descriptive alignment evidence only")
    resolve.assert_called_once_with("sample")
    for name in ("broken-one", "broken-two"):
        invalid = registry.storage.results / name
        invalid.mkdir()
        (invalid / "run_metadata.json").write_text("{}")
    await user.open("/results")
    await user.should_see("1 completed results", retries=30)
    await user.should_see("Result broken-one:")
    await user.should_see("Result broken-two:")
    set_value(user, "Completed result", "homarm-ui")
    await user.should_see("Validate and download ZIP")
    assert not any(e.text == "Open in Guide Picker" for e in user.find(ui.link).elements)


async def test_rejected_replacement_invalidates_an_inflight_snapshot(user, services, monkeypatch):
    import crispr_drawer.web_pages as pages
    from crispr_drawer.picker_io import hold_workspace, new_workspace

    registry, _, _ = services
    captured = []
    original_init = pages.WorkflowPage.__init__

    def capture(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        captured.append(self)

    monkeypatch.setattr(pages.WorkflowPage, "__init__", capture)
    reached, release = asyncio.Event(), asyncio.Event()

    async def delayed(event, limit, storage):
        reached.set()
        await release.wait()
        path = new_workspace(storage) / "old.fa"
        hold_workspace(path.parent)
        path.write_bytes(b">chr\nACGT\n")
        return path

    monkeypatch.setattr(pages, "snapshot_file", delayed)
    await user.open("/genomes")
    await user.should_see("No ready genomes")
    widget = next(e for e in user.find(ui.upload).elements if e.label.startswith("Genome FASTA"))
    await widget.handle_uploads([SmallFileUpload("old.fa", "text/plain", b">chr\nACGT\n")])
    await asyncio.wait_for(reached.wait(), 2)
    # A late request may already be in flight when disable reaches the browser.
    await widget.handle_uploads([SmallFileUpload("replacement.fa", "text/plain", b"invalid")])
    await user.should_see("File not accepted while busy")
    release.set()
    for _ in range(100):
        if not captured[-1].busy():
            break
        await asyncio.sleep(0.01)
    assert not captured[-1].uploads
    assert not list((registry.storage.scratch / "picker-transients").iterdir())
    await user.should_see("No file uploaded; choose a new file")


async def test_summary_keeps_form_busy_until_finished_and_next_output_is_exclusive(
    user, services, monkeypatch
):
    import crispr_drawer.web_pages as pages

    registry, _, runner = services
    fasta = registry.storage.scratch / "genome.fa"
    fasta.parent.mkdir(parents=True)
    fasta.write_text(">chr\nACGTACGT\n")
    registry.add_upload("sample", "Sample", fasta)
    reached, finish = threading.Event(), threading.Event()
    original = pages.read_tsv_rows

    def delayed(path):
        if path.parent.name == "first-output":
            reached.set()
            assert finish.wait(10)
        return original(path)

    monkeypatch.setattr(pages, "read_tsv_rows", delayed)
    await user.open("/guides")
    await user.should_see("Ready guide-design genome")
    sequence = b">one\nAAAATTTA" + b"C" * 21 + b"A" * 51 + b"\n"
    await upload(user, "Target FASTA", "targets.fa", sequence)
    set_value(user, "Output name", "first-output")
    user.find(content="Design guides", kind=ui.button).click()
    try:
        for _ in range(100):
            if reached.is_set():
                break
            await asyncio.sleep(0.01)
        assert reached.is_set()
        from nicegui import app

        with user.client:
            assert live_operation(app.storage.tab, str(user.client.tab_id)) is None
        await asyncio.sleep(0.3)  # Let the normal poll observe worker completion.
        button = next(iter(user.find(content="Design guides", kind=ui.button).elements))
        assert not button.enabled, "summary rendering must retain submission exclusion"
        user.find(content="Design guides", kind=ui.button).click()
        await asyncio.sleep(0.1)
        assert len(runner.calls) == 1
    finally:
        finish.set()
    await user.should_see("Open in Guide Picker", retries=30)
    await upload(user, "Target FASTA", "next.fa", sequence)
    set_value(user, "Output name", "next-output")
    user.find(content="Design guides", kind=ui.button).click()
    await user.should_see("Completed next-output", retries=30)
    await user.should_see("Open in Guide Picker", retries=30)
    assert len(runner.calls) == 2
    assert not any(e.text == "Completed first-output" for e in user.find(ui.label).elements)
    links = [e for e in user.find(ui.link).elements if e.text == "Open in Guide Picker"]
    assert len(links) == 1 and links[0]._props["href"] == "/picker?result=next-output"


async def test_released_page_does_not_render_after_summary_read(user, services, monkeypatch):
    import crispr_drawer.web_pages as pages

    registry, _, _ = services
    fasta = registry.storage.scratch / "genome.fa"
    fasta.parent.mkdir(parents=True)
    fasta.write_text(">chr\nACGTACGT\n")
    registry.add_upload("sample", "Sample", fasta)
    captured = []
    original_init = pages.WorkflowPage.__init__

    def capture(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        captured.append(self)

    monkeypatch.setattr(pages.WorkflowPage, "__init__", capture)
    reached, finish = threading.Event(), threading.Event()
    original = pages.read_tsv_rows

    def delayed(path):
        reached.set()
        assert finish.wait(10)
        return original(path)

    monkeypatch.setattr(pages, "read_tsv_rows", delayed)
    await user.open("/guides")
    await user.should_see("Ready guide-design genome")
    await upload(
        user, "Target FASTA", "targets.fa", b">one\nAAAATTTA" + b"C" * 21 + b"A" * 51 + b"\n"
    )
    user.find(content="Design guides", kind=ui.button).click()
    try:
        for _ in range(100):
            if reached.is_set():
                break
            await asyncio.sleep(0.01)
        assert reached.is_set()
        page = captured[-1]
        page.release()
    finally:
        finish.set()
    for _ in range(100):
        if not page.local_busy:
            break
        await asyncio.sleep(0.01)
    assert not any(e.text == "Open in Guide Picker" for e in user.find(ui.link).elements)
