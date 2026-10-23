"""NiceGUI user fixture startup; all UI code is the installed application."""

from nicegui import ui

from crispr_drawer.picker_app import register_pages

register_pages()
ui.run(show=False, reload=False)
