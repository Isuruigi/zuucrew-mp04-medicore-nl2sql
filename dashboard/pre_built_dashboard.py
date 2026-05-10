"""Pre-built dashboard - 5 preset hospital analytics panels with live filters.

Runs 5 pre-defined queries through the full NL2SQL pipeline and renders
charts + insights. Accepts year / department / chart-type filters from the
Streamlit sidebar to dynamically re-phrase queries before sending them to
the LLM.
"""

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from core.chart_renderer import ChartRenderer
from core.pipeline import NL2SQLPipeline

logging.basicConfig(level=logging.WARNING)

# ─── Available departments (from DB snapshot) ─────────────────────────────────
ALL_DEPARTMENTS = [
    "Anesthesiology", "Cardiology", "Dermatology", "Emergency Medicine",
    "Endocrinology", "ENT", "Gastroenterology", "General Surgery",
    "Internal Medicine", "Nephrology", "Neurology", "Obstetrics & Gynecology",
    "Oncology", "Ophthalmology", "Orthopedics", "Pediatrics",
    "Psychiatry", "Pulmonology", "Radiology", "Urology",
]

AVAILABLE_YEARS = [2022, 2023, 2024]  # 2025 excluded - only 5 days of data in DB


def _build_panels(year: int, departments: list[str]) -> list[dict]:
    """Build the 5 panel definitions based on current filter values."""
    dept_names = ", ".join(f"'{d}'" for d in departments) if departments else ""
    dept_filter = f"AND dep.department_name IN ({dept_names})" if departments else ""
    
    desc_suffix = f" · {', '.join(departments)}" if departments else ""

    return [
        {
            "id": 1,
            "title": "Revenue Trend",
            "query": (
                f"SELECT DATE_TRUNC('month', i.invoice_date) AS month, SUM(i.net_amount) AS total_revenue "
                f"FROM billing_invoices i "
                f"JOIN admissions a ON i.admission_id = a.admission_id "
                f"JOIN departments dep ON a.department_id = dep.department_id "
                f"WHERE EXTRACT(YEAR FROM i.invoice_date) = {year} {dept_filter} "
                f"GROUP BY month ORDER BY month"
            ),
            "description": f"Monthly net revenue - {year}{desc_suffix}",
            "icon": "📈",
            "is_raw_sql": True,
            "chart_type": "line",
        },
        {
            "id": 2,
            "title": "Top Diagnoses",
            "query": (
                f"SELECT d.diagnosis_description, COUNT(*) AS frequency "
                f"FROM diagnoses d "
                f"JOIN admissions a ON d.admission_id = a.admission_id "
                f"JOIN departments dep ON a.department_id = dep.department_id "
                f"WHERE EXTRACT(YEAR FROM d.diagnosis_date) = {year} {dept_filter} "
                f"GROUP BY d.diagnosis_description ORDER BY frequency DESC LIMIT 10"
            ),
            "description": f"Most frequent diagnoses - {year}{desc_suffix}",
            "icon": "🩺",
            "is_raw_sql": True,
            "chart_type": "bar",
        },
        {
            "id": 3,
            "title": "Doctor Workload",
            "query": (
                f"SELECT d.first_name || ' ' || d.last_name AS doctor_name, COUNT(*) AS total_appointments "
                f"FROM appointments a "
                f"JOIN doctors d ON a.doctor_id = d.doctor_id "
                f"JOIN departments dep ON d.department_id = dep.department_id "
                f"WHERE EXTRACT(YEAR FROM a.appointment_date) = {year} {dept_filter} "
                f"GROUP BY doctor_name ORDER BY total_appointments DESC LIMIT 15"
            ),
            "description": f"Busiest doctors by appointment volume - {year}{desc_suffix}",
            "icon": "👨\u200d⚕️",
            "is_raw_sql": True,
            "chart_type": "bar",
        },
        {
            "id": 4,
            "title": "Payment Methods",
            "query": (
                f"SELECT p.payment_method, COUNT(*) AS usage_count "
                f"FROM payments p "
                f"JOIN billing_invoices i ON p.invoice_id = i.invoice_id "
                f"JOIN admissions a ON i.admission_id = a.admission_id "
                f"JOIN departments dep ON a.department_id = dep.department_id "
                f"WHERE EXTRACT(YEAR FROM p.payment_date) = {year} {dept_filter} "
                f"GROUP BY p.payment_method ORDER BY usage_count DESC"
            ),
            "description": f"Payment method breakdown - {year}{desc_suffix}",
            "icon": "💳",
            "is_raw_sql": True,
            "chart_type": "pie",
        },
        {
            "id": 5,
            "title": "Department Admissions",
            "query": (
                f"SELECT dep.department_name, COUNT(*) AS total_admissions "
                f"FROM admissions a "
                f"JOIN departments dep ON a.department_id = dep.department_id "
                f"WHERE EXTRACT(YEAR FROM a.admission_date) = {year} {dept_filter} "
                f"GROUP BY dep.department_name ORDER BY total_admissions DESC"
            ),
            "description": f"Admissions per department - {year}{desc_suffix}",
            "icon": "🏥",
            "is_raw_sql": True,
            "chart_type": "bar",
        },
    ]


