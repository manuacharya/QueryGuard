from math import isnan

import pytest

from queryguard.visualization import Chart, chart_options, make_figure, result_frame


def test_selects_and_sorts_time_series():
    frame = result_frame(
        ["month", "net_revenue"],
        [
            ["2025-11-01", "20.00"],
            ["2025-09-01", "12.50"],
            ["2025-10-01", None],
        ],
    )
    chart = chart_options(frame)[0]
    assert chart.kind == "Line"
    figure = make_figure(frame, chart)
    assert [d[:10] for d in figure.data[0].x] == ["2025-09-01", "2025-10-01", "2025-11-01"]
    assert figure.data[0].y[0] == 12.5
    assert isnan(figure.data[0].y[1])
    assert figure.data[0].y[2] == 20
    assert figure.layout.yaxis.title.text == "Net revenue"


def test_category_comparison_and_contribution():
    frame = result_frame(["region", "revenue_share"], [["West", "0.15"], ["East", "0.85"]])
    assert [c.kind for c in chart_options(frame)] == ["Donut", "Bar", "Table"]
    assert list(make_figure(frame, chart_options(frame)[0]).data[0].labels) == ["West", "East"]
    frame.loc[0, "revenue_share"] = "-1"
    assert [c.kind for c in chart_options(frame)] == ["Bar", "Table"]


def test_scalar_and_scatter():
    scalar = result_frame(["order_count"], [[42]])
    assert make_figure(scalar, chart_options(scalar)[0]).data[0].value == 42
    scatter = result_frame(["revenue", "units"], [[10, 1], [20, 2], [25, 3]])
    assert chart_options(scatter)[0] == Chart("Scatter", "revenue", "units")
    assert list(make_figure(scatter, chart_options(scatter)[0]).data[0].x) == [10, 20, 25]


def test_detailed_invalid_and_empty_results():
    frame = result_frame(["branch", "amount", "amount"], [[str(i), i, i] for i in range(31)])
    assert list(frame.columns) == ["branch", "amount", "amount (2)"]
    assert Chart("Bar", "branch", "amount") not in chart_options(frame)
    with pytest.raises(ValueError):
        make_figure(frame, Chart("Bar", "branch", "amount"))
    assert chart_options(result_frame(["amount"], [])) == [Chart("Table")]
    assert chart_options(result_frame(["customer_id"], [[5]])) == [Chart("Table")]
