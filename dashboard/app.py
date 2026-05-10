"""MediCore Hospital Intelligence Dashboard - Streamlit web application.

Provides a persistent chat-thread NL2SQL interface (Tab 1) with full
conversation history, AI insights, and a pre-built analytics dashboard (Tab 2).

Run with:
    streamlit run dashboard/app.py
"""

import sys
import time
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).parent.parent))

# ─── Page Configuration ───────────────────────────────────────────────────────
st.set_page_config(
    page_title="MediCore Hospital Intelligence",
    page_icon="🏥",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ─── Custom CSS ───────────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');

html, body, [class*="css"] { font-family: 'Inter', sans-serif; }

.main-header {
    background: linear-gradient(135deg, #1a1a2e 0%, #16213e 50%, #0f3460 100%);
    padding: 1.5rem 2rem;
    border-radius: 12px;
    margin-bottom: 1rem;
    border: 1px solid rgba(108,142,255,0.2);
}
.main-header h1 { color: #e8f4f8; font-size: 1.8rem; font-weight: 700; margin: 0; }
.main-header p  { color: #a8c8d8; font-size: 0.9rem; margin-top: 0.35rem; }

/* Insight box below charts */
.insight-box {
    background: linear-gradient(135deg, #ebf5fb, #d6eaf8);
    border-left: 4px solid #2980b9;
    padding: 0.85rem 1rem;
    border-radius: 0 8px 8px 0;
    margin: 0.5rem 0;
    font-size: 0.9rem;
    color: #1a3a5c;
}

/* Trace pill row */
.trace-pills { margin: 0.4rem 0 0; display: flex; flex-wrap: wrap; gap: 0.3rem; }
.trace-pill {
    background: rgba(0,0,0,0.06);
    border: 1px solid rgba(0,0,0,0.1);
    border-radius: 20px;
    padding: 0.1rem 0.55rem;
    font-size: 0.72rem;
    color: #475569;
}

/* Welcome card */
.welcome-card {
    background: linear-gradient(135deg, #f0f4ff 0%, #e8f0fe 100%);
    border: 1px solid rgba(108,142,255,0.25);
    border-radius: 12px;
    padding: 1.5rem 2rem;
    margin: 1rem 0;
}
.welcome-card h3 { color: #1e3a8a; margin-top: 0; font-size: 1.1rem; }
.welcome-card p  { color: #475569; font-size: 0.9rem; margin-bottom: 0; }

/* Quick example chips in sidebar */
.sidebar-chip-label { font-size: 0.78rem; color: #94a3b8; margin-bottom: 0.3rem; }

/* Blocked / warning chat message styles */
.msg-blocked {
    background: #fff1f2; border-left: 4px solid #ef4444;
    padding: 0.75rem 1rem; border-radius: 0 8px 8px 0;
    font-size: 0.9rem; color: #7f1d1d;
}
.msg-warning {
    background: #fffbeb; border-left: 4px solid #f59e0b;
    padding: 0.75rem 1rem; border-radius: 0 8px 8px 0;
    font-size: 0.9rem; color: #78350f;
}
.msg-info {
    background: #eff6ff; border-left: 4px solid #3b82f6;
    padding: 0.75rem 1rem; border-radius: 0 8px 8px 0;
    font-size: 0.9rem; color: #1e3a8a;
}

/* Run button */
div[data-testid="stButton"] > button {
    background: linear-gradient(135deg, #0f3460, #16213e);
    color: white; border: none; border-radius: 8px;
    font-weight: 600; transition: transform 0.15s;
}
div[data-testid="stButton"] > button:hover { transform: translateY(-1px); }

/* History item */
.history-item {
    background: #f8f9fa; border-radius: 6px;
    padding: 0.4rem 0.7rem; margin: 0.2rem 0;
    font-size: 0.82rem; border-left: 3px solid #0f3460;
    color: #334155;
}
</style>
""", unsafe_allow_html=True)

# ─── Session State Init ───────────────────────────────────────────────────────
for key, default in [
    ("pipeline", None),
    ("renderer", None),
    ("db_connected", False),
    ("chat_messages", []),   # list of {"role": "user"|"assistant", ...}
    ("pending_query", None), # sidebar button → chat input bridge
]:
    if key not in st.session_state:
        st.session_state[key] = default


# ─── Pipeline Loader ─────────────────────────────────────────────────────────
@st.cache_resource(show_spinner="Connecting to MediCore database and loading schema…")
def load_pipeline():
    """Load and cache the NL2SQL pipeline (runs once per session)."""
    from core.chart_renderer import ChartRenderer
    from core.pipeline import NL2SQLPipeline
    return NL2SQLPipeline(), ChartRenderer()


# ─── Example Queries ─────────────────────────────────────────────────────────
EXAMPLE_QUERIES = [
    "How many patients are registered in total?",
    "What are the top 5 revenue-generating departments?",
    "Which doctors have the most appointments in December 2024?",
    "Show monthly total revenue for the year 2024",
    "What are the top 10 most common diagnoses?",
    "Which patients have unpaid invoices over LKR 50,000?",
    "Show the distribution of payment methods",
    "What is the average length of stay per department?",
    "Which specialties have the most lab orders?",
    "Show appointment no-show rate by doctor",
]

# ─── Sidebar ─────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## 🏥 MediCore")
    st.markdown("**Hospital Intelligence Dashboard**")
    st.divider()

    # DB connection
    try:
        pipeline_obj, renderer_obj = load_pipeline()
        st.session_state["pipeline"] = pipeline_obj
        st.session_state["renderer"] = renderer_obj
        st.session_state["db_connected"] = True
        st.success("🟢  Database Connected")
        st.caption(f"Schema: {len(pipeline_obj.valid_tables)} tables loaded")
    except Exception as exc:  # noqa: BLE001
        st.error("🔴  Database Disconnected")
        st.caption(str(exc)[:120])
        st.session_state["db_connected"] = False

    st.divider()

    # Quick example buttons → send directly to chat
    st.markdown('<p class="sidebar-chip-label">⚡ QUICK QUERIES - click to send</p>',
                unsafe_allow_html=True)
    for q in EXAMPLE_QUERIES:
        if st.button(q, key=f"ex_{q}", use_container_width=True):
            st.session_state["pending_query"] = q
            st.rerun()

    st.divider()

    # Clear chat
    if st.button("🗑️ Clear Chat", use_container_width=True, key="clear_chat_btn"):
        st.session_state["chat_messages"] = []
        st.rerun()

    # Recent history summary
    history = st.session_state["chat_messages"]
    user_msgs = [m for m in history if m["role"] == "user"]
    if user_msgs:
        st.markdown("**🕐 Recent**")
        for m in reversed(user_msgs[-5:]):
            icon = "✅" if m.get("success", True) else "❌"
            st.markdown(
                f'<div class="history-item">{icon} {m["content"][:42]}…</div>',
                unsafe_allow_html=True,
            )

    st.divider()
    st.caption("Built with Anthropic Claude · LangFuse · PostgreSQL")

# ─── MAIN TABS ────────────────────────────────────────────────────────────────
tab1, tab2 = st.tabs(["💬 Chat with MediCore", "📊 Pre-Built Dashboard"])

# ══════════════════════════════════════════════════════════════════════════════
# TAB 1 - Chat Interface
# ══════════════════════════════════════════════════════════════════════════════
with tab1:
    st.markdown("""
    <div class="main-header">
        <h1>🏥 MediCore Hospital Intelligence</h1>
        <p>Ask anything about patients, appointments, doctors, revenue, or diagnoses in plain English.</p>
    </div>
    """, unsafe_allow_html=True)

    # ── Welcome state ────────────────────────────────────────────────────────
    if not st.session_state["chat_messages"]:
        st.markdown("""
        <div class="welcome-card">
            <h3>👋 Welcome to MediCore AI</h3>
            <p>
                Type a question below or click one of the <strong>Quick Queries</strong>
                in the sidebar to get started.<br><br>
                Examples you can try:<br>
                &nbsp;&nbsp;• <em>"What are the top 5 revenue-generating departments?"</em><br>
                &nbsp;&nbsp;• <em>"Show monthly revenue for the past 12 months"</em><br>
                &nbsp;&nbsp;• <em>"Which doctors have the most appointments this month?"</em>
            </p>
        </div>
        """, unsafe_allow_html=True)

    # ── Render full chat history ──────────────────────────────────────────────
    for msg in st.session_state["chat_messages"]:
        if msg["role"] == "user":
            with st.chat_message("user"):
                st.markdown(msg["content"])

        else:  # assistant
            intent = msg.get("intent", "data_query")
            with st.chat_message("assistant", avatar="🏥"):
                if intent == "data_query" and msg.get("success"):
                    # Chart
                    if msg.get("fig") is not None:
                        import plotly.graph_objects as go
                        st.plotly_chart(msg["fig"], use_container_width=True,
                                        key=f"fig_{msg['_id']}")

                    # Insight
                    if msg.get("insight"):
                        st.markdown(
                            f'<div class="insight-box">💡 <strong>AI Insight:</strong> {msg["insight"]}</div>',
                            unsafe_allow_html=True,
                        )

                    # Metrics row
                    c1, c2, c3, c4 = st.columns(4)
                    c1.metric("Rows", msg.get("row_count", "—"))
                    c2.metric("SQL Attempts", msg.get("attempts", "—"))
                    c3.metric("Latency", msg.get("latency", "—"))
                    c4.metric("Chart", msg.get("chart_type", "—").title())

                    # Trace pills
                    if msg.get("trace_id"):
                        st.markdown(
                            f'<div class="trace-pills">'
                            f'<span class="trace-pill">trace: {msg["trace_id"][:12]}…</span>'
                            f'<span class="trace-pill">intent: data_query</span>'
                            f'</div>',
                            unsafe_allow_html=True,
                        )

                    # SQL + raw data expanders
                    with st.expander("📋 Generated SQL"):
                        st.code(msg.get("sql") or "N/A", language="sql")

                    if msg.get("df") is not None:
                        with st.expander(f"📊 Raw Data ({msg.get('row_count', 0)} rows)"):
                            import pandas as pd
                            st.dataframe(msg["df"], use_container_width=True)
                            if msg.get("truncated"):
                                st.warning("⚠️ Results capped at 1,000 rows.")

                elif intent == "ambiguous":
                    st.markdown(
                        f'<div class="msg-warning">🤔 <strong>Clarification needed:</strong> {msg["content"]}</div>',
                        unsafe_allow_html=True,
                    )
                elif intent == "dangerous":
                    st.markdown(
                        f'<div class="msg-blocked">🚫 <strong>Blocked:</strong> {msg["content"]}</div>',
                        unsafe_allow_html=True,
                    )
                elif intent == "out_of_scope":
                    st.markdown(
                        f'<div class="msg-info">ℹ️ <strong>Out of scope:</strong> {msg["content"]}</div>',
                        unsafe_allow_html=True,
                    )
                else:
                    # Generic failure
                    st.error(f"❌ {msg['content']}")
                    if msg.get("sql"):
                        with st.expander("Last SQL Attempt"):
                            st.code(msg["sql"], language="sql")

    # ── Chat input ───────────────────────────────────────────────────────────
    # Consume any pending query from sidebar buttons first
    if st.session_state["pending_query"]:
        user_input = st.session_state["pending_query"]
        st.session_state["pending_query"] = None
    else:
        user_input = st.chat_input(
            "Ask a hospital question… (e.g. Which doctors have the highest no-show rates?)",
            key="chat_main_input",
        )

    # ── Run pipeline on new input ─────────────────────────────────────────────
    if user_input and user_input.strip():
        query = user_input.strip()

        # Append user message
        st.session_state["chat_messages"].append({
            "role": "user",
            "content": query,
            "success": True,
        })

        if not st.session_state.get("db_connected"):
            st.session_state["chat_messages"].append({
                "role": "assistant",
                "intent": "error",
                "content": "Database is not connected. Check your .env and PostgreSQL service.",
                "success": False,
                "_id": str(time.time()),
            })
            st.rerun()

        # Run the pipeline
        pipeline = st.session_state["pipeline"]
        renderer = st.session_state["renderer"]

        with st.spinner("🤖 Routing intent → generating SQL → querying DB → interpreting results…"):
            t_start = time.perf_counter()
            result = pipeline.run(query)
            elapsed_ms = (time.perf_counter() - t_start) * 1000

        msg_id = str(time.time())

        if result.success and result.query_result and result.chart_spec:
            import pandas as pd
            fig = renderer.render(result.chart_spec, result.query_result.data)
            df  = pd.DataFrame(result.query_result.data)
            st.session_state["chat_messages"].append({
                "role": "assistant",
                "intent": "data_query",
                "success": True,
                "content": query,
                "fig": fig,
                "df": df,
                "insight": result.insight,
                "sql": result.generated_sql,
                "row_count": result.query_result.row_count,
                "truncated": result.query_result.truncated,
                "attempts": result.attempts,
                "latency": f"{elapsed_ms:.0f}ms",
                "chart_type": result.chart_spec.chart_type,
                "trace_id": result.trace_id,
                "_id": msg_id,
            })

        elif result.intent == "ambiguous":
            st.session_state["chat_messages"].append({
                "role": "assistant",
                "intent": "ambiguous",
                "content": result.error_message or "Could you clarify your question?",
                "_id": msg_id,
            })

        elif result.intent == "dangerous":
            st.session_state["chat_messages"].append({
                "role": "assistant",
                "intent": "dangerous",
                "content": result.error_message or "This request has been blocked.",
                "_id": msg_id,
            })

        elif result.intent == "out_of_scope":
            st.session_state["chat_messages"].append({
                "role": "assistant",
                "intent": "out_of_scope",
                "content": result.error_message or "That doesn't relate to hospital data.",
                "_id": msg_id,
            })

        else:
            # All retries failed
            st.session_state["chat_messages"].append({
                "role": "assistant",
                "intent": "error",
                "success": False,
                "content": (
                    f"Query failed after {result.attempts} attempt(s). "
                    f"{result.error_message or 'Unknown error.'}"
                ),
                "sql": result.generated_sql,
                "_id": msg_id,
            })

        st.rerun()

# ══════════════════════════════════════════════════════════════════════════════
# TAB 2 - Pre-Built Dashboard with Filters
# ══════════════════════════════════════════════════════════════════════════════
with tab2:
    from dashboard.pre_built_dashboard import ALL_DEPARTMENTS, AVAILABLE_YEARS, render_in_streamlit

    st.markdown("## 🏥 MediCore Pre-Built Hospital Analytics Dashboard")
    st.caption("Five automated analytics panels powered by the NL2SQL pipeline. Each chart is generated live from the database.")

    # ── Filter Bar ────────────────────────────────────────────────────────────
    st.markdown("### 🔍 Filters")
    f_col1, f_col2, f_col3 = st.columns([1, 2, 1])

    with f_col1:
        selected_year = st.selectbox(
            "📅 Year",
            options=AVAILABLE_YEARS,
            index=AVAILABLE_YEARS.index(2024),
            key="dash_year_filter",
            help="Filter all panels to this year's data",
        )

    with f_col2:
        selected_depts = st.multiselect(
            "🏬 Departments (leave empty = all)",
            options=ALL_DEPARTMENTS,
            default=[],
            key="dash_dept_filter",
            help="Narrow results to specific departments. Leave empty to include all.",
            placeholder="All departments…",
        )

    with f_col3:
        st.markdown("<br>", unsafe_allow_html=True)
        apply_clicked = st.button(
            "▶️ Apply Filters & Load",
            key="apply_filters_btn",
            use_container_width=True,
            type="primary",
        )
        refresh_clicked = st.button(
            "🔄 Refresh",
            key="refresh_panels_btn",
            use_container_width=True,
        )

    # Wipe cache when Apply or Refresh is clicked
    if apply_clicked or refresh_clicked:
        if "prebuilt_results" in st.session_state:
            del st.session_state["prebuilt_results"]
        if "prebuilt_cache_key" in st.session_state:
            del st.session_state["prebuilt_cache_key"]
        st.rerun()

    st.divider()

    # ── Active filter summary badge ───────────────────────────────────────────
    badge_parts = [f"📅 **{selected_year}**"]
    if selected_depts:
        badge_parts.append(f"🏬 **{', '.join(selected_depts[:3])}{'…' if len(selected_depts) > 3 else ''}**")
    else:
        badge_parts.append("🏬 **All Departments**")
    st.info("Active Filters: " + "  ·  ".join(badge_parts))

    # ── Render panels ─────────────────────────────────────────────────────────
    if st.session_state.get("db_connected"):
        render_in_streamlit(
            year=selected_year,
            departments=selected_depts,
        )
    else:
        st.error("❌ Connect to the database first (check .env and PostgreSQL).")

