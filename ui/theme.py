"""Visual theme for the web app: warm paper, soft rounded cards, dark ink and an orange accent."""
from __future__ import annotations

import html

import streamlit as st

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Patrick+Hand&display=swap');
:root { --ink:#1a1613; --muted:#8b8177; --paper:#f3eee7; --card:#fffdfa; --accent:#ff6b35; }
html, body, .stApp, .stApp p, .stApp input, .stApp button, .stApp h1, .stApp h2, .stApp h3 {
    font-family:'Inter', system-ui, sans-serif; }
html, body, .stApp { color:var(--ink); }
.stApp { background:var(--paper); }
header[data-testid="stHeader"] { background:transparent; }
.block-container { padding:2rem 2rem 4rem; max-width:1240px; }

.brand { display:flex; align-items:center; gap:.7rem; font-size:1.15rem; font-weight:600; }
.brand svg { width:44px; height:44px; flex:none; }
.brand small { display:block; font-size:.8rem; font-weight:400; color:var(--muted); }

.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button,
[data-testid="stPopover"] button { border-radius:999px; font-weight:500; white-space:nowrap; }

/* search bar */
.st-key-searchbar { background:var(--card); border-radius:999px; padding:.55rem .65rem .55rem 1.1rem;
                    box-shadow:0 10px 30px rgba(60,40,20,.09); margin:.4rem 0 .4rem; }
.st-key-searchbar [data-testid="stTextInput"] div,
.st-key-searchbar [data-testid="stTextInput"] input { border-color:transparent; background:transparent; }
.st-key-searchbar [data-testid="stFormSubmitButton"] button { background:var(--ink); border-color:var(--ink);
                    color:#fff; padding-left:1.4rem; padding-right:1.4rem; }
.st-key-searchbar [data-testid="InputInstructions"] { display:none; }

/* graph */
.graph-card { background:var(--card); border-radius:28px; padding:1rem 1.2rem; overflow-x:auto; }
svg.pipeline { width:100%; min-width:760px; height:auto; display:block; }
svg.pipeline text { font-family:'Patrick Hand', 'Comic Sans MS', cursive; }
svg.pipeline text.tag { paint-order:stroke; stroke:var(--card); stroke-width:8px; stroke-linejoin:round; }
svg.pipeline .node.waiting { opacity:.6; }
svg.pipeline .node.skipped { opacity:.3; }
svg.pipeline .edge.idle { opacity:.4; }
svg.pipeline .halo { stroke-dasharray:14 9; animation:march .9s linear infinite; }
svg.pipeline .edge.active .line { animation:march .9s linear infinite; }
@keyframes march { to { stroke-dashoffset:-46; } }
@media (prefers-reduced-motion:reduce) { svg.pipeline .halo, svg.pipeline .edge.active .line { animation:none; } }

/* dashboard */
.overview { display:grid; grid-template-columns:1fr 1.5fr 1fr; gap:1rem; padding:1rem; border-radius:32px;
            background:radial-gradient(42% 58% at 50% 60%, #ffab63 0%, rgba(255,190,130,.75) 45%, transparent 100%),
                       radial-gradient(30% 45% at 68% 32%, rgba(244,160,160,.75), transparent 100%), #f9f5ef; }
.side { display:flex; flex-direction:column; gap:1rem; min-width:0; }
.tile { flex:1; display:flex; flex-direction:column; background:var(--card); border-radius:24px;
        padding:1.1rem 1.25rem; min-height:208px; }
.tile.warm { background:linear-gradient(150deg, #8a4a57 0%, #c4693f 50%, #f7a04b 100%); color:#fff; }
.tile-title { font-weight:500; }
.tile-value { font-size:2.5rem; font-weight:600; letter-spacing:-.04em; line-height:1.2; }
.tile-value small { font-size:1.1rem; font-weight:400; opacity:.55; letter-spacing:0; }
.chip { font-size:.75rem; font-weight:500; letter-spacing:0; background:#ffe6da; color:#d9480f;
        border-radius:999px; padding:.2rem .6rem; margin-left:.6rem; vertical-align:middle; }
.tile-chart { flex:1; display:flex; flex-direction:column; justify-content:flex-end; margin:.4rem 0 .6rem; }
.tile-chart svg { width:100%; height:auto; }
.tile-foot { display:flex; justify-content:space-between; gap:.6rem; font-size:.74rem; color:var(--muted); }
.tile-foot span { overflow:hidden; white-space:nowrap; text-overflow:ellipsis; }
.tile.warm .tile-foot { color:rgba(255,255,255,.85); }
.site { display:grid; grid-template-columns:1fr auto 1.4rem; gap:.5rem; align-items:center; font-size:.76rem;
        margin-top:.3rem; }
.site span { overflow:hidden; white-space:nowrap; text-overflow:ellipsis; }
.site b { display:flex; gap:3px; }
.site i { width:7px; height:7px; border-radius:50%; background:#d8d0c6; }
.site i.on { background:var(--accent); }
.site em { font-style:normal; text-align:right; color:var(--muted); }
.none { font-size:.8rem; color:var(--muted); margin:0; }
.centre { text-align:center; display:flex; flex-direction:column; min-width:0; }
.centre h2 { font-size:1.9rem; font-weight:600; letter-spacing:-.03em; padding:.8rem 0 0; margin:0; }
.centre p { font-size:.82rem; color:#5c534a; margin:.2rem 0 .6rem; }
.centre svg { width:100%; height:auto; margin:auto 0; }
.centre svg text { text-anchor:middle; fill:var(--ink); }
.dial-mark { font-size:11px; opacity:.6; }
.dial-label { font-size:17px; opacity:.75; }
.dial-score { font-size:84px; font-weight:600; letter-spacing:-4px; }
.dial-gain { font-size:13px; font-weight:500; }
.facts { display:grid; grid-template-columns:repeat(3, 1fr); padding:.4rem 0; }
.facts div + div { border-left:1px solid rgba(26,22,19,.12); }
.facts span { display:block; font-size:.72rem; color:#6e6359; }
.facts b { font-size:.95rem; font-weight:600; }

/* score history */
.history { background:var(--ink); color:#fff; border-radius:28px; padding:1.1rem 1.4rem .6rem; }
.history-head { display:flex; align-items:baseline; gap:1rem; }
.history .history-head h3 { color:#fff; font-size:1.4rem; font-weight:600; padding:0; margin:0; }
.history-head span { font-size:.78rem; color:#a89d91; }
.history svg { width:100%; height:auto; }
.history svg text { text-anchor:middle; }
.history .axis { font-size:12px; fill:#a89d91; }
.history .tag-text { font-size:12px; font-weight:600; fill:var(--ink); }

/* tabs as pills */
.stTabs [role="tablist"] { gap:.5rem; border:0; box-shadow:none; }
.stTabs [role="tab"] { background:var(--card); border-radius:999px; padding:.45rem 1.3rem; height:auto; }
.stTabs [role="tab"][aria-selected="true"] { background:var(--ink); }
.stTabs [role="tab"][aria-selected="true"] p { color:#fff; }
.stTabs { margin-top:.6rem; }
.stTabs .react-aria-SelectionIndicator, .stTabs [role="tablist"]::before, .stTabs [role="tablist"]::after,
.stTabs div:has(> [role="tablist"])::before, .stTabs div:has(> [role="tablist"])::after { display:none; }
.stTabs [role="tabpanel"] { background:var(--card); border-radius:28px; padding:1.4rem 1.8rem; margin-top:.6rem; }

@media (max-width:900px) {
  .overview { grid-template-columns:1fr; }
  .centre { order:-1; }
  .st-key-searchbar { border-radius:28px; padding:1rem; }
}
</style>
"""

LOGO = ('<svg viewBox="0 0 44 44"><circle cx="22" cy="22" r="22" fill="#1a1613"/>'
        '<path d="M15 29 L27 12 L31 15 L19 31 L14 32 Z" fill="none" stroke="#fff" stroke-width="2" '
        'stroke-linejoin="round"/><path d="M24 31 H31" stroke="#ff6b35" stroke-width="2.5" '
        'stroke-linecap="round"/></svg>')


def apply() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def esc(value) -> str:
    return html.escape(" ".join(str(value).split()))  # a blank line would end the HTML block


def draw(markup: str, target=st) -> None:
    """Show HTML with inline SVG. (st.html removes SVG, so this goes through Markdown.)"""
    target.markdown(markup, unsafe_allow_html=True)


def brand(title: str, subtitle: str) -> None:
    draw(f'<div class="brand">{LOGO}<div>{esc(title)}<small>{esc(subtitle)}</small></div></div>')
