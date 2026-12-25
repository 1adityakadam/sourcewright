"""Visual theme for the web app: neutral surfaces, soft cards, one blue accent."""
from __future__ import annotations

import html

import streamlit as st

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
:root { --ink:#16161a; --muted:#6b6b73; --surface:#f5f4f2; --accent:#3b5bdb; --positive:#1b7a46; }
html, body, .stApp { font-family:'Inter', system-ui, sans-serif; color:var(--ink); }
.block-container { padding:2.4rem 3rem 4rem; max-width:1280px; }
section[data-testid="stSidebar"] { background:#efeeec; }
.stButton > button, .stDownloadButton > button { border-radius:14px; font-weight:500; }
.brand { font-size:1.25rem; font-weight:700; letter-spacing:-.02em; margin-bottom:1rem; }
.page-title { font-size:2rem; font-weight:600; letter-spacing:-.02em; margin:0; }
.page-sub { color:var(--muted); margin:.25rem 0 1.4rem; }
.card { background:var(--surface); border-radius:20px; padding:1.1rem 1.3rem; margin-bottom:.6rem; }
.label { color:var(--muted); font-size:.85rem; }
.value { font-size:1.9rem; font-weight:600; letter-spacing:-.03em; }
.stage { display:flex; justify-content:space-between; gap:1rem; background:var(--surface);
         border-left:3px solid transparent; border-radius:14px; padding:.6rem 1rem; margin-bottom:.4rem; }
.stage span { color:var(--muted); font-size:.82rem; }
.stage.done { border-left-color:var(--positive); }
.stage.running { border-left-color:var(--accent); background:#e7ebfc; }
</style>
"""


def apply() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def esc(value) -> str:
    return html.escape(str(value))


def header(title: str, subtitle: str) -> None:
    st.markdown(f'<h1 class="page-title">{esc(title)}</h1><div class="page-sub">{esc(subtitle)}</div>',
                unsafe_allow_html=True)


def stats(items: list) -> None:
    for column, (label, value) in zip(st.columns(len(items)), items):
        column.markdown(f'<div class="card"><div class="label">{esc(label)}</div>'
                        f'<div class="value">{esc(value)}</div></div>', unsafe_allow_html=True)


def stage(name: str, note: str, status: str) -> str:
    return (f'<div class="stage {status}"><div><b>{esc(name)}</b><br><span>{esc(note)}</span></div>'
            f'<span>{esc(status)}</span></div>')
