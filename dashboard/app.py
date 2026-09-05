"""API-backed Nivara financial-close overview."""

from pathlib import Path
import sys

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dashboard.api_client import DashboardAPIError, get_api
from dashboard.auth_page import get_logged_in_user, is_authenticated, render_login_page, render_sidebar_profile
from dashboard.components.kpi_cards import render_stat_banner
from dashboard.components.navbar import apply_theme, render_top_navbar
from dashboard.components.state_machine_viz import get_close_progress_label


st.set_page_config(page_title="Nivara", layout="wide", initial_sidebar_state="expanded")
apply_theme()
if not is_authenticated():
    render_login_page()
    st.stop()

user = get_logged_in_user()
try:
    summary = get_api().summary()
except DashboardAPIError as exc:
    st.error(str(exc))
    st.caption("The overview uses the FastAPI tenant record rather than a browser-held controller state.")
    st.stop()

metrics = summary["metrics"]
pending = metrics["pending_exceptions"]
render_sidebar_profile()
with st.sidebar:
    st.divider()
    close_label = "Close · Ready" if summary["state"] == "READY_FOR_CERTIFICATION" else "Close"
    st.page_link("pages/1_command_center.py", label=close_label)
    st.page_link("pages/3_exception_queue.py", label=f"Review{f' ({pending})' if pending else ''}")
    st.page_link("pages/4_journal_ledger.py", label="Ledger")
    with st.expander("More"):
        st.page_link("pages/5_reconciliation.py", label="Reconciliation")
        st.page_link("pages/6_audit_explorer.py", label="Audit")
        st.page_link("pages/7_analytics.py", label="Analytics")
        st.page_link("pages/8_statutory_reports.py", label="Reports")
        st.page_link("pages/9_learning_loops.py", label="Learning")
    if user.role.value == "ADMIN":
        st.page_link("pages/0_admin_panel.py", label="Settings")

route_key = f"review-default:{summary['period']}"
if pending and not st.session_state.get(route_key):
    st.session_state[route_key] = True
    st.switch_page("pages/3_exception_queue.py")

render_top_navbar("Close overview", user.company_id)
if not metrics["total_transactions"]:
    st.markdown("## Start your first close")
    st.caption("Upload a statement, review the flagged items, then certify the completed period.")
    if st.button("Upload bank statement", type="primary"):
        st.switch_page("pages/1_command_center.py")
    st.caption("Upload statement → Review exceptions → Certify period")
    st.stop()

st.caption(get_close_progress_label(summary["state"]))
render_stat_banner([
    {"label": "Outflow", "value": f"₹{metrics['total_outflow_inr']:,.2f}"},
    {"label": "Needs review", "value": pending},
    {"label": "Audit status", "value": "Verified" if summary["governance"]["audit_chain_verified"] else "Attention"},
])
target = "pages/3_exception_queue.py" if pending else "pages/1_command_center.py"
label = f"Review {pending} item{'s' if pending != 1 else ''}" if pending else "Continue close"
if st.button(label, type="primary"):
    st.switch_page(target)
left, right = st.columns(2)
left.page_link("pages/4_journal_ledger.py", label="View ledger")
right.page_link("pages/5_reconciliation.py", label="View reconciliation")
