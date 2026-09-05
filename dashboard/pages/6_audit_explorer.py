"""Compact proof view for the tenant audit chain."""

from pathlib import Path
import sys

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from dashboard.auth_page import is_authenticated, render_login_page, render_sidebar_profile
from dashboard.components.navbar import apply_theme, ensure_demo_agent_state, render_top_navbar


st.set_page_config(page_title="Audit | Nivara", layout="wide")
apply_theme()
if not is_authenticated():
    render_login_page()
    st.stop()

render_sidebar_profile()
agent = ensure_demo_agent_state()
render_top_navbar("Audit", "Verification detail")

try:
    verified = agent.audit.verify_chain()
except Exception:
    verified = False
blocks = agent.audit.get_all_blocks()
left, right = st.columns(2)
left.metric("Audit chain", "Verified" if verified else "Attention")
right.metric("Recorded events", len(blocks))

if not verified:
    st.error("The audit chain needs attention. Do not certify or lock this period until it is verified.")

st.markdown("### Recent events")
st.dataframe(
    [
        {"When": block.timestamp, "Action": block.action.replace("_", " ").title(), "Actor": block.actor, "Transaction": block.transaction_id or "—"}
        for block in blocks[-30:][::-1]
    ],
    use_container_width=True,
    hide_index=True,
)
if blocks:
    with st.expander("Chain proof"):
        st.caption("Current chain head")
        st.code(blocks[-1].block_hash, language=None)
