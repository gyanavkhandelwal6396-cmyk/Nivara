"""Human-readable statutory filing summary."""

from pathlib import Path
import sys

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from dashboard.auth_page import is_authenticated, render_login_page, render_sidebar_profile
from dashboard.components.navbar import apply_theme, ensure_demo_agent_state, render_top_navbar


st.set_page_config(page_title="Reports | Nivara", layout="wide")
apply_theme()
if not is_authenticated():
    render_login_page()
    st.stop()

render_sidebar_profile()
agent = ensure_demo_agent_state()
render_top_navbar("Reports", "Statutory outputs")
report = agent.form_26q_report
if not report:
    st.markdown("## No statutory report yet")
    st.caption("Form 26Q preparation runs as part of a completed close.")
    st.stop()

left, right = st.columns(2)
left.metric("Form 26Q records", report.get("total_records", 0))
right.metric("TDS payable", f"₹{report.get('total_tds_payable', '0.00')}")

if report.get("by_section"):
    st.markdown("### TDS by section")
    st.dataframe(
        [{"Section": section, "TDS payable": f"₹{amount}"} for section, amount in report["by_section"].items()],
        use_container_width=True,
        hide_index=True,
    )

records = report.get("records", [])
if records:
    st.markdown("### Filing records")
    st.dataframe(
        [{"Vendor": row["vendor_name"], "Section": row["section"], "Gross payment": f"₹{row['gross_payment']}", "TDS": f"₹{row['tds_deducted']}", "Date": row["date"]} for row in records],
        use_container_width=True,
        hide_index=True,
    )
else:
    st.caption("No TDS filing records were produced for this period.")
