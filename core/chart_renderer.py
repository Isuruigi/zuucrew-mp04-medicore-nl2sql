"""Chart renderer — converts ChartSpec + data into Plotly/Matplotlib figures.

Supports bar, line, pie, and table chart types. Uses plotly.express as the
primary renderer with a matplotlib/seaborn fallback.
"""

import logging
from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from agents.result_interpreter import ChartSpec

logger = logging.getLogger(__name__)

_PLOTLY_TEMPLATE = "plotly_white"
_MAX_TABLE_ROWS = 20


class ChartRenderer:
    """Renders Plotly and Matplotlib charts from ChartSpec specifications.

    Converts the AI-chosen chart type, axes, and title into a fully-formed
    figure object. All charts have explicit titles, axis labels, and a clean
    white theme.
    """

    def render(
        self,
        chart_spec: ChartSpec,
        data: list[dict[str, Any]],
    ) -> go.Figure:
        """Render a Plotly figure from a ChartSpec and data list.

        Args:
            chart_spec: The chart specification from ResultInterpreterAgent.
            data: List of row dicts from QueryResult.data.

        Returns:
            A plotly Figure object ready for st.plotly_chart() or fig.show().
        """
        if not data:
            return self._empty_figure(chart_spec.title)

        df = pd.DataFrame(data)

        # Ensure numeric columns (like Decimals from DB) are treated as floats
        # so Plotly doesn't treat them as categorical strings on the y-axis
        for col in df.columns:
            try:
                df[col] = pd.to_numeric(df[col])
            except (ValueError, TypeError):
                pass

        # Single-value results (e.g. "How many patients?") => big metric card
        if len(df) == 1 and len(df.columns) <= 2:
            return self._metric_card(chart_spec, df)

        try:
            if chart_spec.chart_type == "bar" and chart_spec.x_axis and chart_spec.y_axis:
                return self._bar_chart(chart_spec, df)
            elif chart_spec.chart_type == "line" and chart_spec.x_axis and chart_spec.y_axis:
                return self._line_chart(chart_spec, df)
            elif chart_spec.chart_type == "pie" and chart_spec.x_axis and chart_spec.y_axis:
                return self._pie_chart(chart_spec, df)
            else:
                return self._table_chart(chart_spec, df)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Chart render failed (%s), falling back to table: %s", chart_spec.chart_type, exc)
            return self._table_chart(chart_spec, df)

    def render_matplotlib(
        self,
        chart_spec: ChartSpec,
        data: list[dict[str, Any]],
    ) -> Any:  # noqa: ANN401
        """Render a Matplotlib figure as a fallback renderer.

        Args:
            chart_spec: The chart specification.
            data: List of row dicts from QueryResult.data.

        Returns:
            A matplotlib.figure.Figure object.
        """
        import matplotlib.pyplot as plt
        import seaborn as sns

        if not data:
            fig, ax = plt.subplots(figsize=(8, 4))
            ax.text(0.5, 0.5, "No data", ha="center", va="center", fontsize=14)
            ax.set_title(chart_spec.title)
            return fig

        df = pd.DataFrame(data)
        for col in df.columns:
            try:
                df[col] = pd.to_numeric(df[col])
            except (ValueError, TypeError):
                pass
        fig, ax = plt.subplots(figsize=(10, 5))
        sns.set_theme(style="whitegrid")

        try:
            if chart_spec.chart_type == "bar":
                sns.barplot(data=df, x=chart_spec.x_axis, y=chart_spec.y_axis, ax=ax)
            elif chart_spec.chart_type == "line":
                sns.lineplot(data=df, x=chart_spec.x_axis, y=chart_spec.y_axis,
                             marker="o", ax=ax)
            elif chart_spec.chart_type == "pie":
                ax.pie(
                    df[chart_spec.y_axis],
                    labels=df[chart_spec.x_axis],
                    autopct="%1.1f%%",
                )
            else:
                ax.axis("off")
                table_data = df.head(_MAX_TABLE_ROWS)
                ax.table(
                    cellText=table_data.values,
                    colLabels=table_data.columns,
                    cellLoc="center",
                    loc="center",
                )

            ax.set_title(chart_spec.title, fontsize=13, fontweight="bold")
            if chart_spec.chart_type not in ("pie", "table"):
                ax.set_xlabel(chart_spec.x_label)
                ax.set_ylabel(chart_spec.y_label)
            plt.tight_layout()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Matplotlib render failed: %s", exc)

        return fig

    # ------------------------------------------------------------------
    # Private chart builders
    # ------------------------------------------------------------------

    @staticmethod
    def _truncate(text: str, max_len: int = 28) -> str:
        """Truncate long labels for axis readability."""
        if not isinstance(text, str):
            return str(text)
        return text if len(text) <= max_len else text[:max_len - 1] + "..."

    def _bar_chart(self, spec: ChartSpec, df: pd.DataFrame) -> go.Figure:
        """Build a Plotly bar chart.

        Args:
            spec: ChartSpec with axis and title info.
            df: DataFrame of query results.

        Returns:
            A Plotly bar Figure.
        """
        # Truncate long x-axis labels (e.g. diagnosis descriptions)
        if spec.x_axis and spec.x_axis in df.columns:
            df = df.copy()
            df[spec.x_axis] = df[spec.x_axis].apply(self._truncate)

        kwargs: dict[str, Any] = {
            "x": spec.x_axis,
            "y": spec.y_axis,
            "title": spec.title,
            "labels": {spec.x_axis: spec.x_label, spec.y_axis: spec.y_label},
            "template": _PLOTLY_TEMPLATE,
        }
        if spec.color_column and spec.color_column in df.columns:
            kwargs["color"] = spec.color_column

        fig = px.bar(df, **kwargs)
        fig.update_layout(
            xaxis_title=spec.x_label,
            yaxis_title=spec.y_label,
            title_font_size=16,
            margin=dict(b=140, l=80, r=30, t=60),
        )
        # Rotate x-axis labels for readability
        if len(df) > 5:
            fig.update_xaxes(tickangle=-40, tickfont_size=10)
        # Abbreviate large y-axis numbers (K, M)
        fig.update_yaxes(tickformat="~s")
        return fig

    def _line_chart(self, spec: ChartSpec, df: pd.DataFrame) -> go.Figure:
        """Build a Plotly line chart with markers.

        Args:
            spec: ChartSpec with axis and title info.
            df: DataFrame of query results.

        Returns:
            A Plotly line Figure.
        """
        kwargs: dict[str, Any] = {
            "x": spec.x_axis,
            "y": spec.y_axis,
            "title": spec.title,
            "markers": True,
            "labels": {spec.x_axis: spec.x_label, spec.y_axis: spec.y_label},
            "template": _PLOTLY_TEMPLATE,
        }
        if spec.color_column and spec.color_column in df.columns:
            kwargs["color"] = spec.color_column

        fig = px.line(df, **kwargs)
        fig.update_layout(
            xaxis_title=spec.x_label,
            yaxis_title=spec.y_label,
            title_font_size=16,
            margin=dict(b=80, l=80, r=30, t=60),
        )
        # Abbreviate large y-axis numbers (120M instead of 120000000)
        fig.update_yaxes(tickformat="~s")
        return fig

    def _pie_chart(self, spec: ChartSpec, df: pd.DataFrame) -> go.Figure:
        """Build a Plotly pie chart.

        Args:
            spec: ChartSpec with names/values columns.
            df: DataFrame of query results.

        Returns:
            A Plotly pie Figure.
        """
        fig = px.pie(
            df,
            names=spec.x_axis,
            values=spec.y_axis,
            title=spec.title,
            template=_PLOTLY_TEMPLATE,
            hole=0.3,  # donut style
        )
        fig.update_layout(
            title_font_size=16,
            margin=dict(b=30, l=30, r=30, t=60),
        )
        return fig

    def _metric_card(self, spec: ChartSpec, df: pd.DataFrame) -> go.Figure:
        """Render a single-value result as a large readable number.

        Used for queries like 'How many patients?' that return 1 row.
        """
        # Get the numeric value (last column) and optional label (first column)
        cols = list(df.columns)
        value = df.iloc[0, -1]  # last column is typically the number
        label = cols[-1].replace("_", " ").title()

        # Format large numbers nicely
        if isinstance(value, (int, float)):
            if abs(value) >= 1_000_000:
                display_val = f"{value:,.0f}"
            elif abs(value) >= 1_000:
                display_val = f"{value:,.0f}"
            else:
                display_val = f"{value:,.2f}" if isinstance(value, float) else str(value)
        else:
            display_val = str(value)

        fig = go.Figure()
        fig.add_annotation(
            text=f"<b style='font-size:48px; color:#3498DB'>{display_val}</b>",
            xref="paper", yref="paper",
            x=0.5, y=0.55, showarrow=False,
            font=dict(size=48, color="#3498DB"),
        )
        fig.add_annotation(
            text=f"<span style='font-size:16px; color:#95A5A6'>{label}</span>",
            xref="paper", yref="paper",
            x=0.5, y=0.3, showarrow=False,
            font=dict(size=16, color="#95A5A6"),
        )
        fig.update_layout(
            title=spec.title,
            title_font_size=16,
            template=_PLOTLY_TEMPLATE,
            height=250,
            xaxis=dict(visible=False),
            yaxis=dict(visible=False),
            margin=dict(t=50, l=20, r=20, b=20),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
        )
        return fig

    def _table_chart(self, spec: ChartSpec, df: pd.DataFrame) -> go.Figure:
        """Build a Plotly table showing the first MAX_TABLE_ROWS rows.

        Uses dark-mode-friendly colors that work in both light and dark themes.

        Args:
            spec: ChartSpec for title.
            df: DataFrame of query results.

        Returns:
            A Plotly table Figure.
        """
        display_df = df.head(_MAX_TABLE_ROWS)

        # Format column headers to be more readable
        header_labels = [
            col.replace("_", " ").title() for col in display_df.columns
        ]

        fig = go.Figure(
            data=[
                go.Table(
                    header=dict(
                        values=header_labels,
                        fill_color="#1a1a2e",
                        font=dict(color="white", size=13),
                        align="left",
                        line_color="#333",
                        height=35,
                    ),
                    cells=dict(
                        values=[display_df[col].tolist() for col in display_df.columns],
                        fill_color=[["#16213e", "#1a1a2e"] * (len(display_df) // 2 + 1)],
                        font=dict(color="white", size=12),
                        align="left",
                        line_color="#333",
                        height=30,
                    ),
                )
            ]
        )
        fig.update_layout(
            title=spec.title,
            title_font_size=16,
            template=_PLOTLY_TEMPLATE,
            margin=dict(t=50, l=0, r=0, b=0),
            paper_bgcolor="rgba(0,0,0,0)",
        )
        return fig

    @staticmethod
    def _empty_figure(title: str) -> go.Figure:
        """Return a placeholder figure for empty data sets.

        Args:
            title: Chart title to display.

        Returns:
            A simple annotation-only Plotly figure.
        """
        fig = go.Figure()
        fig.add_annotation(
            text="No data available for this query",
            xref="paper", yref="paper",
            x=0.5, y=0.5, showarrow=False,
            font=dict(size=16, color="#95A5A6"),
        )
        fig.update_layout(title=title, template=_PLOTLY_TEMPLATE)
        return fig
