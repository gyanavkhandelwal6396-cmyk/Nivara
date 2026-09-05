"""API-backed prioritized review inbox."""

from pathlib import Path
import sys

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from dashboard.api_client import DashboardAPIError, get_api
from dashboard.auth_page import get_logged_in_user, is_authenticated, render_login_page, render_sidebar_profile
from dashboard.components.navbar import apply_theme, render_top_navbar
from src.taxonomy import taxonomy


def _priority(item: dict) -> float:
    materiality = min(float(item["amount"]) / 100_000, 20.0)
    uncertainty = max(0.0, 1.0 - float(item["final_score"])) * 10
    return materiality + uncertainty + float(item["risk_delta"]) * 10 + (3 if item.get("tax_notes") else 0)


st.set_page_config(page_title="Review | Nivara", layout="wide")
apply_theme()
if not is_authenticated():
    render_login_page()
    st.stop()

render_sidebar_profile()
user = get_logged_in_user()
render_top_navbar("Review", "Resolve what blocks this close")
try:
    api = get_api()
    response = api.exceptions()
except DashboardAPIError as exc:
    st.error(str(exc))
    st.stop()

pending = [item for item in response["exceptions"] if item["status"] == "EXCEPTION_QUEUE"]
if not pending:
    st.markdown("## Nothing needs review")
    st.caption("All available transactions have a recorded decision in the tenant close.")
    if st.button("Continue close", type="primary"):
        st.switch_page("pages/1_command_center.py")
    st.stop()

for item in pending:
    item["priority"] = _priority(item)
pending.sort(key=lambda item: (-item["priority"], -float(item["amount"]), item["vendor"]))
can_decide = user.role.value in ("ADMIN", "CFO", "CONTROLLER")
if not can_decide:
    st.info("You can inspect this queue, but only a Controller, CFO, or Administrator can make a decision.")

columns = st.columns(3)
columns[0].metric("Close blockers", len(pending))
columns[1].metric("Value awaiting decision", f"₹{sum(float(item['amount']) for item in pending):,.2f}")
columns[2].metric("Highest priority", pending[0]["vendor"])
st.caption("Prioritized by materiality, uncertainty, model risk, and tax attention.")

vendors = sorted({item["vendor"] for item in pending})
categories = sorted({item["category"] for item in pending})
filter_a, filter_b, filter_c = st.columns(3)
selected_vendors = filter_a.multiselect("Vendor", vendors, placeholder="All vendors")
selected_categories = filter_b.multiselect("Recommended category", categories, placeholder="All categories")
minimum_amount = filter_c.number_input("Minimum amount", min_value=0.0, value=0.0, step=10_000.0, format="%.0f")
visible = [item for item in pending if (not selected_vendors or item["vendor"] in selected_vendors) and (not selected_categories or item["category"] in selected_categories) and float(item["amount"]) >= minimum_amount]
if not visible:
    st.info("No review items match these filters.")
    st.stop()

left, right = st.columns([0.85, 1.35], gap="large")
with left:
    item_ids = [item["transaction_id"] for item in visible]
    if st.session_state.get("review-selected") not in item_ids:
        st.session_state["review-selected"] = item_ids[0]
    lookup = {item["transaction_id"]: item for item in visible}
    selected_id = st.radio("Items needing review", item_ids, key="review-selected", label_visibility="collapsed", format_func=lambda value: f"{lookup[value]['vendor']} · ₹{float(lookup[value]['amount']):,.0f}\n{lookup[value]['category']} · priority {lookup[value]['priority']:.1f}")

with right:
    item = lookup[selected_id]
    st.markdown(f"### {item['vendor']}")
    st.caption(f"{item.get('date') or 'Unknown date'} · ₹{float(item['amount']):,.2f}")
    st.write(item["particulars"] or "Transaction details are unavailable.")
    summary = st.columns(3)
    summary[0].metric("Recommended", item["category"])
    summary[1].metric("Model confidence", f"{float(item['final_score']):.0%}")
    summary[2].metric("Risk adjustment", f"{float(item['risk_delta']):.0%}")
    st.caption(f"GL {item['account_code']}")

    decision, evidence = st.tabs(["Decision", "Evidence"])
    with decision:
        if can_decide:
            approve, reclassify, block = st.columns(3)
            with approve:
                if st.button("Approve", type="primary", key=f"approve:{selected_id}"):
                    try:
                        api.approve_exception(selected_id, user.full_name)
                        st.success("Approved and posted to the durable ledger.")
                        st.rerun()
                    except DashboardAPIError as exc:
                        st.error(str(exc))
            with reclassify:
                with st.popover("Reclassify"):
                    options = list(taxonomy._categories)
                    index = options.index(item["category"]) if item["category"] in options else 0
                    category = st.selectbox("Category", options, index=index, key=f"category:{selected_id}")
                    account_code = taxonomy.resolve_category(category)
                    st.caption(f"GL {account_code}")
                    reason = st.text_area("Reason for correction", key=f"reason:{selected_id}", max_chars=500)
                    if st.button("Save correction", key=f"save:{selected_id}"):
                        if len(reason.strip()) < 3:
                            st.error("Give a short reason for the correction.")
                        else:
                            try:
                                api.override_exception(selected_id, category, account_code, reason, user.full_name)
                                st.success("Correction recorded and added to the learning dataset.")
                                st.rerun()
                            except DashboardAPIError as exc:
                                st.error(str(exc))
            with block:
                with st.popover("Block"):
                    st.caption("Blocking prevents posting and remains in the audit trail.")
                    reason = st.text_area("Reason for blocking", key=f"block-reason:{selected_id}", max_chars=500)
                    confirmed = st.checkbox("I understand this prevents posting.", key=f"confirm:{selected_id}")
                    if st.button("Confirm block", key=f"block:{selected_id}"):
                        if len(reason.strip()) < 3 or not confirmed:
                            st.error("Enter a reason and confirm the impact before blocking.")
                        else:
                            try:
                                api.reject_exception(selected_id, reason)
                                st.success("Transaction blocked and recorded in the audit trail.")
                                st.rerun()
                            except DashboardAPIError as exc:
                                st.error(str(exc))
        else:
            st.caption("Decision controls are unavailable for your role.")
    with evidence:
        if item.get("tax_notes"):
            st.markdown("**Tax attention**")
            st.write(item["tax_notes"])
        st.markdown("**Why this was flagged**")
        for note in item.get("why_chosen") or ["No additional evidence was recorded."]:
            st.write(f"- {note}")
