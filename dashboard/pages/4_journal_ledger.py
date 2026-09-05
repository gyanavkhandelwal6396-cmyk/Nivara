"""API-backed posted journal inspection."""

from pathlib import Path
import sys

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from dashboard.api_client import DashboardAPIError, get_api
from dashboard.auth_page import is_authenticated, render_login_page, render_sidebar_profile
from dashboard.components.navbar import apply_theme, render_top_navbar


st.set_page_config(page_title="Ledger | Nivara", layout="wide")
apply_theme()
if not is_authenticated():
    render_login_page()
    st.stop()

render_sidebar_profile()
render_top_navbar("Ledger", "Posted journals for the active period")
try:
    api = get_api()
    period = api.close_status().get("period")
    response = api.journals(period) if period else {"journals": []}
except DashboardAPIError as exc:
    st.error(str(exc))
    st.stop()

journals = response["journals"]
if not journals:
    st.markdown("## No posted journals")
    st.caption("Posted journals will appear here after review decisions are completed.")
    if st.button("Continue close", type="primary"):
        st.switch_page("pages/1_command_center.py")
    st.stop()

def _total(journal: dict) -> float:
    return sum(float(line["debit"]) for line in journal["lines"])


summary = st.columns(3)
summary[0].metric("Posted journals", len(journals))
summary[1].metric("Posted value", f"₹{sum(_total(journal) for journal in journals):,.2f}")
summary[2].metric("Reversals", sum(bool(journal["is_reversal"]) for journal in journals))
search = st.text_input("Find a journal", placeholder="Journal ID or narration")
visible = [journal for journal in journals if not search.strip() or search.lower() in journal["journal_id"].lower() or search.lower() in journal["narration"].lower()]
if not visible:
    st.info("No posted journals match that search.")
    st.stop()

lookup = {journal["journal_id"]: journal for journal in visible}
selected_id = st.selectbox("Journal", list(lookup), format_func=lambda value: f"{value} · {lookup[value]['date']} · ₹{_total(lookup[value]):,.2f}")
selected = lookup[selected_id]
st.markdown(f"### {selected_id}")
st.caption(f"{selected['date']} · {selected['narration']}")
st.dataframe(
    [{
        "Account": f"{line['account_code']} · {line['account_name']}",
        "Debit": f"₹{float(line['debit']):,.2f}" if float(line["debit"]) else "—",
        "Credit": f"₹{float(line['credit']):,.2f}" if float(line["credit"]) else "—",
        "Cost center": line.get("cost_center") or "—",
    } for line in selected["lines"]],
    use_container_width=True,
    hide_index=True,
)
st.caption(f"Balanced total: ₹{_total(selected):,.2f} · Source: tenant API record")
