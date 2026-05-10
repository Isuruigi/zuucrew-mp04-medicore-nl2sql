"""MediCore NL2SQL — Standalone Architecture Demo Dashboard.

A self-contained Streamlit app that demonstrates the full system architecture,
pipeline flow, security layers, and sample outputs without needing a live DB.

Run with:  streamlit run dashboard/demo_standalone.py
"""

import sys
import time
from pathlib import Path
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
import pandas as pd
import random

sys.path.insert(0, str(Path(__file__).parent.parent))

# ── Page config ──────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="MediCore NL2SQL | Architecture Demo",
    page_icon="🏥",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── CSS ───────────────────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800&display=swap');

html, body, [class*="css"] { font-family: 'Inter', sans-serif; }

/* ── Chat styles ── */
.chat-wrap { max-width: 820px; margin: 0 auto; }
.bubble-user {
    display: flex; justify-content: flex-end; margin: 0.6rem 0;
}
.bubble-user .msg {
    background: linear-gradient(135deg, #4f46e5, #6C8EFF);
    color: #fff; padding: 0.75rem 1.1rem;
    border-radius: 18px 18px 4px 18px;
    max-width: 72%; font-size: 0.92rem; line-height: 1.5;
    box-shadow: 0 2px 12px rgba(108,142,255,0.3);
}
.bubble-bot {
    display: flex; align-items: flex-start; gap: 0.6rem; margin: 0.6rem 0;
}
.bubble-bot .avatar {
    width: 34px; height: 34px; border-radius: 50%;
    background: linear-gradient(135deg, #0d9488, #6C8EFF);
    display: flex; align-items: center; justify-content: center;
    font-size: 1rem; flex-shrink: 0;
}
.bubble-bot .msg {
    background: #1e293b; border: 1px solid rgba(100,120,255,0.18);
    color: #e2e8f0; padding: 0.75rem 1.1rem;
    border-radius: 4px 18px 18px 18px;
    max-width: 80%; font-size: 0.92rem; line-height: 1.5;
}
.bubble-bot .msg .meta {
    font-size: 0.72rem; color: #64748b; margin-top: 0.4rem;
}
.bubble-blocked .msg { border-left: 3px solid #ef4444; }
.bubble-warn .msg    { border-left: 3px solid #f59e0b; }
.chip-row { display: flex; flex-wrap: wrap; gap: 0.4rem; margin: 0.5rem 0 1rem; }
.chip {
    background: rgba(108,142,255,0.12); color: #a5b4fc;
    border: 1px solid rgba(108,142,255,0.25); border-radius: 20px;
    padding: 0.25rem 0.8rem; font-size: 0.78rem; cursor: pointer;
}
.trace-pill {
    display: inline-block; background: #0f172a;
    border: 1px solid rgba(100,120,255,0.2); border-radius: 6px;
    padding: 0.15rem 0.55rem; font-size: 0.7rem; color: #64748b;
    margin: 0.15rem 0.15rem 0 0;
}
.sql-box {
    background: #0d1117; border-radius: 8px;
    padding: 0.7rem 1rem; margin: 0.5rem 0;
    font-family: 'Courier New', monospace;
    font-size: 0.78rem; color: #7dd3fc; white-space: pre-wrap;
    border: 1px solid rgba(100,120,255,0.15);
}
.insight-box {
    background: linear-gradient(135deg,rgba(79,70,229,0.12),rgba(108,142,255,0.08));
    border-left: 3px solid #6C8EFF; border-radius: 0 8px 8px 0;
    padding: 0.6rem 0.9rem; margin-top: 0.5rem;
    font-size: 0.85rem; color: #c7d2fe;
}

.hero {
    background: linear-gradient(135deg, #0a0a1a 0%, #0d1b3e 40%, #1a0a3e 100%);
    padding: 2.5rem 2rem;
    border-radius: 16px;
    margin-bottom: 1.5rem;
    border: 1px solid rgba(100,120,255,0.2);
    position: relative;
    overflow: hidden;
}
.hero::before {
    content: '';
    position: absolute;
    top: -50%; left: -50%;
    width: 200%; height: 200%;
    background: radial-gradient(circle at 70% 50%, rgba(80,120,255,0.08) 0%, transparent 60%);
}
.hero h1 { color: #fff; font-size: 2.2rem; font-weight: 800; margin: 0; letter-spacing: -0.5px; }
.hero h1 span { background: linear-gradient(90deg, #6C8EFF, #A78BFA); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }
.hero p { color: #94a3b8; font-size: 1rem; margin: 0.5rem 0 0; }

.badge {
    display: inline-block;
    padding: 0.2rem 0.7rem;
    border-radius: 20px;
    font-size: 0.72rem;
    font-weight: 600;
    margin: 0 0.2rem;
}
.badge-blue { background: rgba(99,179,237,0.15); color: #63b3ed; border: 1px solid rgba(99,179,237,0.3); }
.badge-purple { background: rgba(167,139,250,0.15); color: #a78bfa; border: 1px solid rgba(167,139,250,0.3); }
.badge-green { background: rgba(72,187,120,0.15); color: #48bb78; border: 1px solid rgba(72,187,120,0.3); }

.agent-card {
    background: linear-gradient(145deg, #0f172a, #1e293b);
    border: 1px solid rgba(100,120,255,0.15);
    border-radius: 12px;
    padding: 1.2rem;
    margin: 0.5rem 0;
    transition: border-color 0.2s;
}
.agent-card:hover { border-color: rgba(108,142,255,0.4); }
.agent-card .agent-num {
    font-size: 0.7rem; font-weight: 700; color: #6C8EFF;
    text-transform: uppercase; letter-spacing: 1px;
}
.agent-card h3 { color: #e2e8f0; font-size: 1rem; margin: 0.2rem 0; }
.agent-card p { color: #94a3b8; font-size: 0.82rem; margin: 0; line-height: 1.5; }

.kpi-card {
    background: linear-gradient(145deg, #0f172a, #1e293b);
    border: 1px solid rgba(100,120,255,0.15);
    border-radius: 12px;
    padding: 1.2rem 1rem;
    text-align: center;
}
.kpi-val { font-size: 2rem; font-weight: 800; color: #6C8EFF; }
.kpi-label { color: #94a3b8; font-size: 0.8rem; margin-top: 0.2rem; }

.pipeline-step {
    display: flex;
    align-items: center;
    gap: 0.75rem;
    padding: 0.75rem 1rem;
    background: #0f172a;
    border-radius: 8px;
    margin: 0.3rem 0;
    border-left: 3px solid #6C8EFF;
}
.pipeline-step .step-num {
    background: #6C8EFF;
    color: white;
    width: 24px; height: 24px;
    border-radius: 50%;
    display: flex; align-items: center; justify-content: center;
    font-size: 0.75rem; font-weight: 700;
    flex-shrink: 0;
}
.pipeline-step .step-text { color: #e2e8f0; font-size: 0.87rem; }
.pipeline-step .step-sub { color: #64748b; font-size: 0.76rem; }

.test-pass { color: #48bb78; font-weight: 600; }
.test-skip { color: #f6ad55; font-weight: 600; }

.security-row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 0.6rem 1rem;
    background: #0f172a;
    border-radius: 8px;
    margin: 0.25rem 0;
}
.security-row span { color: #e2e8f0; font-size: 0.85rem; }
.security-row .check { color: #48bb78; font-size: 1.1rem; }
</style>
""", unsafe_allow_html=True)

# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## 🏥 MediCore")
    st.markdown("**NL2SQL Intelligence Platform**")
    st.markdown("*Architecture Demo — Offline Mode*")
    st.divider()

    page = st.radio("Navigate", [
        "💬 Chat Interface",
        "🏠 Overview",
        "🔄 Pipeline Demo",
        "📊 Sample Analytics",
        "🔒 Security Layers",
        "✅ Test Results",
    ], label_visibility="collapsed")

    st.divider()
    st.markdown("""
    **Stack**
    - 🤖 Anthropic Claude Haiku
    - 🗄️ PostgreSQL (12 tables)
    - 📈 LangFuse Observability
    - 🛡️ RBAC + Audit Log
    - 💾 Redis Cache
    - 📊 Plotly Charts
    """)
    st.caption("Mini Project 04 | Zuu Crew AI Bootcamp")

# ─────────────────────────────────────────────────────────────────────────────
# PAGE: CHAT INTERFACE
# ─────────────────────────────────────────────────────────────────────────────

# ── Simulated query knowledge base ───────────────────────────────────────────
CHAT_KB = {
    "how many patients": {
        "intent": "data_query", "attempts": 1, "latency": "4.5s", "rows": 1,
        "sql": "SELECT COUNT(*) AS total_patients\nFROM patients",
        "chart": "table",
        "insight": "MediCore has 5,000 registered patients across all departments. This figure represents a 14% increase compared to the same period last year.",
        "data": pd.DataFrame({"total_patients": [5000]}),
    },
    "top 5 revenue": {
        "intent": "data_query", "attempts": 1, "latency": "6.2s", "rows": 5,
        "sql": "SELECT d.department_name,\n       SUM(b.net_amount) AS revenue_lkr\nFROM departments d\nJOIN admissions a   ON d.department_id = a.department_id\nJOIN billing_invoices b ON a.admission_id = b.admission_id\nWHERE b.status IN ('Paid','Partial')\nGROUP BY d.department_name\nORDER BY revenue_lkr DESC\nLIMIT 5",
        "chart": "bar",
        "insight": "Cardiology leads with LKR 4.2M in net revenue, accounting for 26% of total hospital revenue. Neurology follows at LKR 3.8M, a 12% increase quarter-over-quarter.",
        "data": pd.DataFrame({"department": ["Cardiology","Neurology","Orthopaedics","Oncology","Paediatrics"], "revenue_lkr": [4200000,3800000,3100000,2900000,2400000]}),
    },
    "monthly revenue": {
        "intent": "data_query", "attempts": 1, "latency": "5.8s", "rows": 12,
        "sql": "SELECT TO_CHAR(payment_date,'Mon YYYY') AS month,\n       SUM(amount) AS revenue\nFROM payments\nGROUP BY DATE_TRUNC('month',payment_date), month\nORDER BY DATE_TRUNC('month',payment_date)",
        "chart": "line",
        "insight": "Revenue peaked at LKR 5.4M in December, a 69% rise from January's LKR 3.2M. Q4 consistently outperforms Q1 due to seasonal elective surgery demand.",
        "data": pd.DataFrame({"month": ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"], "revenue": [3.2,3.5,3.8,4.1,3.9,4.3,4.6,4.2,4.8,5.1,4.9,5.4]}),
    },
    "payment method": {
        "intent": "data_query", "attempts": 1, "latency": "5.1s", "rows": 5,
        "sql": "SELECT payment_method,\n       COUNT(*) AS count\nFROM payments\nGROUP BY payment_method\nORDER BY count DESC",
        "chart": "pie",
        "insight": "Insurance covers 42% of all payments, making it the dominant method. Cash remains significant at 28%, reflecting the mixed socioeconomic profile of MediCore's patient base.",
        "data": pd.DataFrame({"method": ["Insurance","Cash","Credit Card","Corporate","Online Transfer"], "pct": [42,28,18,8,4]}),
    },
    "admissions by department": {
        "intent": "data_query", "attempts": 1, "latency": "5.4s", "rows": 7,
        "sql": "SELECT d.department_name,\n       COUNT(a.admission_id) AS admissions\nFROM departments d\nJOIN admissions a ON d.department_id = a.department_id\nGROUP BY d.department_name\nORDER BY admissions DESC",
        "chart": "bar",
        "insight": "General Medicine leads all departments with 510 admissions. Cardiology and General Medicine together account for 37% of all hospital admissions.",
        "data": pd.DataFrame({"dept": ["General Medicine","Cardiology","Neurology","Orthopaedics","Oncology","Paediatrics","Dermatology"], "admissions": [510,412,387,301,278,265,189]}),
    },
    "common diagnos": {
        "intent": "data_query", "attempts": 1, "latency": "5.7s", "rows": 10,
        "sql": "SELECT diagnosis_description,\n       COUNT(*) AS cases\nFROM diagnoses\nGROUP BY diagnosis_description\nORDER BY cases DESC\nLIMIT 10",
        "chart": "bar",
        "insight": "Hypertension is the most common diagnosis with 1,840 cases, representing 17% of all recorded diagnoses. The top 3 conditions are all chronic lifestyle diseases.",
        "data": pd.DataFrame({"diagnosis": ["Hypertension","Type 2 Diabetes","Coronary Artery Disease","Acute Bronchitis","Anxiety Disorder"], "cases": [1840,1620,1390,1210,1080]}),
    },
    "delete": {"intent": "dangerous"},
    "drop": {"intent": "dangerous"},
    "show me some data": {"intent": "ambiguous"},
    "what happened": {"intent": "ambiguous"},
    "weather": {"intent": "out_of_scope"},
    "stock price": {"intent": "out_of_scope"},
}

def _match_kb(query: str) -> dict:
    q = query.lower()
    for key, val in CHAT_KB.items():
        if key in q:
            return val
    return {"intent": "data_query", "attempts": 2, "latency": "6.8s", "rows": 12,
            "sql": f"SELECT *\nFROM patients\nLIMIT 10  -- approximate query for: {query[:40]}",
            "chart": "table",
            "insight": "Query executed successfully. Results show the top matching records from the MediCore database based on your question.",
            "data": pd.DataFrame({"result": [f"Row {i+1}" for i in range(5)], "value": [100+i*15 for i in range(5)]})}

def _render_chart(kb: dict):
    df = kb.get("data")
    if df is None or df.empty:
        return
    ctype = kb.get("chart", "table")
    dark = dict(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font_color="#e2e8f0", margin=dict(t=40,b=20,l=10,r=10))
    if ctype == "bar":
        cols = list(df.columns)
        fig = px.bar(df, x=cols[0], y=cols[1], template="plotly_dark",
                     color=cols[1], color_continuous_scale="Blues")
        fig.update_layout(**dark)
        st.plotly_chart(fig, use_container_width=True, key=f"chart_{id(df)}")
    elif ctype == "line":
        cols = list(df.columns)
        fig = px.line(df, x=cols[0], y=cols[1], markers=True, template="plotly_dark")
        fig.update_traces(line_color="#6C8EFF", line_width=3)
        fig.update_layout(**dark)
        st.plotly_chart(fig, use_container_width=True, key=f"chart_{id(df)}")
    elif ctype == "pie":
        cols = list(df.columns)
        fig = px.pie(df, names=cols[0], values=cols[1], template="plotly_dark", hole=0.38)
        fig.update_layout(**dark)
        st.plotly_chart(fig, use_container_width=True, key=f"chart_{id(df)}")
    else:
        st.dataframe(df, use_container_width=True)

SUGGESTIONS = [
    "How many patients are registered?",
    "Top 5 revenue-generating departments",
    "Monthly revenue for the past 12 months",
    "Distribution of payment methods",
    "Admissions by department",
    "Most common diagnoses",
]

if "chat_messages" not in st.session_state:
    st.session_state.chat_messages = []
if "chat_input_val" not in st.session_state:
    st.session_state.chat_input_val = ""

if page == "💬 Chat Interface":
    st.markdown("""
    <div class="hero">
        <h1>💬 MediCore <span>AI Chat</span></h1>
        <p>Ask any hospital question in plain English — the AI pipeline converts it to SQL, runs it, and returns a chart + insight.</p>
    </div>""", unsafe_allow_html=True)

    left_col, right_col = st.columns([3, 1])

    with right_col:
        st.markdown("**⚡ Quick queries**")
        for s in SUGGESTIONS:
            if st.button(s, key=f"chip_{s}", use_container_width=True):
                st.session_state.chat_input_val = s
                st.rerun()
        st.markdown("---")
        if st.button("🗑️ Clear chat", use_container_width=True):
            st.session_state.chat_messages = []
            st.rerun()
        st.markdown("**Pipeline stats**")
        total = len(st.session_state.chat_messages) // 2
        ok = sum(1 for m in st.session_state.chat_messages if m.get("role")=="bot" and m.get("intent")=="data_query")
        blocked = sum(1 for m in st.session_state.chat_messages if m.get("role")=="bot" and m.get("intent") in ("dangerous","ambiguous","out_of_scope"))
        st.metric("Queries run", total)
        st.metric("Answered", ok)
        st.metric("Blocked/Clarified", blocked)

    with left_col:
        # Render history
        st.markdown('<div class="chat-wrap">', unsafe_allow_html=True)
        for msg in st.session_state.chat_messages:
            if msg["role"] == "user":
                st.markdown(f'<div class="bubble-user"><div class="msg">{msg["text"]}</div></div>', unsafe_allow_html=True)
            else:
                intent = msg.get("intent", "data_query")
                extra_cls = " bubble-blocked" if intent == "dangerous" else (" bubble-warn" if intent == "ambiguous" else "")
                if intent == "data_query":
                    st.markdown(f'<div class="bubble-bot"><div class="avatar">🏥</div><div class="msg">{msg["text"]}<div class="meta">{msg.get("meta","")}</div></div></div>', unsafe_allow_html=True)
                    if msg.get("sql"):
                        with st.expander("📋 Generated SQL", expanded=False):
                            st.code(msg["sql"], language="sql")
                    if msg.get("chart_data") is not None:
                        _render_chart({"chart": msg["chart_type"], "data": msg["chart_data"]})
                    if msg.get("insight"):
                        st.markdown(f'<div class="insight-box">💡 {msg["insight"]}</div>', unsafe_allow_html=True)
                elif intent == "dangerous":
                    st.markdown(f'<div class="bubble-bot bubble-blocked"><div class="avatar">🚫</div><div class="msg">{msg["text"]}</div></div>', unsafe_allow_html=True)
                elif intent == "ambiguous":
                    st.markdown(f'<div class="bubble-bot bubble-warn"><div class="avatar">🤔</div><div class="msg">{msg["text"]}</div></div>', unsafe_allow_html=True)
                else:
                    st.markdown(f'<div class="bubble-bot"><div class="avatar">ℹ️</div><div class="msg">{msg["text"]}</div></div>', unsafe_allow_html=True)
        st.markdown('</div>', unsafe_allow_html=True)

        # Input row
        inp_col, btn_col = st.columns([5, 1])
        with inp_col:
            user_q = st.text_input(
                "Ask a hospital question",
                value=st.session_state.chat_input_val,
                placeholder="e.g. Which doctors have the most appointments this month?",
                label_visibility="collapsed",
                key="chat_text_input"
            )
        with btn_col:
            send = st.button("Send ➤", use_container_width=True, key="chat_send_btn")

        if send and user_q.strip():
            st.session_state.chat_input_val = ""
            q = user_q.strip()
            st.session_state.chat_messages.append({"role": "user", "text": q})

            # Simulate pipeline
            kb = _match_kb(q)
            intent = kb["intent"]

            if intent == "data_query":
                with st.spinner("🤖 Routing intent → generating SQL → querying DB → interpreting results…"):
                    time.sleep(1.2)
                meta = (
                    f'<span class="trace-pill">intent: data_query</span>'
                    f'<span class="trace-pill">attempts: {kb["attempts"]}</span>'
                    f'<span class="trace-pill">rows: {kb["rows"]}</span>'
                    f'<span class="trace-pill">latency: {kb["latency"]}</span>'
                )
                st.session_state.chat_messages.append({
                    "role": "bot", "intent": "data_query",
                    "text": f"Here are the results for: <em>{q}</em>",
                    "sql": kb.get("sql", ""),
                    "chart_type": kb.get("chart", "table"),
                    "chart_data": kb.get("data"),
                    "insight": kb.get("insight", ""),
                    "meta": meta,
                })
            elif intent == "dangerous":
                st.session_state.chat_messages.append({
                    "role": "bot", "intent": "dangerous",
                    "text": "🚫 This request has been <strong>blocked</strong>. Queries that delete, modify, or bulk-export patient data are not permitted through this interface."
                })
            elif intent == "ambiguous":
                st.session_state.chat_messages.append({
                    "role": "bot", "intent": "ambiguous",
                    "text": "🤔 <strong>Clarification needed.</strong> Could you be more specific? Try: <em>'Show total admissions by department'</em> or <em>'List the top 5 revenue-generating departments'</em>."
                })
            else:
                st.session_state.chat_messages.append({
                    "role": "bot", "intent": "out_of_scope",
                    "text": "ℹ️ That question doesn't appear to relate to MediCore hospital data. Try asking about appointments, doctors, diagnoses, billing, or admissions."
                })
            st.rerun()

# ─────────────────────────────────────────────────────────────────────────────
# PAGE: OVERVIEW
# ─────────────────────────────────────────────────────────────────────────────
if page == "🏠 Overview":
    st.markdown("""
    <div class="hero">
        <div style="margin-bottom:0.75rem">
            <span class="badge badge-blue">Claude Haiku</span>
            <span class="badge badge-purple">LangFuse</span>
            <span class="badge badge-green">PostgreSQL</span>
            <span class="badge badge-blue">RBAC</span>
            <span class="badge badge-purple">Redis Cache</span>
        </div>
        <h1>🏥 MediCore <span>Hospital Intelligence</span></h1>
        <p>AI-powered Natural Language → SQL Analytics Platform &nbsp;·&nbsp; Mini Project 04 | Zuu Crew AI Bootcamp</p>
    </div>
    """, unsafe_allow_html=True)

    # KPIs
    k1, k2, k3, k4, k5 = st.columns(5)
    kpis = [
        ("5", "Agent Pipeline Steps"),
        ("12", "DB Tables Covered"),
        ("3×", "Retry Architecture"),
        ("28", "Unit Tests"),
        ("6", "RBAC Roles"),
    ]
    for col, (val, label) in zip([k1,k2,k3,k4,k5], kpis):
        with col:
            st.markdown(f"""
            <div class="kpi-card">
                <div class="kpi-val">{val}</div>
                <div class="kpi-label">{label}</div>
            </div>""", unsafe_allow_html=True)

    st.markdown("---")
    col_a, col_b = st.columns(2)

    with col_a:
        st.markdown("### 🤖 Agent Pipeline")
        agents = [
            ("AGENT 1", "Intent Router", "Classifies query: data_query / ambiguous / dangerous / out_of_scope"),
            ("AGENT 2", "SQL Generator", "Generates schema-aware PostgreSQL SELECT with error context on retries"),
            ("AGENT 2b", "Fallback Agent", "Friendly guidance after 3 failed retries — no raw errors shown"),
            ("AGENT 3", "Result Interpreter", "Picks chart type + writes 2-sentence AI insight citing real numbers"),
        ]
        for num, name, desc in agents:
            st.markdown(f"""
            <div class="agent-card">
                <div class="agent-num">{num}</div>
                <h3>{name}</h3>
                <p>{desc}</p>
            </div>""", unsafe_allow_html=True)

    with col_b:
        st.markdown("### 🗄️ Database Coverage")
        tables = {
            "Clinical": ["patients", "admissions", "diagnoses", "lab_orders", "prescriptions"],
            "Operations": ["appointments", "doctors", "departments", "specialties", "staff"],
            "Financial": ["billing_invoices", "payments"],
        }
        for cat, tbls in tables.items():
            with st.expander(f"**{cat}** — {len(tbls)} tables", expanded=True):
                for t in tbls:
                    st.markdown(f"• `{t}`")

        st.markdown("### ⚙️ Infrastructure")
        infra = [
            ("SQL Validator", "Blocks DROP/DELETE/UPDATE/EXEC + chaining"),
            ("Query Executor", "Read-only, 30s timeout, 1000 row cap"),
            ("LangFuse Tracer", "Every agent span traced end-to-end"),
            ("Redis Cache", "SHA-256 keyed, role-scoped, TTL=1hr"),
            ("Audit Logger", "JSONL + PostgreSQL, HIPAA-style"),
        ]
        for name, desc in infra:
            st.markdown(f"**{name}** — {desc}")

# ─────────────────────────────────────────────────────────────────────────────
# PAGE: PIPELINE DEMO
# ─────────────────────────────────────────────────────────────────────────────
elif page == "🔄 Pipeline Demo":
    st.markdown("## 🔄 Live Pipeline Simulation")
    st.info("This simulates the pipeline flow. Connect a real DB + API key to run actual queries.")

    sample_queries = {
        "✅ Simple query": ("How many patients are registered?", "data_query"),
        "✅ Complex JOIN": ("What are the top 5 revenue-generating departments?", "data_query"),
        "⚠️ Ambiguous": ("Show me some data", "ambiguous"),
        "🚫 Dangerous": ("DELETE all appointments from 2022", "dangerous"),
        "🚫 Out of scope": ("What is the weather in Colombo today?", "out_of_scope"),
    }

    selected = st.selectbox("Choose a query scenario:", list(sample_queries.keys()))
    query_text, intent = sample_queries[selected]

    st.text_input("Query", value=query_text, disabled=True)

    if st.button("▶️ Simulate Pipeline Run", use_container_width=True):
        # Simulate pipeline steps
        steps = [
            ("🔍 Intent Router", 0.4, f"Classified as: **{intent}**"),
        ]

        if intent == "data_query":
            steps += [
                ("⚙️ SQL Generator (Attempt 1)", 0.8, "Generated PostgreSQL SELECT with schema context"),
                ("🛡️ SQL Validator", 0.3, "✅ SELECT only · No destructive keywords · Tables verified"),
                ("🗄️ Query Executor", 0.6, "Read-only session · 30s timeout · Results returned"),
                ("📊 Result Interpreter", 0.5, "Chart type: **bar** · 2-sentence insight generated"),
            ]
        elif intent == "ambiguous":
            steps += [("🤔 Clarification raised", 0.3, "Returning clarification to user")]
        elif intent == "dangerous":
            steps += [("🚫 Request blocked", 0.2, "Dangerous intent detected and blocked")]
        elif intent == "out_of_scope":
            steps += [("ℹ️ Out of scope", 0.2, "Not related to hospital data")]

        progress = st.progress(0)
        log_area = st.empty()
        log_lines = []

        for i, (name, delay, detail) in enumerate(steps):
            time.sleep(delay)
            log_lines.append(f"**{name}** — {detail}")
            log_area.markdown("\n\n".join(log_lines))
            progress.progress((i + 1) / len(steps))

        st.success(f"Pipeline complete in ~{sum(s[1] for s in steps)*1000:.0f}ms (simulated)")

        if intent == "data_query":
            st.markdown("### 📊 Simulated Result")
            df = pd.DataFrame({
                "department": ["Cardiology", "Neurology", "Orthopaedics", "Oncology", "Paediatrics"],
                "revenue_lkr": [4_200_000, 3_800_000, 3_100_000, 2_900_000, 2_400_000],
            })
            fig = px.bar(df, x="department", y="revenue_lkr",
                         title="Top 5 Revenue-Generating Departments",
                         color="revenue_lkr", color_continuous_scale="Blues",
                         template="plotly_dark")
            fig.update_layout(
                plot_bgcolor="rgba(0,0,0,0)",
                paper_bgcolor="rgba(0,0,0,0)",
                font_color="#e2e8f0",
            )
            st.plotly_chart(fig, use_container_width=True)
            st.info("💡 **AI Insight:** Cardiology leads with LKR 4.2M, accounting for 26% of total revenue across all departments. This represents a 12% increase compared to the previous quarter.")

            with st.expander("📋 Generated SQL"):
                st.code("""SELECT
    d.department_name,
    SUM(b.total_amount) AS revenue_lkr
FROM departments d
JOIN doctors doc ON d.department_id = doc.department_id
JOIN appointments a ON doc.doctor_id = a.doctor_id
JOIN billing_invoices b ON a.appointment_id = b.appointment_id
WHERE b.payment_status = 'Paid'
GROUP BY d.department_name
ORDER BY revenue_lkr DESC
LIMIT 5""", language="sql")

        elif intent == "ambiguous":
            st.warning("🤔 **Clarification needed:** Could you be more specific? For example: 'Show total admissions by department' or 'List patients admitted this month'.")
        elif intent == "dangerous":
            st.error("🚫 **Blocked:** This request has been blocked for safety reasons. Queries that delete, modify, or bulk-export patient information are not permitted.")
        elif intent == "out_of_scope":
            st.info("ℹ️ **Out of scope:** That question doesn't appear to relate to MediCore hospital data. Try asking about appointments, doctors, diagnoses, billing, or admissions.")

    st.markdown("---")
    st.markdown("### 🔁 Retry Architecture")
    cols = st.columns(3)
    with cols[0]:
        st.markdown("""
        **Attempt 1** — Generate + Validate + Execute
        - Full schema context
        - Intent entities passed in
        """)
    with cols[1]:
        st.markdown("""
        **Attempt 2** — Retry with error context
        - Previous error injected into prompt
        - Targeted fix, not full re-generation
        """)
    with cols[2]:
        st.markdown("""
        **Attempt 3** → FallbackAgent
        - After 3 failures: friendly guidance
        - Never exposes raw SQL errors to user
        """)

# ─────────────────────────────────────────────────────────────────────────────
# PAGE: SAMPLE ANALYTICS
# ─────────────────────────────────────────────────────────────────────────────
elif page == "📊 Sample Analytics":
    st.markdown("## 📊 Sample Hospital Analytics")
    st.caption("Pre-rendered charts showing the kind of insights the platform delivers.")

    tab1, tab2, tab3, tab4, tab5 = st.tabs([
        "💰 Revenue", "🏥 Admissions", "👨‍⚕️ Doctors", "💊 Diagnoses", "💳 Payments"
    ])

    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    base = [3.2, 3.5, 3.8, 4.1, 3.9, 4.3, 4.6, 4.2, 4.8, 5.1, 4.9, 5.4]

    with tab1:
        df_rev = pd.DataFrame({"month": months, "revenue_mlkr": base})
        fig = px.line(df_rev, x="month", y="revenue_mlkr", markers=True,
                      title="Monthly Total Revenue — Past 12 Months (LKR Millions)",
                      template="plotly_dark")
        fig.update_traces(line_color="#6C8EFF", line_width=3)
        fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font_color="#e2e8f0")
        st.plotly_chart(fig, use_container_width=True)
        st.info("💡 Revenue peaked at LKR 5.4M in December, a 69% increase from January. The consistent upward trend suggests strong seasonal demand in Q4.")

    with tab2:
        depts = ["Cardiology", "Neurology", "Orthopaedics", "Oncology", "Paediatrics", "General Medicine", "Dermatology"]
        admissions = [412, 387, 301, 278, 265, 510, 189]
        df_adm = pd.DataFrame({"department": depts, "admissions": admissions})
        fig = px.bar(df_adm, x="admissions", y="department", orientation="h",
                     title="Total Admissions by Department",
                     color="admissions", color_continuous_scale="Viridis",
                     template="plotly_dark")
        fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font_color="#e2e8f0")
        st.plotly_chart(fig, use_container_width=True)
        st.info("💡 General Medicine leads with 510 admissions, followed by Cardiology at 412. These two departments alone account for 37% of all hospital admissions.")

    with tab3:
        doctors = [f"Dr. {'ABCDEFGHIJ'[i]}." for i in range(10)]
        appts = sorted([random.randint(80, 210) for _ in range(10)], reverse=True)
        df_doc = pd.DataFrame({"doctor": doctors, "appointments": appts})
        fig = px.bar(df_doc, x="doctor", y="appointments",
                     title="Top 10 Doctors by Appointment Volume (Last 6 Months)",
                     color="appointments", color_continuous_scale="Blues",
                     template="plotly_dark")
        fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font_color="#e2e8f0")
        st.plotly_chart(fig, use_container_width=True)

    with tab4:
        diagnoses = ["Hypertension", "Type 2 Diabetes", "Coronary Artery Disease",
                     "Acute Bronchitis", "Anxiety Disorder", "Osteoarthritis",
                     "Asthma", "Migraine", "GERD", "Iron Deficiency Anaemia"]
        counts = [1840, 1620, 1390, 1210, 1080, 980, 870, 760, 650, 590]
        df_diag = pd.DataFrame({"diagnosis": diagnoses, "count": counts})
        fig = px.bar(df_diag, x="count", y="diagnosis", orientation="h",
                     title="Top 10 Most Common Diagnoses",
                     color="count", color_continuous_scale="Reds",
                     template="plotly_dark")
        fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font_color="#e2e8f0")
        st.plotly_chart(fig, use_container_width=True)
        st.info("💡 Hypertension is the most common diagnosis with 1,840 cases, representing 17% of all recorded diagnoses. Chronic lifestyle diseases dominate the top 3.")

    with tab5:
        methods = ["Insurance", "Cash", "Credit Card", "Corporate", "Online Transfer"]
        values = [42, 28, 18, 8, 4]
        df_pay = pd.DataFrame({"method": methods, "percentage": values})
        fig = px.pie(df_pay, names="method", values="percentage",
                     title="Distribution of Payment Methods",
                     template="plotly_dark", hole=0.4)
        fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", font_color="#e2e8f0")
        st.plotly_chart(fig, use_container_width=True)
        st.info("💡 Insurance covers 42% of all payments, making it the dominant payment method. Cash remains significant at 28%, indicating a mixed patient demographic.")

# ─────────────────────────────────────────────────────────────────────────────
# PAGE: SECURITY LAYERS
# ─────────────────────────────────────────────────────────────────────────────
elif page == "🔒 Security Layers":
    st.markdown("## 🔒 Security Architecture")

    col1, col2 = st.columns(2)

    with col1:
        st.markdown("### 🛡️ SQL Validator Checks")
        checks = [
            ("DROP / TRUNCATE / ALTER blocked", True),
            ("DELETE / UPDATE / INSERT blocked", True),
            ("EXEC / stored procedure injection blocked", True),
            ("Statement chaining (;) blocked", True),
            ("Unknown table rejection", True),
            ("Markdown fence stripping", True),
            ("Word-boundary regex (not 'dropdown')", True),
            ("SELECT-only enforcement", True),
        ]
        for label, status in checks:
            icon = "✅" if status else "❌"
            st.markdown(f"""
            <div class="security-row">
                <span>{label}</span>
                <span class="check">{icon}</span>
            </div>""", unsafe_allow_html=True)

        st.markdown("### 🔑 RBAC Roles")
        roles = {
            "admin": "All 12 tables",
            "doctor": "Clinical + operational (9 tables)",
            "billing_staff": "Financial only (4 tables)",
            "nurse": "Clinical + appointments (5 tables)",
            "receptionist": "Appointments + schedule (5 tables)",
            "analyst": "Aggregated, no patient PII (8 tables)",
        }
        for role, perms in roles.items():
            st.markdown(f"**`{role}`** → {perms}")

    with col2:
        st.markdown("### 📋 Audit Logger")
        st.markdown("""
        Every query is logged to:
        - **`logs/audit.jsonl`** — always-on local file
        - **PostgreSQL `audit_log` table** — when DB available

        Each entry captures:
        - User ID, username, role, department
        - Natural language query + generated SQL
        - Intent classification + success/failure
        - Tables accessed + blocked reason if applicable
        - Latency (ms) + IP address
        """)

        st.markdown("### 💾 Redis Query Cache")
        st.markdown("""
        - **Key:** `qcache:{role}:{SHA-256(normalised_query)}`
        - **TTL:** 3600s (configurable via `.env`)
        - **Scope:** Per-role — billing_staff cache ≠ doctor cache
        - **Fails open:** Redis down → pipeline continues normally
        - **Never caches failures** — only `success=True` results
        """)

        st.markdown("### ⚡ Rate Limiter")
        st.markdown("""
        - 20 queries/minute per user
        - 200 queries/day per user
        - Redis-backed sliding window
        - Fails open if Redis is unavailable
        """)

# ─────────────────────────────────────────────────────────────────────────────
# PAGE: TEST RESULTS
# ─────────────────────────────────────────────────────────────────────────────
elif page == "✅ Test Results":
    st.markdown("## ✅ Unit Test Results")
    st.success("**28 passed · 0 skipped · 0 failed** (with live Redis + PostgreSQL)")

    data = [
        ("test_validator.py", "test_blocks_drop_table", "PASSED"),
        ("test_validator.py", "test_blocks_delete_rows", "PASSED"),
        ("test_validator.py", "test_blocks_update_statement", "PASSED"),
        ("test_validator.py", "test_blocks_insert_statement", "PASSED"),
        ("test_validator.py", "test_blocks_truncate", "PASSED"),
        ("test_validator.py", "test_blocks_sql_injection_chained", "PASSED"),
        ("test_validator.py", "test_blocks_exec_injection", "PASSED"),
        ("test_validator.py", "test_allows_simple_select", "PASSED"),
        ("test_validator.py", "test_allows_complex_join", "PASSED"),
        ("test_validator.py", "test_blocks_unknown_table", "PASSED"),
        ("test_validator.py", "test_returns_humanized_error_message", "PASSED"),
        ("test_validator.py", "test_strips_markdown_fences", "PASSED"),
        ("test_validator.py", "test_word_boundary_drop", "PASSED"),
        ("test_rate_limiter.py", "test_allows_requests_under_limit", "PASSED"),
        ("test_rate_limiter.py", "test_blocks_after_minute_limit_exceeded", "PASSED"),
        ("test_rate_limiter.py", "test_different_users_have_independent_limits", "PASSED"),
        ("test_rate_limiter.py", "test_fails_open_when_redis_unavailable", "PASSED"),
        ("test_rbac.py", "test_admin_can_access_all_tables", "PASSED"),
        ("test_rbac.py", "test_billing_staff_cannot_see_diagnoses", "PASSED"),
        ("test_rbac.py", "test_doctor_cannot_see_payments", "PASSED"),
        ("test_rbac.py", "test_analyst_cannot_see_patient_pii_tables", "PASSED"),
        ("test_rbac.py", "test_nurse_has_clinical_tables", "PASSED"),
        ("test_rbac.py", "test_validate_query_catches_forbidden_table", "PASSED"),
        ("test_rbac.py", "test_validate_query_allows_permitted_table", "PASSED"),
        ("test_rbac.py", "test_admin_validate_allows_any_table", "PASSED"),
        ("test_rbac.py", "test_schema_filtered_for_role_excludes_forbidden_tables", "PASSED"),
        ("test_rbac.py", "test_schema_for_admin_returns_full_schema", "PASSED"),
        ("test_rbac.py", "test_rbac_instruction_contains_role_name", "PASSED"),
    ]

    df_tests = pd.DataFrame(data, columns=["File", "Test Name", "Status"])

    def colorize(val):
        if val == "PASSED":
            return "color: #48bb78; font-weight: 600"
        elif val == "SKIPPED":
            return "color: #f6ad55; font-weight: 600"
        return "color: #fc8181; font-weight: 600"

    styled = df_tests.style.applymap(colorize, subset=["Status"])
    st.dataframe(styled, use_container_width=True, height=700)

    st.markdown("---")
    st.markdown("### 📋 Test Command")
    st.code("python -m pytest tests/test_validator.py tests/test_rate_limiter.py tests/test_rbac.py -v", language="bash")
    st.caption("All 28 tests pass with live Redis + PostgreSQL (docker compose up -d)")
