"""Secondary administrator settings page."""
from pathlib import Path
import sys
import streamlit as st
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
from dashboard.auth_page import get_logged_in_user, is_authenticated, render_login_page, render_sidebar_profile
from dashboard.components.navbar import apply_theme, ensure_demo_agent_state, render_top_navbar

st.set_page_config(page_title="Settings | Nivara", layout="wide")
apply_theme()
if not is_authenticated(): render_login_page(); st.stop()
render_sidebar_profile(); user = get_logged_in_user(); ensure_demo_agent_state(); render_top_navbar("Settings", "Secondary administration")
if user.role.value != "ADMIN": st.error("Administrator access is required."); st.stop()
st.caption("Tenant, user, and integration configuration belongs here. It is kept outside the normal close workflow.")
