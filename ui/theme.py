"""Visual theme for the web app: warm paper, soft rounded cards, dark ink and an orange accent."""
from __future__ import annotations

import html

import streamlit as st

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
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
.graph-card { background:#fff; color:#17191e; border:1px solid #e3e6ec; border-radius:14px; padding:1rem; }
.run-head { display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:.8rem 1.5rem;
            padding:0 .2rem .85rem; }
.run-name { min-width:0; flex:1 1 220px; }
.run-title { display:block; font-weight:600; line-height:1.35; overflow-wrap:anywhere; }
.run-meta { display:flex; align-items:center; gap:.55rem; font-size:.76rem; color:#667085; margin-top:.15rem;
            min-height:1.4rem; }
.run-chip { border:1px solid #b9d0fb; background:#eef5ff; color:#1d4ed8; border-radius:999px; padding:0 .6rem;
            font-weight:600; }
.run-chip.failed { border-color:#f2c0c0; background:#fff3f3; color:#b42323; }
.run-progress { flex:0 1 270px; font-size:.76rem; color:#475467; }
.run-track { display:block; height:5px; border-radius:3px; background:#e7eaf0; margin-top:.35rem; overflow:hidden; }
.run-track span { display:block; height:100%; background:#2563eb; }
.graph-canvas { border:1px solid #e3e6ec; border-radius:8px; padding:.7rem; overflow-x:auto;
                background-color:#fbfcfd; background-image:radial-gradient(#d3d8e1 1px, transparent 1.3px);
                background-size:16px 16px; }
.graph-badge { width:fit-content; margin:.5rem 0 0 auto; background:#fff; color:#1d4ed8; border:1px solid #2563eb;
               border-radius:6px; padding:.25rem .65rem; font-size:.76rem; font-weight:500; }
svg.pipeline { width:100%; min-width:760px; height:auto; display:block; }
svg.pipeline text { font-family:'Inter', system-ui, sans-serif; }
svg.pipeline .node.running { filter:drop-shadow(0 0 7px rgba(37,99,235,.45)); }
svg.pipeline .edge.active .line { animation:march .9s linear infinite; }
@keyframes march { to { stroke-dashoffset:-33; } }
@media (prefers-reduced-motion:reduce) { svg.pipeline .edge.active .line { animation:none; } }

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

/* loading: the old page stays sharp, and the button that was clicked shows a spinning circle */
.stApp [data-stale="true"] { opacity:1 !important; transition:none !important; }
/* The History panel is drawn outside .stApp, so the running state is looked up from the body. */
body:has(.stApp:not([data-test-script-state="notRunning"])) button[data-sw-busy]::after,
.stApp:not([data-test-script-state="notRunning"]) .st-key-searchbar button:disabled::after {
    content:""; flex:none; width:14px; height:14px; margin-left:.5rem; border-radius:50%;
    border:2px solid currentColor; border-right-color:transparent; animation:spin .7s linear infinite; }
@keyframes spin { to { transform:rotate(360deg); } }
[data-testid="stElementContainer"]:has(> [data-testid="stHtml"] script) { display:none; }  /* no gap for scripts */

/* while a run is going: the live draft beside the graph */
.block-container:has(.st-key-running) { max-width:1500px; }
.st-key-running svg.pipeline { min-width:0; }
/* The two panels share one top and one bottom: the graph sets the height and the draft scrolls inside it. */
.st-key-running [data-testid="stMarkdownContainer"]:has(> .graph-card) { margin-bottom:0; }
.st-key-running [data-testid="stLayoutWrapper"]:has(> .st-key-draftcard),
.st-key-running [data-testid="stLayoutWrapper"]:has(> .st-key-livedraft) {
    flex:1 1 0 !important; height:auto !important; min-height:0; }
.st-key-draftcard { flex:1 1 0; min-height:0; gap:0; background:#fff; border:1px solid #e3e6ec; border-radius:14px;
                    padding:1rem; }
.st-key-draftcard [data-testid="stMarkdownContainer"]:has(> .run-head) { margin-bottom:0; }
.st-key-livedraft { flex:1 1 0 !important; height:auto !important; min-height:0; background:#fbfcfd;
                    border:1px solid #e3e6ec; border-radius:8px; padding:.8rem 1rem; }
.st-key-livedraft h1 { font-size:1.2rem; padding:.2rem 0; }
.st-key-livedraft h2 { font-size:1.02rem; padding:.6rem 0 .1rem; }
.st-key-livedraft h3 { font-size:.95rem; }
.stApp .st-key-livedraft p, .st-key-livedraft li { font-size:.86rem; line-height:1.55; }

@media (max-width:900px) {
  .st-key-running [data-testid="stHorizontalBlock"] { flex-direction:column; }
  .st-key-running [data-testid="stColumn"] { width:100%; min-width:100%; }
  .st-key-running [data-testid="stLayoutWrapper"]:has(> .st-key-draftcard) { flex:0 0 440px !important; }
  .overview { grid-template-columns:1fr; }
  .centre { order:-1; }
  .st-key-searchbar { border-radius:28px; padding:1rem; }
}
</style>
"""

# Marks the clicked button, so the CSS above knows where to put the spinner. Installed once per page.
BUSY_JS = """<script>
(() => {
  if (window.sourcewrightBusy) return;
  window.sourcewrightBusy = true;
  const MARK = "data-sw-busy";
  const clear = () => document.querySelectorAll(`[${MARK}]`).forEach((b) => b.removeAttribute(MARK));
  const mark = (b) => {  // tabs, and Options, which opens without reloading, never get one
    if (!b || b.disabled || b.getAttribute("role") === "tab") return;
    if (b.closest(".st-key-searchbar") && !b.closest('[data-testid="stFormSubmitButton"]')) return;
    b.setAttribute(MARK, "");
  };
  document.addEventListener("pointerdown", clear, true);
  document.addEventListener("click", (e) => mark(e.target.closest("button")), true);
  document.addEventListener("keydown", (e) => {  // Enter in the topic box presses Generate
    if (e.key === "Enter" && e.target.closest(".st-key-searchbar input"))
      mark(document.querySelector('.st-key-searchbar [data-testid="stFormSubmitButton"] button'));
  }, true);
  new MutationObserver((changes) => {  // the page finished reloading
    if (changes.some((c) => c.oldValue !== "notRunning"
        && c.target.getAttribute("data-test-script-state") === "notRunning")) clear();
  }).observe(document.body, { subtree: true, attributeFilter: ["data-test-script-state"], attributeOldValue: true });
})();
</script>"""

LOGO = ('<svg viewBox="0 0 44 44"><circle cx="22" cy="22" r="22" fill="#1a1613"/>'
        '<path d="M15 29 L27 12 L31 15 L19 31 L14 32 Z" fill="none" stroke="#fff" stroke-width="2" '
        'stroke-linejoin="round"/><path d="M24 31 H31" stroke="#ff6b35" stroke-width="2.5" '
        'stroke-linecap="round"/></svg>')


def apply() -> None:
    st.markdown(CSS, unsafe_allow_html=True)
    st.html(BUSY_JS, unsafe_allow_javascript=True)


def esc(value) -> str:
    return html.escape(" ".join(str(value).split()))  # a blank line would end the HTML block


def draw(markup: str, target=st) -> None:
    """Show HTML with inline SVG. (st.html removes SVG, so this goes through Markdown.)"""
    target.markdown(markup, unsafe_allow_html=True)


def brand(title: str, subtitle: str) -> None:
    draw(f'<div class="brand">{LOGO}<div>{esc(title)}<small>{esc(subtitle)}</small></div></div>')
