"""Real-browser feasibility harness; run only against a validated fixture copy."""

import os
from pathlib import Path

from nicegui import app, run, ui

from crispr_drawer.guide_results import load_guide_result
from crispr_drawer.picker import selection_overlay, track_options

app.add_static_file(
    url_path="/picker_track.js",
    local_file=Path(__import__("crispr_drawer").__file__).parent / "picker_track.js",
)


@ui.page("/")
async def page():
    ui.add_head_html('<script src="/picker_track.js"></script>')
    result = await run.io_bound(load_guide_result, Path(os.environ["GATE_RESULT"]))
    target = next(t for t in result.targets if t.target_id == "CGL_RS03670")
    options = track_options(result, target)
    chosen = set()
    label = ui.label("No picks").mark("picks")
    chart = (
        ui.echart(options, renderer="canvas").classes("w-full picker-track").style("height:700px")
    )
    chart.mark("track")

    def click(e):
        if e.args.get("seriesId") != "guides":
            return
        guide_id = e.args["data"]["guide_id"]
        if guide_id in chosen:
            chosen.remove(guide_id)
        else:
            chosen.add(guide_id)
        label.set_text(",".join(sorted(chosen)))
        chart.run_chart_method("setOption", selection_overlay(options, tuple(chosen)))

    chart.on("chart:click", click, ["seriesId", "data"])


ui.run(host="0.0.0.0", port=8501, reload=False, show=False)
