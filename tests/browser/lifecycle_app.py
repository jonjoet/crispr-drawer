"""Browser-only delayed provider; production operation/page code stays unchanged."""

import json
import time
from pathlib import Path
from unittest.mock import patch

from nicegui import ui
from test_genomes import FakeAccessionFetcher, FakeIndexBuilder

from crispr_drawer.config import StorageConfig
from crispr_drawer.fasta import GenomeLimits
from crispr_drawer.genomes import GenomeRegistry
from crispr_drawer.web_app import register_pages
from crispr_drawer.web_io import configure_spool

storage = StorageConfig.from_environment()
configure_spool(storage)
registry = GenomeRegistry(
    storage, GenomeLimits(10, 10000, 10000), FakeIndexBuilder(), FakeAccessionFetcher()
)
original = registry.add_upload
root = Path("/evidence")


def delayed(identity, display, fasta, annotation=None):
    marker = root / ("started-" + identity + ".json")
    marker.write_text(
        json.dumps({"fasta": str(fasta), "annotation": str(annotation) if annotation else None})
    )
    expires = time.monotonic() + 30
    while not (root / ("release-" + identity)).exists():
        if time.monotonic() > expires:
            raise RuntimeError("Test provider release timed out")
        assert fasta.exists(), "Running input was deleted"
        time.sleep(0.025)
    result = original(identity, display, fasta, annotation)
    (root / ("finished-" + identity)).write_text(str(result))
    return result


registry.add_upload = delayed
patch.object(GenomeRegistry, "from_environment", lambda: registry).start()
register_pages()
ui.run(host="0.0.0.0", port=8501, show=False, reload=False)
