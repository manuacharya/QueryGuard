import csv
import io
from collections.abc import Iterable
from decimal import Decimal, InvalidOperation

from queryguard.executor import Cell, QueryResult
from queryguard.visualization import chart_options, date_values, label_for, result_frame


def report_number(value: Cell) -> str:
    number = as_decimal(value)
    if number is None:
        return str(value)
    return f"{number:,f}"


def as_decimal(value: Cell) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None


def insights_for(result: QueryResult) -> list[str]:
    if not result.rows:
        return ["The query returned no rows."]
    frame = result_frame(result.columns, result.rows)
    chart = chart_options(frame)[0]
    notes = (
        ["Observations cover the displayed rows. More rows are available."]
        if result.truncated
        else []
    )
    if chart.kind == "KPI":
        notes.append(f"{label_for(chart.y)} is {report_number(frame[chart.y].iloc[0])}.")
    elif chart.kind == "Line":
        dates = date_values(frame[chart.x])
        available = frame.loc[frame[chart.y].notna()].assign(date=dates).dropna(subset=["date"])
        ordered = available.sort_values("date", kind="stable")
        previous, latest = ordered.iloc[-2], ordered.iloc[-1]
        before, after = as_decimal(previous[chart.y]), as_decimal(latest[chart.y])
        if before is not None and after is not None:
            direction = "increased" if after > before else "decreased"
            labels = [
                row["date"].date().isoformat()
                if row["date"] == row["date"].normalize()
                else row[chart.x]
                for row in (previous, latest)
            ]
            period = f"from {labels[0]} to {labels[1]}"
            metric = label_for(chart.y)
            if after == before:
                notes.append(f"{metric} stayed at {report_number(latest[chart.y])} {period}.")
            else:
                delta = abs(after - before)
                change = (
                    f"{delta * 100 / before:,.1f}%" if before > 0 else report_number(str(delta))
                )
                notes.append(f"{metric} {direction} by {change} {period}.")
    elif chart.kind in ("Bar", "Donut"):
        pairs = [
            (label, number)
            for label, value in zip(frame[chart.x], frame[chart.y], strict=True)
            if label is not None and (number := as_decimal(value)) is not None
        ]
        if pairs:
            best = max(number for _, number in pairs)
            winners = [label for label, number in pairs if number == best]
            metric = label_for(chart.y)
            names = ", ".join(winners[:3])
            if len(winners) == 1:
                notes.append(
                    f"{names} has the highest displayed {metric.lower()} "
                    f"at {report_number(str(best))}."
                )
            else:
                notes.append(
                    f"{len(winners)} categories tied for the highest displayed {metric.lower()} "
                    f"at {report_number(str(best))}."
                )
            additive = any(
                word in chart.y.casefold()
                for word in ("revenue", "sales", "profit", "units", "count")
            )
            ratio = any(
                word in chart.y.casefold()
                for word in ("margin", "average", "avg", "rate", "share", "percent")
            )
            if (
                len(winners) == 1
                and len(pairs) > 1
                and additive
                and not ratio
                and all(n >= 0 for _, n in pairs)
                and best > 0
            ):
                share = best / sum(number for _, number in pairs) * 100
                notes.append(
                    f"{names} accounts for {share:,.1f}% of the displayed {metric.lower()}."
                )
    return notes


def safe_csv(headers: Iterable[str], rows: Iterable[Iterable[Cell]]) -> str:
    def cell(value):
        if isinstance(value, str) and (
            value.startswith(("\t", "\r", "\n"))
            or (value.lstrip().startswith(("=", "+", "-", "@")) and as_decimal(value) is None)
        ):
            return "'" + value
        return value

    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow([cell(value) for value in headers])
    writer.writerows([cell(value) for value in row] for row in rows)
    return output.getvalue()
