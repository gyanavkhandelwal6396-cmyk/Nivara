"""Compact metric components."""

from typing import Any, Dict, List
import streamlit as st


def render_stat_banner(items: List[Dict[str, Any]]) -> None:
    columns = st.columns(len(items))
    for column, item in zip(columns, items):
        with column:
            st.metric(item.get("label", ""), item.get("value", "—"), item.get("sub"))


def render_kpi_row(metrics: Dict[str, Any]) -> None:
    render_stat_banner([{"label": key, "value": value} for key, value in metrics.items()])


def status_badge(status: str) -> str:
    return status.replace("_", " ").title()


def render_html_badge(status: str) -> str:
    return f"<span class='status-badge'>{status_badge(status)}</span>"
