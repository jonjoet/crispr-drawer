"""Operation cancellation, leases, upload transport and metadata discovery boundaries."""

import asyncio
import errno
import json
import threading
from pathlib import Path
from unittest.mock import Mock

import pytest
from nicegui.elements.upload_files import SmallFileUpload
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartParser
from test_guide_selections import make_bundle

from crispr_drawer import ui as result_ui
from crispr_drawer.config import StorageConfig
from crispr_drawer.errors import InputValidationError
from crispr_drawer.homarm import HOMARM_RUN_SCHEMA
from crispr_drawer.picker_io import expire_workspaces, hold_workspace, new_workspace
from crispr_drawer.web_io import (
    Operation,
    UploadBodyLimit,
    _upload_limits,
    accept_operation,
    execute_operation,
    live_operation,
    snapshot_file,
)


@pytest.mark.parametrize(
    "error", [BlockingIOError(errno.EAGAIN, "busy"), OSError(errno.ENOLCK, "no locks")]
)
def test_spool_lock_reports_only_contention_and_closes_failed_handle(tmp_path, monkeypatch, error):
    import crispr_drawer.web_io as io

    opened = []
    real_open = Path.open

    def capture(path, *args, **kwargs):
        handle = real_open(path, *args, **kwargs)
        if path.name == ".lock":
            opened.append(handle)
        return handle

    monkeypatch.setattr(Path, "open", capture)
    monkeypatch.setattr(io.fcntl, "flock", Mock(side_effect=error))
    storage = StorageConfig(tmp_path / "scratch", tmp_path / "genomes", tmp_path / "results")
    if isinstance(error, BlockingIOError):
        with pytest.raises(RuntimeError, match="Another NiceGUI process"):
            io.configure_spool(storage)
    else:
        with pytest.raises(OSError) as raised:
            io.configure_spool(storage)
        assert raised.value is error and raised.value.errno == errno.ENOLCK
    assert opened and all(handle.closed for handle in opened)


