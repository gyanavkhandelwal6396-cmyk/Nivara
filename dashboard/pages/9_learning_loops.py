"""Quiet model-governance readiness view."""

from pathlib import Path
import sys

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from dashboard.auth_page import is_authenticated, render_login_page, render_sidebar_profile
from dashboard.components.navbar import apply_theme, ensure_demo_agent_state, render_top_navbar


TARGET_REVIEWED_CORRECTIONS = 500

st.set_page_config(page_title="Learning | Nivara", layout="wide")
apply_theme()
if not is_authenticated():
    render_login_page()
    st.stop()

render_sidebar_profile()
agent = ensure_demo_agent_state()
render_top_navbar("Learning", "Human-reviewed improvements")
stats = agent.learning.get_training_dataset_stats()
examples = int(stats["examples"])
remaining = max(0, TARGET_REVIEWED_CORRECTIONS - examples)
left, right = st.columns(2)
left.metric("Reviewed corrections", examples)
right.metric("Needed before model evaluation", remaining)
st.progress(min(examples / TARGET_REVIEWED_CORRECTIONS, 1.0), text=f"{examples} of {TARGET_REVIEWED_CORRECTIONS} reviewed corrections")
if remaining:
    st.caption("Only explicit human corrections count. Routine automatic decisions are never added without later review.")
else:
    st.success("The minimum review volume is available for the governed offline evaluation process.")
