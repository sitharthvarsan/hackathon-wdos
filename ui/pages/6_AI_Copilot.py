"""
AI Copilot — conversational interface for workforce intelligence.
The AI explains, summarises, and answers. It does NOT rank or calculate.
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import streamlit as st
from ui._wdos import get_app, cached_chat, cached_briefing
from ui._components import inject_css, page_header

st.set_page_config(page_title="WDOS | AI Copilot", page_icon="🤖", layout="wide")
inject_css()

app = get_app()

# ── HEADER ───────────────────────────────────────────────────────────────────
page_header("AI Copilot",
            "Ask anything about your workforce · Powered by an LLM via OpenRouter",
            "🤖")
st.markdown("""
<div style="margin-top:-6px;margin-bottom:8px;padding:8px 12px;background:#faf5ff;border:1px solid #e9d5ff;border-radius:8px;font-size:12px;color:#7617A2">
  <b>How it works:</b> The AI explains and summarises using live WDOS data.
  It does <b>not</b> rank or score candidates — that is done by the deterministic engine.
  Think of this as your workforce advisor, not the decision maker.
</div>
""", unsafe_allow_html=True)

st.divider()

col_left, col_right = st.columns([2, 1])

with col_left:
    # ── CHAT INTERFACE ────────────────────────────────────────────────────────
    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []

    # Display history
    for msg in st.session_state.chat_history:
        if msg["role"] == "user":
            st.markdown(f"""<div style="display:flex;justify-content:flex-end;margin:8px 0">
              <div style="background:#7617A2;color:white;padding:10px 16px;border-radius:18px 18px 4px 18px;
                          max-width:80%;font-size:14px">{msg['content']}</div>
            </div>""", unsafe_allow_html=True)
        else:
            st.markdown(f"""<div style="display:flex;justify-content:flex-start;margin:8px 0">
              <div style="margin-right:8px;font-size:20px">🤖</div>
              <div style="background:#f9fafb;border:1px solid #e5e7eb;padding:12px 16px;
                          border-radius:4px 18px 18px 18px;max-width:85%;font-size:14px;
                          line-height:1.6;color:#111827">{msg['content']}</div>
            </div>""", unsafe_allow_html=True)

    # Input
    st.markdown("<div style='margin-top:12px'>", unsafe_allow_html=True)
    with st.form("chat_form", clear_on_submit=True):
        user_q = st.text_input(
            "Your question",
            placeholder="Ask anything — e.g. 'Why is the health score moderate?' or 'Can we take on Project Alpha?'",
            label_visibility="collapsed",
        )
        submitted = st.form_submit_button("Send →", type="primary", use_container_width=True)

    if submitted and user_q.strip():
        st.session_state.chat_history.append({"role": "user", "content": user_q})
        with st.spinner("AI is thinking... (may take up to 30s on first request)"):
            try:
                answer = app.chat(user_q.strip())  # bypass stale Streamlit cache
            except Exception as e:
                answer = f"Error: {e}"
        st.session_state.chat_history.append({"role": "assistant", "content": answer})
        st.rerun()

    if st.session_state.chat_history:
        if st.button("Clear conversation", type="secondary"):
            st.session_state.chat_history = []
            st.rerun()

with col_right:
    # ── PRESET QUESTIONS ──────────────────────────────────────────────────────
    st.markdown('<div class="sec">Quick Questions</div>', unsafe_allow_html=True)

    PRESETS = [
        # ── Practical examples the judges will recognise ──────────────────
        ("🧑 Why EMP816?",        "Why is EMP816 the top recommendation for the most urgent confirmed demand? Walk me through the evidence."),
        ("📊 Health Score",       "Explain the Decision Health Score — what does 69/100 mean, what are the four contributors, and what would move it above 75?"),
        ("🔴 Delivery Risk",      "Which projects are currently at the highest delivery risk and what specific dimension is failing — scope, schedule, quality, CSAT, or team?"),
        ("🧑‍💼 Hire 2 Engineers", "If we hired two additional Data Engineers right now, how would that change our capacity and which confirmed demands could we then cover?"),
        ("📋 Today's Decisions",  "Summarise all resourcing decisions made in today's session — who was assigned to what, and what revenue did that protect?"),
        # ── Strategic questions ───────────────────────────────────────────
        ("🏥 Overall Health",     "What is the current workforce health and what are the main concerns?"),
        ("📦 New Projects",       "Can we accept new projects this quarter? What is the capacity situation?"),
        ("⚠️ Biggest Risks",      "What are the biggest people risks this week and what should we do about them?"),
        ("💰 Revenue at Risk",    "Which clients are at risk due to staffing delays and how much revenue is affected?"),
        ("🔮 Forecast",           "Explain the staffing forecast — where do we expect shortages in the next 6 months?"),
        ("🎯 Leadership Actions", "What are the top 3 things leadership should prioritise this week?"),
    ]

    for label, question in PRESETS:
        if st.button(label, use_container_width=True, key=f"preset_{label}"):
            st.session_state.chat_history.append({"role": "user", "content": question})
            with st.spinner("AI is thinking... (may take up to 30s on first request)"):
                try:
                    answer = app.chat(question)  # bypass stale Streamlit cache
                except Exception as e:
                    answer = f"Error: {e}"
            st.session_state.chat_history.append({"role": "assistant", "content": answer})
            st.rerun()

    st.divider()

    # ── GENERATE FULL BRIEFING ────────────────────────────────────────────────
    st.markdown('<div class="sec">Executive Briefing</div>', unsafe_allow_html=True)
    st.caption("Generate a board-ready paragraph from today's live data.")
    if st.button("✨ Generate Weekly Briefing", use_container_width=True, type="primary"):
        with st.spinner("Drafting executive briefing... (may take up to 30s)"):
            try:
                briefing = app.generate_briefing()  # bypass stale cache
                st.session_state.chat_history.append({"role": "user", "content": "Generate the weekly executive briefing."})
                st.session_state.chat_history.append({"role": "assistant", "content": briefing})
                st.rerun()
            except Exception as e:
                st.error(f"Could not generate briefing: {e}")

    st.divider()

    # ── AI CAPABILITIES PANEL ─────────────────────────────────────────────────
    st.markdown('<div class="sec">What the AI Can Do</div>', unsafe_allow_html=True)
    st.markdown("""
    <div style="font-size:13px;color:#374151;line-height:1.8">
    ✅ Explain the health score<br>
    ✅ Summarise risk alerts<br>
    ✅ Interpret forecast gaps<br>
    ✅ Draft executive briefings<br>
    ✅ Answer workforce questions<br>
    ✅ Compare practice areas<br>
    </div>
    <div style="font-size:13px;color:#9ca3af;margin-top:8px;line-height:1.8">
    ❌ Rank or score candidates<br>
    ❌ Run optimisation<br>
    ❌ Make final decisions<br>
    <em>These are handled by the<br>deterministic WDOS engine.</em>
    </div>
    """, unsafe_allow_html=True)
