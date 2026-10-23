"""Instrument pinned parser/framework spools while serving the production full-site routes."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from nicegui import ui
from nicegui.elements import upload_files
from starlette import formparsers

from crispr_drawer.config import StorageConfig
from crispr_drawer.web_app import register_pages
from crispr_drawer.web_io import configure_spool

spool = configure_spool(StorageConfig.from_environment())
trace = Path("/evidence/spool.jsonl")


def record(**values):
    with trace.open("a") as output:
        output.write(json.dumps(values) + "\n")


class TracedSpool(tempfile.SpooledTemporaryFile):
    def rollover(self):
        rolled = self._rolled
        super().rollover()
        if not rolled:
            record(kind="parser", path=os.readlink(f"/proc/self/fd/{self._file.fileno()}"))


formparsers.SpooledTemporaryFile = TracedSpool
original = upload_files.aiofiles.tempfile.NamedTemporaryFile


async def framework_copy(*args, **kwargs):
    file = await original(*args, **kwargs)
    record(kind="framework", path=str(file.name))
    return file


upload_files.aiofiles.tempfile.NamedTemporaryFile = framework_copy
record(
    kind="process",
    spool=str(spool),
    env={key: os.environ.get(key) for key in ("TMPDIR", "TEMP", "TMP")},
    child=json.loads(
        subprocess.check_output(
            [
                sys.executable,
                "-c",
                "import tempfile,os,json;print(json.dumps(dict(tempdir=tempfile.gettempdir(),"
                'TMPDIR=os.environ.get("TMPDIR"))))',
            ],
            text=True,
        )
    ),
)
register_pages()
ui.run(host="0.0.0.0", port=8501, show=False, reload=False)
