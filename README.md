# MediCore Hospital Intelligence — NL2SQL Platform

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://python.org)
[![PostgreSQL 15](https://img.shields.io/badge/postgres-15-336791.svg)](https://postgresql.org)
[![Anthropic Claude](https://img.shields.io/badge/LLM-Claude%20Haiku-orange.svg)](https://anthropic.com)
[![LangFuse](https://img.shields.io/badge/observability-LangFuse-purple.svg)](https://langfuse.com)

A **production-grade Multi-Agent NL-to-SQL Platform** for MediCore Hospital (Sri Lanka). Hospital administrators type plain-English questions and receive live Plotly charts with AI-generated insights — no SQL required.

---

## 🏗️ Architecture

Three AI agents built with raw Python + Anthropic SDK (no LangChain/AutoGen):

```
User Query → [Intent Router] → [SQL Generator] ──→ [SQL Validator]
                                     ↑ retry(×3)         │
                                     └── error context ──┘
                                                          ↓
                              [Query Executor (read-only PostgreSQL)]
                                                          ↓
                              [Result Interpreter] → Chart + Insight
                                                          ↓
                              [Streamlit Dashboard]
```

See `report/engineering_report.md` for the full Mermaid diagram and trace analysis.

---

## 📋 Prerequisites

- Python 3.11+
- Docker Desktop (for PostgreSQL 15 + Redis via Docker Compose)
- [Anthropic API key](https://console.anthropic.com)
- [LangFuse account](https://cloud.langfuse.com) (free forever)

---

## 🚀 Setup

### 1. Configure Environment

```bash
cp .env.example .env
# Edit .env with:
#   ANTHROPIC_API_KEY=sk-ant-...
#   LANGFUSE_PUBLIC_KEY=pk-lf-...
#   LANGFUSE_SECRET_KEY=sk-lf-...
```

### 2. Start Database + Redis

```bash
docker compose up -d
# Postgres loads the 58MB MediCore dataset automatically (~30 seconds)
docker compose logs -f postgres   # watch for "database system is ready to accept connections"
```

### 3. Install Python Dependencies

```bash
pip install -r requirements.txt
```

---

## 🧪 Running the Tests

```bash
# Integration test suite — 10 queries (requires running Docker containers)
python tests/test_queries.py

# Unit tests (no DB required)
pytest tests/test_validator.py tests/test_rbac.py -v

# Rate limiter tests (requires Redis)
pytest tests/test_rate_limiter.py -v
```

---

## 📊 Running the Dashboard

```bash
# Full Streamlit UI — requires live DB + API key
streamlit run dashboard/app.py

# Standalone demo — no DB or API key needed (great for demos)
streamlit run dashboard/demo_standalone.py
```

Visit **http://localhost:8501** (main) or **http://localhost:8502** (demo)

### Chat Interface (Tab 1 — main dashboard)

- Type any hospital question in the chat bar at the bottom
- Or click a **Quick Query** in the sidebar to send it instantly
- Full conversation history persists — each query+answer stays visible
- Charts, AI insight, generated SQL, and raw data all embedded in the chat thread
- `🗑️ Clear Chat` resets the conversation

### Pre-Built Dashboard (Tab 2)

5 preset analytics panels: Revenue trend, Department admissions, Top doctors, Top diagnoses, Payment methods.

---

## 🐳 Docker Commands

```bash
make up         # Start all services
make down       # Stop everything
make logs       # Stream app logs
make test       # Run test suite in container
make shell      # Bash into app container
make db-shell   # psql into PostgreSQL
```

---

## 📁 Project Structure

```
mp04_medicore_nl2sql/
├── .env                          # Secrets (never commit)
├── .env.example                  # Template for reviewers
├── docker-compose.yml            # PostgreSQL + Redis + App
├── Dockerfile                    # Non-root, healthcheck
├── Makefile                      # Convenience targets
├── requirements.txt
│
├── db/
│   ├── medicore_data.sql         # 58MB — 12 tables, ~200k appointments
│   ├── schema_inspector.py       # Dynamic schema extractor
│   └── migrations/
│       └── 001_read_only_user.sql
│
├── agents/                       # Three NL2SQL agents (no frameworks)
│   ├── base_agent.py             # Abstract base with Anthropic wrapper
│   ├── intent_router.py          # Agent 1 — classifies queries
│   ├── sql_generator.py          # Agent 2 — generates PostgreSQL SELECT
│   ├── result_interpreter.py     # Agent 3 — chart spec + insight
│   └── fallback_agent.py         # Handles 3-retry failures gracefully
│
├── core/
│   ├── sql_validator.py          # Safety: blocks DROP/DELETE/UPDATE/etc.
│   ├── query_executor.py         # Read-only, 30s timeout, 1000-row cap
│   ├── chart_renderer.py         # Plotly bar/line/pie/table
│   └── pipeline.py               # Main orchestrator with retry loop
│
├── security/                     # 🏭 Production tier
│   ├── rbac.py                   # Role → table permissions
│   ├── auth.py                   # JWT creation/validation
│   ├── rate_limiter.py           # Redis token bucket
│   └── audit_logger.py           # HIPAA-style JSONL + DB logging
│
├── cache/
│   └── query_cache.py            # 🏭 Redis semantic cache
│
├── observability/
│   └── langfuse_tracer.py        # LangFuse SDK wrapper (no-op fallback)
│
├── dashboard/
│   ├── app.py                    # Main Streamlit UI — chat thread + pre-built analytics
│   ├── pre_built_dashboard.py    # 5 preset analytics panels
│   └── demo_standalone.py        # Offline demo — no DB required
│
├── traces/                       # JSON trace samples for submission
├── tests/
│   ├── test_queries.py           # 10-query integration test
│   ├── test_validator.py         # SQL validator unit tests
│   ├── test_rbac.py              # RBAC unit tests
│   └── test_rate_limiter.py      # Rate limiter integration tests
│
└── report/
    └── engineering_report.md
```

---

## ⚠️ Known Limitations

- **Synchronous pipeline**: The assignment-tier pipeline is synchronous. For high-traffic production use, deploy the async version (production tier).
- **Schema caching**: Schema is cached once at startup. If the DB schema changes, restart the app.
- **No user authentication in Streamlit**: The dashboard is not secured with login. Production deployments should add JWT middleware.
- **Rate limiting requires Redis**: Rate limiting is disabled (fail-open) when Redis is unreachable.

---

---

## 📄 PDF Engineering Report

```bash
# Generate the PDF report (requires reportlab)
python report/generate_report_pdf.py
# Output: report/MP04_MediCore_Engineering_Report.pdf
```

---

*Built for AEE Bootcamp — Mini Project 04 | MediCore Hospital NL2SQL Platform*  
*Model: `claude-haiku-4-5-20251001` | Cost estimate: ~$0.30 for full test suite*  
*Unit tests: 25 passed · 3 skipped (Redis) · 0 failed*
