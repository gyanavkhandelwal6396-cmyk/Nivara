"""API-backed statement import, async close execution, and certification workflow."""

import hashlib
from datetime import date
from pathlib import Path
import sys

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from dashboard.api_client import DashboardAPIError, get_api
from dashboard.auth_page import get_logged_in_user, is_authenticated, render_login_page, render_sidebar_profile
from dashboard.components.navbar import apply_theme, render_top_navbar
from dashboard.components.state_machine_viz import get_close_guidance, get_close_progress_label, render_executive_stepper
from src.bank_parser import BankStatementParser


def _month_options(anchor: date):
    values = []
    for offset in range(-12, 13):
        total = anchor.year * 12 + (anchor.month - 1) + offset
        values.append(date(total // 12, total % 12 + 1, 1))
    return values


def _period_date(value: str) -> date:
    try:
        year, month = (int(part) for part in value.split("-", 1))
        return date(year, month, 1)
    except (AttributeError, TypeError, ValueError):
        return date.today().replace(day=1)


st.set_page_config(page_title="Close | Nivara", layout="wide")
apply_theme()
if not is_authenticated():
    render_login_page()
    st.stop()

render_sidebar_profile()
user = get_logged_in_user()
render_top_navbar("Close", "Import, validate, review, certify")
try:
    api = get_api()
    summary = api.summary()
    status = api.close_status()
except DashboardAPIError as exc:
    st.error(str(exc))
    st.caption("The dashboard intentionally does not keep a local financial-close copy. It needs the API to continue safely.")
    st.stop()

state = status["state"]
period = status.get("period") or summary.get("period") or "2026-08"
review_count = summary["metrics"]["pending_exceptions"]
st.caption(get_close_progress_label(state))
render_executive_stepper(state)
st.info(get_close_guidance(state, review_count))

known_task_id = st.session_state.get("close-task-id")
try:
    task_history = api.close_history()
except DashboardAPIError:
    task_history = []
active_task = next((task for task in task_history if task["status"] in ("PENDING", "RUNNING")), None)
task_id = known_task_id or (active_task["task_id"] if active_task else None)
if task_id:
    try:
        task = api.close_task(task_id)
        st.markdown("## Close in progress")
        st.progress(float(task.get("progress", 0.0)) / 100)
        st.caption(f"{task.get('progress', 0):.0f}% · {task.get('current_step', 'Working')}")
        if task["status"] == "COMPLETED":
            st.session_state.pop("close-task-id", None)
            st.success("Close completed and was saved to the tenant record.")
            st.rerun()
        elif task["status"] in ("FAILED", "CANCELLED"):
            st.error(task.get("error", "The close did not complete.") if task["status"] == "FAILED" else "Close cancelled. The last verified tenant state was restored.")
            if st.button("Retry close", type="primary"):
                retry = api.retry_close_task(task_id)
                st.session_state["close-task-id"] = retry["task_id"]
                st.rerun()
        else:
            refresh, cancel = st.columns(2)
            if refresh.button("Refresh progress"):
                st.rerun()
            if cancel.button("Cancel close"):
                api.cancel_close_task(task_id)
                st.rerun()
    except DashboardAPIError as exc:
        if known_task_id:
            st.session_state.pop("close-task-id", None)
            task_id = None
        st.error(str(exc))

month_options = _month_options(_period_date(period))
default_month = _period_date(period)
month_index = month_options.index(default_month) if default_month in month_options else 12
selected_month = st.selectbox("Close month", month_options, index=month_index, format_func=lambda value: value.strftime("%B %Y"))
selected_period = selected_month.strftime("%Y-%m")
locked = state in ("CERTIFIED", "LOCKED") and selected_period == period
if locked:
    st.error(f"{selected_month:%B %Y} is certified or locked and cannot be changed.")

st.markdown("## Import statement")
st.caption("Validated locally for an immediate preview, then uploaded to the tenant-scoped API record.")
uploaded = st.file_uploader("Bank statement", type=["csv", "xlsx", "xls"])
preview = []
if uploaded is not None:
    contents = uploaded.getvalue()
    fingerprint = hashlib.sha256(contents).hexdigest()
    if st.session_state.get("import-fingerprint") != fingerprint:
        try:
            st.session_state["import-preview"] = BankStatementParser().parse_file(contents, uploaded.name, company_id=user.company_id)
            st.session_state["import-fingerprint"] = fingerprint
            st.session_state.pop("import-error", None)
        except Exception as exc:
            st.session_state["import-preview"] = []
            st.session_state["import-error"] = str(exc)
    preview = st.session_state.get("import-preview", [])
    if st.session_state.get("import-error"):
        st.error("We could not read this file. Use a statement with date, narration/description, and debit or credit amounts.")
        st.caption(st.session_state["import-error"])
    elif preview:
        dates = [item.date for item in preview]
        keys = [(str(item.date), item.reference or "", item.particulars, str(item.amount.amount)) for item in preview]
        columns = st.columns(4)
        columns[0].metric("Transactions", len(preview))
        columns[1].metric("Date range", f"{min(dates):%d %b} – {max(dates):%d %b}")
        columns[2].metric("Possible duplicates", len(keys) - len(set(keys)))
        columns[3].metric("Outflow", f"₹{sum(float(item.amount.amount) for item in preview):,.0f}")
        st.success("Statement validated and ready to upload.")
        with st.expander("Preview first 10 transactions"):
            st.dataframe([{"Date": str(item.date), "Particulars": item.particulars, "Amount": f"₹{float(item.amount.amount):,.2f}"} for item in preview[:10]], use_container_width=True, hide_index=True)

can_run = user.role.value in ("ADMIN", "CFO", "CONTROLLER")
if not can_run:
    st.info("Your role can inspect the close but cannot import or run it.")
if st.button("Upload and run close", type="primary", disabled=not preview or not can_run or locked or bool(task_id)):
    try:
        with st.spinner("Uploading the statement to the durable tenant record…"):
            api.upload_statement(uploaded.name, uploaded.getvalue())
            queued = api.start_close(selected_period)
        st.session_state["close-task-id"] = queued["task_id"]
        st.success("Close queued. Progress is coming from the backend worker.")
        st.rerun()
    except DashboardAPIError as exc:
        st.error(str(exc))

if state == "READY_FOR_CERTIFICATION" and user.role.value in ("CFO", "ADMIN"):
    st.divider()
    st.markdown("## Certification")
    with st.popover("Certify period"):
        notes = st.text_area("Certification note", value="Close controls reviewed.", max_chars=500)
        confirmed = st.checkbox("I confirm this period is ready for certification.")
        if st.button("Confirm certification", type="primary", disabled=not confirmed):
            try:
                api.certify(user.full_name, notes)
                st.success("Period certified and persisted.")
                st.rerun()
            except DashboardAPIError as exc:
                st.error(str(exc))

if state == "CERTIFIED" and user.role.value in ("CFO", "ADMIN"):
    st.warning("This period is certified. Locking makes it permanently immutable.")
    with st.popover("Lock period"):
        confirmed = st.checkbox("I understand locking is permanent.")
        if st.button("Confirm permanent lock", disabled=not confirmed):
            try:
                api.lock(user.full_name)
                st.success("Period locked and persisted.")
                st.rerun()
            except DashboardAPIError as exc:
                st.error(str(exc))