def test_spool_real_lock_contention(tmp_path):
    import fcntl

    from crispr_drawer.web_io import configure_spool

    storage = StorageConfig(tmp_path / "scratch", tmp_path / "genomes", tmp_path / "results")
    spool = storage.scratch / "nicegui-upload-spool"
    spool.mkdir(parents=True)
    with (spool / ".lock").open("a") as other_process:
        fcntl.flock(other_process, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(RuntimeError, match="Another NiceGUI process"):
            configure_spool(storage)


def test_mixed_listing_reads_only_metadata_and_isolates_unsafe_entries(tmp_path, monkeypatch):
    storage, bundle = make_bundle(tmp_path)
    homarm = storage.results / "donor.result_1"
    homarm.mkdir()
    (homarm / "run_metadata.json").write_text(
        json.dumps(
            {
                "schema_version": HOMARM_RUN_SCHEMA,
                "result_id": homarm.name,
                "created_at": "2026-10-23T20:00:00Z",
                "donors": [],
                "download_archive": f"{homarm.name}.jbrowse.zip",
            }
        )
    )
    bad = storage.results / "bad"
    bad.mkdir()
    (bad / "run_metadata.json").write_text("{}")
    (storage.results / "alias").symlink_to(bundle)
    hidden = storage.results / ".staging"
    hidden.mkdir()
    (hidden / "broken").write_text("ignored")
    original = Path.open
    reads = []

    def read(path, *args, **kwargs):
        if path.is_relative_to(storage.results):
            assert path.name == "run_metadata.json"
            reads.append(path)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", read)
    monkeypatch.setattr(Path, "rglob", Mock(side_effect=AssertionError("recursive audit")))
    monkeypatch.setattr(result_ui, "validate_guide_result_tree", Mock(side_effect=AssertionError))
    monkeypatch.setattr(result_ui, "validate_homarm_result_tree", Mock(side_effect=AssertionError))
    summaries, issues = result_ui.scan_result_metadata(storage.results)
    assert [s.result_id for s in summaries] == ["donor.result_1", "example"]
    assert {i.entry_name for i in issues} == {"bad", "alias"}
    assert len(reads) == 3


@pytest.mark.parametrize("result_id", ["../example", "/example", "example/..", "missing"])
def test_archive_boundary_rejects_browser_paths(tmp_path, result_id):
    storage, _ = make_bundle(tmp_path)
    with pytest.raises(ValueError, match="discovered"):
        result_ui.validated_archive(storage.results, result_id)


def test_archive_audits_only_the_requested_result_and_rejects_corruption(tmp_path, monkeypatch):
    storage, bundle = make_bundle(tmp_path)
    audit = Mock(wraps=result_ui.validate_guide_result_tree)
    monkeypatch.setattr(result_ui, "validate_guide_result_tree", audit)
    assert result_ui.validated_archive(storage.results, "example") == bundle / "example.jbrowse.zip"
    audit.assert_called_once_with(bundle)
    (bundle / "example.jbrowse.zip").write_bytes(b"broken")
    assert result_ui.scan_result_metadata(storage.results)[0]
    with pytest.raises(ValueError):
        result_ui.validated_archive(storage.results, "example")


def snapshot(storage):
    workspace = new_workspace(storage)
    hold_workspace(workspace)
    path = workspace / "input"
    path.write_text("immutable input")
    marker = workspace / "lease.json"
    marker.write_text(json.dumps({"schema": "picker-transient/v1", "expires": 0}))
    return path


def test_live_snapshot_outlives_lease_and_copied_tab_cannot_adopt_or_clear(tmp_path):
    storage, _ = make_bundle(tmp_path)
    path = snapshot(storage)
    tab = {}
    op = accept_operation(tab, "original", (path,))
    copied = dict(tab)
    assert live_operation(copied, "duplicate") is None
    assert "web_operation" not in copied
    assert live_operation(tab, "original") is op
    tab.clear()  # Framework tab data may expire while a multi-target worker remains live.
    assert live_operation(tab, "original") is op
    assert tab["web_operation"] == op.operation_id
    with pytest.raises(InputValidationError, match="running"):
        accept_operation(tab, "original", ())
    expire_workspaces(storage)
    assert path.exists()
    assert op.execute(lambda: path.read_text()) == "immutable input"
    assert not path.exists()
    assert live_operation(tab, "original") is None
    # Process restart drops the record; a stale scalar token never becomes a lock.
    assert live_operation({"web_operation": "lost-after-restart"}, "original") is None


def test_cancel_before_delayed_start_is_atomic_and_cleanup_once(tmp_path):
    storage, _ = make_bundle(tmp_path)
    path = snapshot(storage)
    op = Operation("tab", (path,))
    callback = Mock(side_effect=AssertionError("must not start"))
    op.abort_before_start()
    assert op.execute(callback) is None
    op.abort_before_start()
    assert not path.exists()
    callback.assert_not_called()


async def test_cancelled_wait_does_not_release_running_inputs(tmp_path):
    storage, _ = make_bundle(tmp_path)
    path = snapshot(storage)
    op = Operation("tab", (path,))
    started, finish = threading.Event(), threading.Event()

    def work():
        started.set()
        assert finish.wait(5)
        return path.read_text()

    wait = asyncio.create_task(execute_operation(op, work))
    while not started.is_set():
        await asyncio.sleep(0.01)
    wait.cancel()
    with pytest.raises(asyncio.CancelledError):
        await wait
    expire_workspaces(storage)
    assert path.exists() and op.live
    finish.set()
    assert await op.task == "immutable input"
    assert not path.exists() and not op.live


async def test_scheduling_failure_and_none_return_release_unstarted_inputs(tmp_path, monkeypatch):
    storage, _ = make_bundle(tmp_path)
    for fail in (True, False):
        path = snapshot(storage)
        op = Operation("tab", (path,))

        async def stopped(*args, fail=fail):
            if fail:
                raise RuntimeError("executor shutdown")
            return None

        monkeypatch.setattr("crispr_drawer.web_io.run.io_bound", stopped)
        with pytest.raises((RuntimeError, InputValidationError)):
            await execute_operation(op, Mock(side_effect=AssertionError))
        assert not path.exists() and not op.live


async def test_delayed_wrapper_after_interrupted_wait_cannot_consume_deleted_inputs(
    tmp_path, monkeypatch
):
    storage, _ = make_bundle(tmp_path)
    path = snapshot(storage)
    op = Operation("tab", (path,))
    queued = []

    async def interrupted(callback, *args):
        queued.append(lambda: callback(*args))
        return None

    monkeypatch.setattr("crispr_drawer.web_io.run.io_bound", interrupted)
    callback = Mock(side_effect=AssertionError("callback cannot run after cleanup"))
    with pytest.raises(InputValidationError):
        await execute_operation(op, callback)
    assert not path.exists()
    assert queued[0]() is None
    callback.assert_not_called()


async def test_streamed_snapshot_checks_actual_size_and_removes_partial(tmp_path):
    storage = StorageConfig(tmp_path / "scratch", tmp_path / "genomes", tmp_path / "results")
    file = SmallFileUpload("file.fa", "text/plain", b"1234")
    event = Mock(file=file)
    path = await snapshot_file(event, 4, storage)
    assert path.read_bytes() == b"1234"
    # A false size cannot bypass the counted stream.
    file.size = lambda: 1
    with pytest.raises(InputValidationError, match="exceeds"):
        await snapshot_file(event, 2, storage)
    assert len(list((storage.scratch / "picker-transients").iterdir())) == 1
    from crispr_drawer.picker_io import release_workspace

    release_workspace(path.parent)


@pytest.mark.parametrize("disconnect", [False, True])
async def test_transport_guard_closes_partial_parser_spool_without_content_length(
    tmp_path, monkeypatch, disconnect
):
    # Exercise the real pinned Starlette parser, not a fake widget callback.
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    limit = 1_100_000
    _upload_limits["/upload-test"] = limit
    opened = []
    original = UploadFile.__init__

    def capture(self, *args, **kwargs):
        original(self, *args, **kwargs)
        opened.append(self)

    monkeypatch.setattr(UploadFile, "__init__", capture)

    async def application(scope, receive, send):
        from starlette.exceptions import HTTPException
        from starlette.requests import Request

        try:
            async with Request(scope, receive).form():
                pass
            status = 200
        except HTTPException:
            status = 400
        await send({"type": "http.response.start", "status": status, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    initial = (
        b'--boundary\r\nContent-Disposition: form-data; name="file"; '
        b'filename="f.fa"\r\nContent-Type: application/octet-stream\r\n\r\n'
    )
    messages = [
        {
            "type": "http.request",
            "body": initial + b"A" * (MultiPartParser.spool_max_size + 1),
            "more_body": True,
        },
        (
            {"type": "http.disconnect"}
            if disconnect
            else {"type": "http.request", "body": b"A" * 200_000, "more_body": True}
        ),
    ]

    async def receive():
        return messages.pop(0)

    sent = []

    async def send(message):
        sent.append(message)

    await UploadBodyLimit(application)(
        {
            "type": "http",
            "path": "/upload-test",
            "method": "POST",
            "app": application,
            "headers": [(b"content-type", b"multipart/form-data; boundary=boundary")],
        },
        receive,
        send,
    )
    assert sent[0]["status"] == (400 if disconnect else 413)
    assert opened and all(f.file.closed for f in opened)
    assert not list(tmp_path.iterdir())
    _upload_limits.pop("/upload-test")
