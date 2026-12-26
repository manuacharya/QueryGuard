from dataclasses import dataclass
from itertools import combinations
from typing import Literal

import pandas as pd
import plotly.graph_objects as go

from queryguard.executor import Cell

ChartKind = Literal["KPI", "Bar", "Line", "Donut", "Scatter", "Table"]
ACCENT = "#087f73"


@dataclass(frozen=True)
class Chart:
    kind: ChartKind
    x: str | None = None
    y: str | None = None


def result_frame(columns: list[str], rows: list[list[Cell]]) -> pd.DataFrame:
    """Keep result values unchanged and give duplicate SQL aliases distinct display labels."""
    labels: list[str] = []
    for column in columns:
        label = column
        suffix = 2
        while label in labels:
            label = f"{column} ({suffix})"
            suffix += 1
        labels.append(label)
    return pd.DataFrame(rows, columns=labels, dtype=object)


def numeric_values(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce").replace(
        [float("inf"), -float("inf")], float("nan")
    )


def date_values(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, format="ISO8601", errors="coerce", utc=True)


def chart_options(frame: pd.DataFrame) -> list[Chart]:
    table = Chart("Table")
    if frame.empty:
        return [table]

    dates, metrics, categories = {}, {}, {}
    for label in frame.columns:
        values = frame[label].dropna()
        if values.empty or values.map(lambda value: isinstance(value, bool)).any():
            continue
        key = label.casefold()
        if key == "id" or key.endswith(("_id", "_rank")) or key == "rank":
            continue
        if values.map(lambda value: isinstance(value, str)).all():
            parsed = date_values(values)
            if parsed.notna().all() and values.str.match(r"^\d{4}-\d{2}-\d{2}(?:$|T| )").all():
                dates[label] = parsed
                continue
        numbers = numeric_values(values)
        if numbers.notna().all():
            metrics[label] = numbers
        elif values.map(lambda value: isinstance(value, str) and bool(value.strip())).all():
            categories[label] = values

    if len(frame) == 1 and len(frame.columns) == 1 and metrics:
        return [Chart("KPI", y=next(iter(metrics))), table]

    line, bar, donut, scatter = None, None, None, None
    for x, date in dates.items():
        if not date.is_unique:
            continue
        y = next(
            (label for label, ys in metrics.items() if len(date.index.intersection(ys.index)) >= 2),
            None,
        )
        if y:
            line = Chart("Line", x, y)
            break
    for x, category in categories.items():
        if not category.is_unique or len(category) > 30:
            continue
        for y, metric in metrics.items():
            plotted = metric.loc[metric.index.intersection(category.index)]
            if plotted.empty:
                continue
            bar = bar or Chart("Bar", x, y)
            if (
                donut is None
                and 2 <= len(plotted) <= 6
                and len(plotted) == len(frame)
                and (plotted >= 0).all()
                and plotted.sum() > 0
            ):
                donut = Chart("Donut", x, y)
    for x, y in combinations(metrics, 2):
        overlap = metrics[x].index.intersection(metrics[y].index)
        if (
            len(overlap) >= 3
            and metrics[x].loc[overlap].nunique() >= 2
            and metrics[y].loc[overlap].nunique() >= 2
        ):
            scatter = Chart("Scatter", x, y)
            break

    contribution = donut and any(word in donut.y.casefold() for word in ("contribution", "share"))
    options = [line, donut, bar, scatter] if contribution else [line, bar, scatter, donut]
    return [chart for chart in options if chart is not None] + [table]


def label_for(column: str) -> str:
    return column.replace("_", " ").capitalize()


def make_figure(frame: pd.DataFrame, chart: Chart) -> go.Figure | None:
    if chart.kind == "Table":
        return None
    if chart not in chart_options(frame):
        raise ValueError("This chart does not fit the result.")
    y = numeric_values(frame[chart.y])
    if chart.kind == "KPI":
        figure = go.Figure(
            go.Indicator(
                mode="number",
                value=float(y.iloc[0]),
                title={"text": label_for(chart.y)},
                number={"valueformat": ",.6~g"},
            )
        )
        return figure.update_layout(height=190, margin={"t": 40, "b": 20})
    x = frame[chart.x]
    if chart.kind == "Line":
        x = date_values(x)
    elif chart.kind == "Scatter":
        x = numeric_values(x)
    data = pd.DataFrame({"x": x, "y": y})
    if chart.kind == "Line":
        data = data.dropna(subset=["x"]).sort_values("x", kind="stable")
        figure = go.Figure(
            go.Scatter(
                x=[value.isoformat() for value in data.x],
                y=data.y,
                mode="lines+markers",
                connectgaps=False,
                line={"color": ACCENT, "width": 3},
            )
        )
        figure.update_xaxes(type="date")
        if len(data) <= 12:
            tickformat = "%b %Y" if data.x.dt.day.eq(1).all() else "%b %d, %Y"
            figure.update_xaxes(tickmode="array", tickvals=figure.data[0].x, tickformat=tickformat)
    elif chart.kind == "Bar":
        data = data.dropna()
        figure = go.Figure(go.Bar(x=data.x, y=data.y, marker_color=ACCENT))
        figure.update_xaxes(type="category")
    elif chart.kind == "Donut":
        data = data.dropna()
        figure = go.Figure(go.Pie(labels=data.x, values=data.y, hole=0.58, sort=False))
    else:
        data = data.dropna()
        figure = go.Figure(
            go.Scatter(
                x=data.x,
                y=data.y,
                mode="markers",
                marker={"color": ACCENT, "size": 9, "opacity": 0.72},
            )
        )
    if chart.kind != "Donut":
        figure.update_xaxes(title=label_for(chart.x))
        figure.update_yaxes(title=label_for(chart.y))
    return figure.update_layout(
        template="plotly_white",
        height=370,
        margin={"t": 20, "r": 22, "b": 55, "l": 55},
        colorway=[ACCENT, "#2c5d85", "#64a998", "#e2a34c", "#5973a0", "#8f584a"],
    )