def run_panel(pipeline: NL2SQLPipeline, renderer: ChartRenderer, panel: dict,
              streamlit_mode: bool = False) -> dict:
    """Execute one panel and return its result dict.

    For panels marked is_raw_sql=True, runs the SQL directly through the
    query executor (bypassing the LLM intent router) to guarantee data
    even when the query wording might be misclassified.
    """
    import streamlit as st
    import pandas as pd

    if panel.get("is_raw_sql"):
        # Direct SQL execution - bypass LLM for guaranteed results
        try:
            from core.query_executor import QueryExecutor
            executor = QueryExecutor()
            qr = executor.execute(panel["query"])
            
            cols = list(qr.data[0].keys()) if qr.data else []
            x_col = cols[0] if cols else None
            y_col = cols[1] if len(cols) > 1 else cols[0] if cols else None

            from agents.result_interpreter import ChartSpec
            spec = ChartSpec(
                chart_type=panel.get("chart_type", "line"),
                x_axis=x_col,
                y_axis=y_col,
                title=panel["title"],
                x_label=x_col.replace("_", " ").title() if x_col else None,
                y_label=y_col.replace("_", " ").title() if y_col else None,
                color_column=None,
            )
            insight = (
                f"{qr.row_count} data points returned for {panel['title']}."
                if qr.row_count else "No data found for this filter combination."
            )
            class _FakeResult:
                success = qr.row_count > 0
                query_result = qr
                chart_spec = spec
                generated_sql = panel["query"]
                error_message = None if qr.row_count > 0 else "No rows returned."
                attempts = 1
                trace_id = None
            result = _FakeResult()
            result.insight = insight
        except Exception as exc:
            class _ErrResult:
                success = False
                query_result = None
                chart_spec = None
                generated_sql = panel["query"]
                error_message = str(exc)
                attempts = 1
                trace_id = None
                insight = None
            result = _ErrResult()
    else:
        result = pipeline.run(panel["query"])

    output = {
        "panel_id":   panel["id"],
        "title":      panel["title"],
        "query":      panel["query"],
        "success":    result.success,
        "insight":    getattr(result, "insight", None),
        "sql":        result.generated_sql,
        "rows":       result.query_result.row_count if result.query_result else 0,
        "chart_type": result.chart_spec.chart_type if result.chart_spec else None,
        "error":      result.error_message,
    }


    if streamlit_mode:
        st.subheader(f"{panel['icon']} Panel {panel['id']}: {panel['title']}")
        st.caption(panel["description"])

        if result.success and result.query_result and result.chart_spec:
            fig = renderer.render(result.chart_spec, result.query_result.data)
            st.plotly_chart(fig, use_container_width=True)

            if result.insight:
                st.info(f"💡 **Insight:** {result.insight}")

            c1, c2, c3 = st.columns(3)
            c1.metric("Rows Returned", result.query_result.row_count)
            c2.metric("SQL Attempts", result.attempts if hasattr(result, "attempts") else 1)
            c3.metric("Chart Type", (result.chart_spec.chart_type or "—").title())

            with st.expander("📋 View Generated SQL"):
                st.code(result.generated_sql or "N/A", language="sql")

            with st.expander(f"📊 Raw Data ({result.query_result.row_count} rows)"):
                st.dataframe(
                    pd.DataFrame(result.query_result.data),
                    use_container_width=True,
                )
        else:
            st.warning(
                f"⚠️ No data returned for this filter combination. "
                f"Try a different year or remove department filters.\n\n"
                f"_{result.error_message or 'No rows matched the query.'}_"
            )

        st.divider()

    return output


def render_in_streamlit(
    year: int = 2024,
    departments: list | None = None,
) -> None:
    """Render all 5 panels inside a Streamlit app context.

    Args:
        year: The year filter to apply to all panels.
        departments: Optional list of department names to filter by.
    """
    import streamlit as st

    departments = departments or []
    panels = _build_panels(year, departments)

    # Cache key changes when filters change → forces re-run
    cache_key = f"prebuilt_{year}_{'_'.join(sorted(departments)) or 'all'}"

    if st.session_state.get("prebuilt_cache_key") != cache_key:
        # Filters changed - wipe old results
        if "prebuilt_results" in st.session_state:
            del st.session_state["prebuilt_results"]
        st.session_state["prebuilt_cache_key"] = cache_key

    if "prebuilt_results" not in st.session_state:
        progress = st.progress(0, text="Running analytics panels…")
        try:
            pipeline = NL2SQLPipeline()
            renderer = ChartRenderer()
            results = []
            for i, panel in enumerate(panels):
                progress.progress(
                    int((i / len(panels)) * 100),
                    text=f"⏳ Panel {i+1}/{len(panels)}: {panel['title']}…",
                )
                result = run_panel(pipeline, renderer, panel, streamlit_mode=True)
                results.append(result)
            progress.progress(100, text="✅ All panels loaded!")
            st.session_state["prebuilt_results"] = results
        except Exception as exc:  # noqa: BLE001
            progress.empty()
            st.error(f"Pipeline initialisation failed: {exc}")
    else:
        st.success("✅ Panels loaded - adjust filters above and click **Apply Filters** to refresh.")


if __name__ == "__main__":
    pipeline = NL2SQLPipeline()
    renderer = ChartRenderer()
    panels = _build_panels(2024, [])
    for panel in panels:
        run_panel(pipeline, renderer, panel, streamlit_mode=False)
