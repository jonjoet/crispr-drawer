"""Acceptance-only barriers around real I/O; never enabled by the product entrypoint."""

import os
import time
from pathlib import Path

from crispr_drawer import picker_app
from crispr_drawer.selections import SelectionStore

control = Path(os.environ["PICKER_TEST_CONTROLS"])
real_save, real_result = SelectionStore.save, SelectionStore.result
real_export = picker_app.table_download
real_scan = picker_app.scan_completed_guide_results


def barrier(kind):
    request = control / f"{kind}-request"
    if not request.exists() or request.read_text().strip() != "pause":
        return
    try:
        with (control / f"{kind}-claimed").open("x") as handle:
            handle.write("claimed\n")
    except FileExistsError:
        return
    (control / f"{kind}-reached").write_text("worker paused\n")
    deadline = time.monotonic() + 45
    while request.read_text().strip() == "pause" and time.monotonic() < deadline:
        time.sleep(0.025)


def save(self, *args, **kwargs):
    result = real_save(self, *args, **kwargs)
    barrier("save")
    return result


def result(self, *args, **kwargs):
    result = real_result(self, *args, **kwargs)
    barrier("load")
    return result


def export(*args, **kwargs):
    result = real_export(*args, **kwargs)
    barrier("export")
    return result


def scan(*args, **kwargs):
    barrier("refresh")
    return real_scan(*args, **kwargs)


SelectionStore.save = save
SelectionStore.result = result
picker_app.table_download = export
picker_app.scan_completed_guide_results = scan
picker_app.main()
