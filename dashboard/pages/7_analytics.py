"""Quiet secondary spend insight for the active close."""

from collections import defaultdict
from pathlib import Path
import sys

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from dashboard.auth_page import is_authenticated, render_login_page, render_sidebar_profile
from dashboard.components.navbar import apply_theme, ensure_demo_agent_state, render_top_navbar


st.set_page_config(page_title="Analytics | Nivara", layout="wide")
apply_theme()
if not is_authenticated():
    render_login_page()
    st.stop()

render_sidebar_profile()
agent = ensure_demo_agent_state()
render_top_navbar("Analytics", "Spend overview for the active close")
if not agent.transactions:
    st.caption("Spend insights appear after a statement is imported.")
    st.stop()

spend = defaultdict(float)
for transaction in agent.transactions:
    if transaction.direction.value == "OUTFLOW":
        spend[transaction.vendor_canonical or transaction.vendor_raw or "Unknown vendor"] += float(transaction.amount.amount)
ranked = sorted(spend.items(), key=lambda item: item[1], reverse=True)
total = sum(spend.values())
summary_a, summary_b, summary_c = st.columns(3)
summary_a.metric("Outflow", f"₹{total:,.2f}")
summary_b.metric("Payees", len(spend))
summary_c.metric("Largest payee", ranked[0][0] if ranked else "—")

st.markdown("### Outflow by payee")
st.bar_chart({vendor: amount for vendor, amount in ranked[:12]})
st.caption("This view is informational; review decisions and the ledger remain the accounting record.")
