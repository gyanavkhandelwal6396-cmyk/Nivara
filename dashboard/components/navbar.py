"""Shared dashboard state and navigation primitives."""

from pathlib import Path
import sys
from html import escape

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from dashboard.auth_page import get_logged_in_user
from src.controller_agent import FinancialControllerAgent


def apply_theme() -> None:
    """Apply the shared visual system on every Streamlit page."""
    theme_path = Path(__file__).resolve().parent.parent / "styles" / "theme.css"
    if theme_path.exists():
        st.markdown(f"<style>{theme_path.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


def ensure_demo_agent_state() -> FinancialControllerAgent:
    """Return the tenant agent without injecting demo financial records."""
    user = get_logged_in_user()
    company_id = user.company_id if user else "demo_company"
    if st.session_state.get("current_company") != company_id or "agent" not in st.session_state:
        st.session_state.agent = FinancialControllerAgent(company_id=company_id)
        st.session_state.current_company = company_id
        st.session_state.setdefault("period", "2026-08")
    return st.session_state.agent


def render_top_navbar(title: str, subtitle: str | None = None) -> None:
    badge = escape(subtitle or "Financial close")
    st.markdown(
        "<div class='nivara-navbar'>"
        "<div class='nav-brand'><div>"
        "<div class='nav-brand-title'>Nivara</div>"
        "<div class='nav-brand-subtitle'>Financial close</div>"
        "</div></div>"
        f"<div class='nav-badge'>{badge}</div>"
        "</div>",
        unsafe_allow_html=True,
    )
    st.markdown(f"# {title}")


def render_empty_state(title: str, description: str, action_label: str = "Go to close") -> bool:
    st.markdown(f"## {title}")
    st.caption(description)
    return st.button(action_label, type="primary")
