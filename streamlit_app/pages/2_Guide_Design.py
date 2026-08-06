"""Pinned CHOPCHOP guide-design page."""

import streamlit as st

from crispr_drawer.ui import app_title
from streamlit_app.ui_pages import render_guides

st.set_page_config(page_title=f"Guide design · {app_title()}", page_icon="🧬", layout="wide")
render_guides()
