"""Real upload transport with deterministic publication and a paused snapshot handoff."""

import asyncio
import hashlib
import json
from pathlib import Path
from unittest.mock import patch

from nicegui import ui
from test_genomes import FakeAccessionFetcher, FakeIndexBuilder

from crispr_drawer import web_pages
from crispr_drawer.config import StorageConfig
from crispr_drawer.fasta import GenomeLimits
from crispr_drawer.genomes import GenomeRegistry
from crispr_drawer.web_app import register_pages
from crispr_drawer.web_io import configure_spool

storage = StorageConfig.from_environment()
configure_spool(storage)
registry = GenomeRegistry(
    storage, GenomeLimits(10, 10000, 1_100_000), FakeIndexBuilder(), FakeAccessionFetcher()
)
root = Path("/evidence")
original = registry.add_upload


def consume(identity, display, fasta, annotation=None):
    with (root / "consumed.jsonl").open("a") as output:
        output.write(
            json.dumps({"id": identity, "sha256": hashlib.sha256(fasta.read_bytes()).hexdigest()})
            + "\n"
        )
    return original(identity, display, fasta, annotation)


snapshot = web_pages.snapshot_file


async def paused_snapshot(event, limit, config):
    path = await snapshot(event, limit, config)
    if event.file.name == "replacement-finish.fa":
        (root / "snapshot-reached").write_text(
            "snapshot copied; HTTP may finish before its handler\n"
        )
        for _ in range(600):
            if (root / "snapshot-release").exists():
                break
            await asyncio.sleep(0.025)
        else:
            raise RuntimeError("Test snapshot release timed out")
    return path


registry.add_upload = consume
patch.object(GenomeRegistry, "from_environment", lambda: registry).start()
patch.object(web_pages, "snapshot_file", paused_snapshot).start()
register_pages()
ui.run(host="0.0.0.0", port=8501, show=False, reload=False)
