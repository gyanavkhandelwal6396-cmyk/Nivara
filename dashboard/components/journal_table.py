"""Compatibility journal-table helper."""
import streamlit as st
def render_journal_table(journals, *_args, **_kwargs): st.dataframe(journals, use_container_width=True)
