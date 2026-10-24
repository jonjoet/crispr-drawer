"""Shared familiar navigation and modest styling for both NiceGUI entrypoints."""

from nicegui import ui

PAGES = (
    ("Home", "/"),
    ("Genomes", "/genomes"),
    ("Guide Design", "/guides"),
    ("Guide Picker", "/picker"),
    ("Homarm", "/homarm"),
    ("Completed Results", "/results"),
)
CSS = """
body {color:#192333;background:white;font-family:system-ui,sans-serif;}
.nicegui-content {width:100%;max-width:1800px;margin:auto;padding:28px 32px;gap:16px;}
h1,.page-title {font-size:2.2rem;font-weight:700;margin:8px 0;}
.app-sidebar {background:#f4f5f7;color:#192333;}
.app-sidebar a {color:#263346;text-decoration:none;padding:10px 12px;border-radius:6px;}
.app-sidebar a[aria-current=page] {background:#fce8e6;color:#97241e;font-weight:600;}
.q-field--filled .q-field__control {background:#f3f4f6;}
button:focus-visible,a:focus-visible,input:focus-visible,[tabindex]:focus-visible {
 outline:3px solid #2563eb!important;outline-offset:2px;}
.q-btn {text-transform:none;}
.selection-toolbar {position:sticky;top:0;z-index:20;background:white;
 border-bottom:1px solid #ddd;padding:10px;}
.picker-layout {display:flex;flex-wrap:nowrap;width:100%;gap:20px;}
.target-rail {width:210px;flex-shrink:0;overflow-wrap:anywhere;}
.target-rail button {width:100%;white-space:normal;text-align:left;color:#263346;}
.target-rail button[aria-current=true] {background:#e9edf2;border-left:3px solid #C7362F;}
.picker-view {flex:1;min-width:0;}
.picker-grid {min-width:0;}
.picker-track {min-width:0;}
.nicegui-content.picker-page {gap:8px;padding-top:16px;padding-bottom:16px;}
.picker-page .page-title {margin:0;}
.picker-page .selection-toolbar {gap:4px;padding:6px 10px;}
.picker-page .selection-toolbar-row {gap:12px;align-items:center;}
.picker-page .selection-overview {flex:1;min-width:240px;overflow-wrap:anywhere;}
.picker-page .selection-actions {gap:8px;align-items:center;max-width:100%;}
.picker-page .picker-feedback {gap:4px 12px;}
.picker-page .picker-feedback>*+* {border-left:1px solid #d1d5db;padding-left:12px;}
.picker-page .picker-view {gap:8px;}
.picker-page .target-rail {gap:6px;}
.picker-page .q-tab-panel {padding:8px 0;}
.q-tab-panels,.q-tab-panel {width:100%;min-width:0;}
.q-tab-panel {padding:12px 0;}
.form-row {width:100%;align-items:end;}
.form-row>* {min-width:160px;flex:1;}
@media(max-width:1050px) {.nicegui-content {padding:20px 16px;}}
@media(max-width:850px) {
 .picker-layout {flex-wrap:wrap;}
 .target-rail {width:100%;display:flex;flex-direction:row;flex-wrap:wrap;}
 .target-rail button {width:auto;max-width:100%;}
 .picker-view {width:100%;flex-basis:100%;}
}
"""


def shell(active: str, title: str, caption: str = "", *, picker_only: bool = False) -> None:
    ui.colors(primary="#C7362F")
    ui.add_css(CSS)
    with (
        ui.left_drawer(value=None)
        .props("breakpoint=1100 bordered")
        .classes("app-sidebar") as drawer
    ):
        ui.label("The CRISPR Drawer").classes("text-xl font-bold mb-5")
        pages = (("Guide Picker", "/"),) if picker_only else PAGES
        for label, route in pages:
            ui.link(label, route).props(
                "aria-current=page" if route == active or picker_only else ""
            )

    def toggle() -> None:
        drawer.toggle()
        ui.run_javascript("setTimeout(()=>window.dispatchEvent(new Event('resize')),250)")

    ui.button("Navigation", icon="menu", on_click=toggle).props("flat color=dark")
    ui.label(title).classes("page-title")
    if caption:
        ui.label(caption).classes("text-gray-600")
