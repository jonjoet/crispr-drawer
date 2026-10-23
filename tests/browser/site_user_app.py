"""Full-site user fixture: route and process setup use the production app."""
from nicegui import ui

from crispr_drawer.web_app import register_pages

register_pages()
ui.run(show=False, reload=False)
