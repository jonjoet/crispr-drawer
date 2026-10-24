"""NiceGUI upload transport, process spool and synchronous operation lifetimes."""

from __future__ import annotations

import asyncio
import fcntl
import shutil
import tempfile
import threading
import uuid
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import anyio
from nicegui import events, run, ui
from nicegui.client import Client
from starlette.formparsers import MultiPartException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from crispr_drawer.config import StorageConfig
from crispr_drawer.errors import InputValidationError
from crispr_drawer.picker_io import hold_workspace, new_workspace, release_workspace
from crispr_drawer.selections import refuse_symlinks
from crispr_drawer.ui import _safe_upload_name

UPLOAD_OVERHEAD = 65_536
_upload_limits: dict[str, int] = {}
_spool_lock: Any = None


@dataclass(eq=False)
class UploadRequest:
    begun: bool = False
    delivered: bool = False
    cleanup: Callable[[], None] | None = None

    def finish(self) -> None:
        cleanup, self.cleanup = self.cleanup, None
        if cleanup:
            cleanup()


_upload_request: ContextVar[UploadRequest | None] = ContextVar("upload_request", default=None)


class UploadBodyLimit:
    """Count real receive bytes before Starlette's parser; its exception closes spool files."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        limit = _upload_limits.get(scope.get("path", "")) if scope["type"] == "http" else None
        if limit is None:
            await self.app(scope, receive, send)
            return
        count = 0
        oversized = False

        async def counted() -> Message:
            nonlocal count, oversized
            message = await receive()
            if message["type"] == "http.disconnect":
                raise MultiPartException("Upload interrupted")
            count += len(message.get("body", b""))
            if count > limit + UPLOAD_OVERHEAD:
                oversized = True
                raise MultiPartException("Upload body exceeds the byte limit")
            return message

        async def response(message: Message) -> None:
            if oversized and message["type"] == "http.response.start":
                message["status"] = 413
            await send(message)

        request = UploadRequest()
        token = _upload_request.set(request)
        try:
            await self.app(scope, counted, response)
        finally:
            # on_upload runs in a background task, which inherits this request's context.
            if not request.delivered:
                request.finish()
            _upload_request.reset(token)


def configure_spool(storage: StorageConfig) -> Path:
    """Only this Python process changes temp defaults; engine subprocess env stays intact."""
    global _spool_lock
    root = storage.scratch / "nicegui-upload-spool"
    refuse_symlinks(root)
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = root / ".lock"
    refuse_symlinks(lock)
    handle = lock.open("a")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        raise RuntimeError("Another NiceGUI process owns this upload spool") from None
    except OSError:
        handle.close()
        raise
    _spool_lock = handle  # Retain exclusive ownership until process exit.
    for path in root.iterdir():
        if path.name == ".lock":
            continue
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink()
    tempfile.tempdir = str(root)
    return root


def upload_widget(
    label: str,
    limit: int,
    handler: Callable[..., Any],
    rejected: Callable[..., Any],
    *,
    begin: Callable[[UploadRequest], None] | None = None,
) -> ui.upload:
    def started() -> None:
        request = _upload_request.get()
        if begin and request is not None:
            request.begun = True
            begin(request)

    def received(event: events.UploadEventArguments) -> Any:
        if begin is None:
            return handler(event)
        request = _upload_request.get() or UploadRequest()
        if request.delivered:
            return None  # A single-file widget cannot hand one request to multiple snapshot tasks.
        if not request.begun:  # NiceGUI user tests call handle_uploads without the HTTP route.
            request.begun = True
            begin(request)
        result = handler(event, request)
        request.delivered = True  # Transfer cleanup to the async handler before HTTP returns.
        return result

    widget = ui.upload(
        label=label,
        auto_upload=True,
        max_file_size=limit,
        on_begin_upload=started,
        on_upload=received,
        on_rejected=rejected,
    )
    url = str(widget._props["url"])
    _upload_limits[url] = limit
    widget.client.on_delete(lambda: _upload_limits.pop(url, None))
    if begin is None:
        widget.on("failed", rejected)
    return widget


async def snapshot_file(
    event: events.UploadEventArguments, limit: int, storage: StorageConfig
) -> Path:
    if event.file.size() > limit:
        raise InputValidationError(f"upload exceeds {limit:,} bytes")
    basename = _safe_upload_name(event.file.name)
    workspace = new_workspace(storage)
    hold_workspace(workspace)
    path = workspace / basename
    try:
        size = 0
        async with await anyio.open_file(path, "xb") as output:
            async for chunk in event.file.iterate():
                size += len(chunk)
                if size > limit:
                    raise InputValidationError(f"upload exceeds {limit:,} bytes")
                await output.write(chunk)
        return path
    except BaseException:
        release_workspace(workspace)
        raise


@dataclass
class Operation:
    tab_id: str
    paths: tuple[Path, ...]
    operation_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    state: str = "accepted"
    progress: str = "Preparing inputs…"
    lock: Any = field(default_factory=threading.RLock)
    task: asyncio.Task[Any] | None = None

    def report(self, text: str) -> None:
        with self.lock:
            self.progress = text

    def abort_before_start(self) -> None:
        # Atomic with execute's start: a queued wrapper may still run, but cannot touch inputs.
        with self.lock:
            if self.state == "accepted":
                self.state = "cancelled"
                self.cleanup()

    def cleanup(self) -> None:
        for path in self.paths:
            release_workspace(path.parent)

    def execute(self, callback: Callable[[], Any]) -> Any:
        with self.lock:
            if self.state != "accepted":
                return None
            self.state = "running"
        try:
            return callback()
        finally:
            with self.lock:
                self.cleanup()
                self.state = "finished"

    @property
    def live(self) -> bool:
        with self.lock:
            return self.state in {"accepted", "running"}


_operations: dict[str, Operation] = {}


def live_operation(tab: Any, tab_id: str) -> Operation | None:
    operation_id = tab.get("web_operation")
    operation = _operations.get(operation_id)
    if operation is not None and operation.tab_id == tab_id and operation.live:
        return operation
    # A disconnected tab's volatile storage can expire before a long worker finishes.
    operation = next((op for op in _operations.values() if op.tab_id == tab_id and op.live), None)
    if operation is not None:
        tab["web_operation"] = operation.operation_id
        return operation
    # Copied tabs cannot adopt/clear the source's live operation.
    if operation_id is not None:
        tab.pop("web_operation", None)
    return None


def accept_operation(tab: Any, tab_id: str, paths: tuple[Path, ...]) -> Operation:
    if live_operation(tab, tab_id):
        raise InputValidationError(
            "This tab already has a running operation; check Completed Results"
        )
    for operation_id, previous in list(_operations.items()):
        if not previous.live:
            _operations.pop(operation_id, None)
    operation = Operation(tab_id, paths)
    _operations[operation.operation_id] = operation
    tab["web_operation"] = operation.operation_id
    return operation


async def execute_operation(operation: Operation, callback: Callable[[], Any]) -> Any:
    async def wait() -> Any:
        try:
            result = await run.io_bound(operation.execute, callback)
            if result is None:
                operation.abort_before_start()
                raise InputValidationError(
                    "Wait interrupted; check Completed Results before resubmitting"
                )
            return result
        except BaseException:
            operation.abort_before_start()
            raise

    try:
        operation.task = asyncio.create_task(wait())
    except BaseException:
        operation.abort_before_start()
        raise
    # Consume eventual failure after a page has disconnected, without canceling the worker.
    operation.task.add_done_callback(lambda task: None if task.cancelled() else task.exception())
    return await asyncio.shield(operation.task)


def leave_warning(enabled: bool, client: Client | None = None) -> None:
    (client or ui.context.client).run_javascript(
        """window.crisprLeaveWarning ||= e => {e.preventDefault(); e.returnValue='';};
        window.removeEventListener('beforeunload', window.crisprLeaveWarning);"""
        + ("window.addEventListener('beforeunload', window.crisprLeaveWarning);" if enabled else "")
    )
