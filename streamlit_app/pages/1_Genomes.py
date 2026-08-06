"""Ready-genome onboarding and inspection page."""

import streamlit as st

from crispr_drawer.ui import app_title
from streamlit_app.ui_pages import render_genomes

st.set_page_config(page_title=f"Genomes · {app_title()}", page_icon="🧬", layout="wide")
render_genomes()
