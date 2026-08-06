"""Thin Streamlit entry point for The CRISPR Drawer."""

import streamlit as st

from crispr_drawer.ui import app_title

st.set_page_config(page_title=app_title(), page_icon="🧬", layout="wide")
st.title(app_title())
st.write(
    "One place for ready-genome onboarding, CHOPCHOP guide design, complete-donor Homarm, "
    "and validated result bundles."
)
st.warning(
    "Version 1 runs work synchronously in the submitting browser session. A disconnect or "
    "container restart can interrupt an active operation; it does not resume. Completed results "
    "are durable on the results volume."
)
st.info(
    "Use the pages in the sidebar. The application has no authentication, queue, database, "
    "scheduler, Docker socket, or online genome-deletion surface."
)
