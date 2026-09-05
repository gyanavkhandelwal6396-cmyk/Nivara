"""Minimal authentication surface for the Nivara dashboard."""

from pathlib import Path
import sys

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from api.auth_models import UserPublic
from dashboard.api_client import DashboardAPI, DashboardAPIError


def is_authenticated() -> bool:
    return bool(st.session_state.get("current_user"))


def get_logged_in_user() -> UserPublic | None:
    return st.session_state.get("current_user")


def logout() -> None:
    st.session_state.clear()
    st.rerun()


def render_sidebar_profile() -> None:
    user = get_logged_in_user()
    if not user:
        return
    st.sidebar.caption(user.company_id)
    st.sidebar.write(user.full_name)
    st.sidebar.caption(user.role.value.title())
    if st.sidebar.button("Sign out", use_container_width=True):
        logout()


def render_login_page() -> None:
    st.markdown("# Nivara")
    st.caption("Financial close, with clear human control.")
    _, column, _ = st.columns([1, 1.1, 1])
    with column:
        with st.form("sign_in"):
            email = st.text_input("Work email", autocomplete="email")
            password = st.text_input("Password", type="password", autocomplete="current-password")
            submitted = st.form_submit_button("Sign in", type="primary", use_container_width=True)
        if submitted:
            try:
                tokens = DashboardAPI.login(email, password)
                user = UserPublic.model_validate(tokens["user"])
                st.session_state.current_user = user
                st.session_state.auth_token = tokens["access_token"]
                st.session_state.refresh_token = tokens["refresh_token"]
                st.rerun()
            except (DashboardAPIError, KeyError) as exc:
                st.error(str(exc))
