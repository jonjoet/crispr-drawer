"""Full NiceGUI site; Streamlit remains the default container command in Phase 3."""

from __future__ import annotations

import argparse

from nicegui import ui

from crispr_drawer.config import StorageConfig
from crispr_drawer.picker_app import register_picker_route, setup_application
from crispr_drawer.web_io import configure_spool
from crispr_drawer.web_pages import render_genomes, render_guides, render_homarm, render_results
from crispr_drawer.web_shell import PAGES, shell


def register_pages() -> None:
    setup_application()

    @ui.page("/")
    async def home() -> None:
        shell(
            "/",
            "The CRISPR Drawer",
            "Guide design, genome onboarding, and complete-donor Homarm workflows.",
        )
        ui.label("Prepare a genome, design guides, then pick and export your selection.")
        for label, route in PAGES[1:]:
            ui.link(label, route).classes("text-lg")
        ui.label(
            "Runs execute synchronously. Published results and saved selections persist. "
            "Unsaved drafts and uploads may be lost after restart. "
            "Work may finish after disconnect; check Completed Results before resubmitting."
        )

    @ui.page("/genomes")
    async def genomes() -> None:
        await ui.context.client.connected()
        await render_genomes()

    @ui.page("/guides")
    async def guides() -> None:
        await ui.context.client.connected()
        await render_guides()

    @ui.page("/homarm")
    async def homarm() -> None:
        await ui.context.client.connected()
        await render_homarm()

    @ui.page("/results")
    async def results() -> None:
        await ui.context.client.connected()
        await render_results()

    register_picker_route("/picker")


def main() -> int:
    parser = argparse.ArgumentParser(description="The CRISPR Drawer full NiceGUI site")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8502, type=int)
    args = parser.parse_args()
    configure_spool(StorageConfig.from_environment())
    register_pages()
    ui.run(host=args.host, port=args.port, show=False, reload=False)
    return 0


if __name__ == "__main__":
    main()
