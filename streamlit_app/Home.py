"""Thin Streamlit entry point for The CRISPR Drawer."""

import streamlit as st

from crispr_drawer.ui import app_title

st.set_page_config(page_title=app_title(), page_icon="🧬", layout="wide")
st.title(app_title())
st.info("Milestone 0 scaffold: biological workflows are added behind reviewed library APIs.")
