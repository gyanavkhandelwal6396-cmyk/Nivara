"""API-backed reconciliation outcome and required next actions."""

from pathlib import Path
import sys

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from dashboard.api_client import DashboardAPIError, get_api
from dashboard.auth_page import is_authenticated, render_login_page, render_sidebar_profile
from dashboard.components.navbar import apply_theme, render_top_navbar


st.set_page_config(page_title="Reconciliation | Nivara", layout="wide")
apply_theme()
if not is_authenticated():
    render_login_page()
    st.stop()

render_sidebar_profile()
render_top_navbar("Reconciliation", "Statement and supporting-record checks")
try:
    api = get_api()
    period = api.close_status().get("period")
    response = api.reconciliation(period) if period else {"reports": [], "count": 0, "clear_count": 0, "attention_count": 0}
except DashboardAPIError as exc:
    st.error(str(exc))
    st.stop()

reports = response["reports"]
if not reports:
    st.markdown("## No reconciliation results yet")
    st.caption("Reconciliation runs as part of a close after a statement is imported.")
    if st.button("Import statement", type="primary"):
        st.switch_page("pages/1_command_center.py")
    st.stop()

summary = st.columns(3)
summary[0].metric("Checks completed", response["count"])
summary[1].metric("Clear", response["clear_count"])
summary[2].metric("Needs attention", response["attention_count"])
if response["attention_count"]:
    st.warning(f"{response['attention_count']} reconciliation item{'s' if response['attention_count'] != 1 else ''} need follow-up before the close can be treated as complete.")

clear_statuses = {"MATCHED", "MATCHED_4WAY", "MICRO_VARIANCE"}
show = st.radio("Show", ["Needs attention", "All checks"], horizontal=True)
visible = [item for item in reports if item["status"] not in clear_statuses] if show == "Needs attention" else reports
if not visible:
    st.success("All available reconciliation checks are clear.")
    st.stop()
st.dataframe([
    {
        "Status": item["status"].replace("_", " ").title(),
        "Bank transaction": item["bank_transaction_id"],
        "Variance": f"₹{float(item['variance']):,.2f}",
        "Invoice": item.get("invoice") or "—",
        "PO / GRN": " / ".join(value for value in (item.get("purchase_order"), item.get("goods_receipt")) if value) or "—",
        "What to do": item["notes"],
    }
    for item in visible
], use_container_width=True, hide_index=True)
st.caption("Source: durable tenant close record")
