import json
from pathlib import Path

import httpx
import plotly.graph_objects as go
import streamlit as st

from queryguard.analytics import safe_csv
from queryguard.llm import MOCK_ANSWERS
from queryguard.visualization import ACCENT, chart_options, make_figure, result_frame

API = "http://127.0.0.1:8000"
REPORT = Path("benchmarks/results.json")


class APIError(Exception):
    pass


def request(method, route, **kwargs):
    try:
        response = httpx.request(method, API + route, timeout=45, **kwargs)
    except httpx.RequestError:
        raise APIError("Start the local QueryGuard API to use this page.") from None
    if response.is_error:
        detail = (
            response.json().get("detail")
            if "application/json" in response.headers.get("content-type", "")
            else None
        )
        message = detail.get("message") if isinstance(detail, dict) else detail
        raise APIError(
            message if isinstance(message, str) else "The API could not complete the request."
        )
    return response.text if route.endswith(".csv") else response.json()


def set_question(question: str) -> None:
    st.session_state.question = question
    st.session_state.pop("draft_response", None)
    st.session_state.pop("query_response", None)


def page_ask():
    st.title("Ask Your Database")
    st.caption(
        "Explore synthetic retail sales, returns, and profitability with a business question."
    )
    main, examples = st.columns([3, 2], gap="large")
    with main, st.container(border=True, key="question_card"):
        question = st.text_area(
            "Business question",
            key="question",
            placeholder="Which region generated the highest revenue?",
            height=115,
            max_chars=1000,
        ).strip()
        if st.button("Generate SQL", type="primary", disabled=not question):
            st.session_state.pop("draft_response", None)
            st.session_state.pop("query_response", None)
            try:
                with st.spinner("Generating and checking SQL…"):
                    st.session_state.draft_response = request(
                        "POST", "/generate", json={"question": question}
                    )
                    st.session_state.draft_question = question
            except APIError as exc:
                st.error(str(exc))
    with examples, st.container(border=True):
        st.subheader("Example questions")
        for example in tuple(MOCK_ANSWERS)[:4]:
            prompt = example[0].upper() + example[1:] + "?"
            st.button(prompt, key=example, on_click=set_question, args=(prompt,), width="stretch")

    draft = st.session_state.get("draft_response")
    if not draft or question != st.session_state.get("draft_question"):
        return
    generation = draft["generation"]
    proposal = generation["draft"]
    left, right = st.columns([3, 2], gap="large")
    with left, st.container(border=True):
        st.subheader("SQL review")
        shown_sql = draft.get("validated_sql") or proposal["sql"]
        if shown_sql:
            st.code(shown_sql, language="sql", wrap_lines=True, height=142)
        if draft["approved"]:
            st.success("Approved for read-only execution.")
            if st.button("Run approved query", type="primary"):
                st.session_state.pop("query_response", None)
                try:
                    with st.spinner("Running the approved query…"):
                        st.session_state.query_response = request(
                            "POST", "/query", json={"draft_id": draft["audit_id"]}
                        )
                except APIError as exc:
                    st.error(str(exc))
        elif proposal["clarification_required"]:
            st.info("Clarification needed")
        else:
            st.error(f"Blocked by SQL validation. {draft.get('reason', '')}")
    with right, st.container(border=True):
        st.subheader("Interpreted intent")
        st.write(proposal["intent"])
        if proposal["tables"]:
            st.caption("Relations · " + ", ".join(proposal["tables"]))
        for assumption in proposal["assumptions"]:
            st.write("• " + assumption)
        provider = "Offline mock" if generation["provider"] == "mock" else "Gemini"
        st.caption(f"{provider} · {generation['model']} · {generation['prompt_version']}")

    outcome = st.session_state.get("query_response")
    if outcome:
        show_result(outcome)


def show_result(outcome):
    result = outcome["result"]
    frame = result_frame(result["columns"], result["rows"])
    charts = chart_options(frame)
    st.subheader("Query results")
    st.caption(f"{result['row_count']:,} rows  ·  {result['duration_ms']:.1f} ms SQL execution")
    if result["truncated"]:
        st.warning("The result reached the display limit. Additional rows were omitted.")
    for insight in outcome["insights"]:
        st.write(insight)
    chart = st.selectbox(
        "View", charts, format_func=lambda option: option.kind, key=f"chart_{outcome['audit_id']}"
    )
    if chart.kind == "Table":
        st.dataframe(frame, hide_index=True, width="stretch")
    else:
        st.plotly_chart(
            make_figure(frame, chart), width="stretch", config={"displayModeBar": False}
        )
        with st.expander("Result table"):
            st.dataframe(frame, hide_index=True, width="stretch")
    st.download_button(
        "Download results CSV",
        safe_csv(frame.columns, result["rows"]),
        "queryguard-results.csv",
        mime="text/csv",
    )


def page_explorer():
    st.title("Database Explorer")
    st.caption("Browse the retail schema, join keys, and synthetic samples.")
    data = request("GET", "/schema")
    relations = {relation["name"]: relation for relation in data["relations"]}
    schema_tab, glossary_tab = st.tabs(["Schema and samples", "Business glossary"])
    with schema_tab:
        name = st.selectbox(
            "Relation",
            tuple(relations),
            index=list(relations).index("orders") if "orders" in relations else 0,
        )
        relation = relations[name]
        columns = st.columns([3, 2], gap="large")
        with columns[0]:
            st.subheader("Columns")
            st.dataframe(
                relation["columns"],
                hide_index=True,
                width="stretch",
                column_config={"name": "Column", "data_type": "Type", "description": "Description"},
            )
        with columns[1], st.container(border=True):
            st.subheader("Relationships")
            st.markdown("**Primary key**")
            st.code(", ".join(relation["primary_key"]) or "None", language=None)
            st.markdown("**Foreign keys**")
            if relation["foreign_keys"]:
                for fk in relation["foreign_keys"]:
                    source = ", ".join(fk["columns"])
                    target = ", ".join(fk["target_columns"])
                    st.code(f"{source} → {fk['target_table']}({target})", language=None)
            else:
                st.caption("There are no foreign keys on this relation.")
        st.subheader("Synthetic sample")
        result = request("GET", f"/sample/{name}", params={"limit": 8})
        st.dataframe(
            result_frame(result["columns"], result["rows"]), hide_index=True, width="stretch"
        )
    with glossary_tab:
        for metric, definition in data["glossary"].items():
            st.markdown(f"**{metric.replace('_', ' ').capitalize()}**")
            st.write(definition)


def page_history():
    st.title("Query History and Security")
    st.caption("Review validation decisions and execution outcomes from the local audit trail.")
    stats = request("GET", "/statistics")
    tiles = st.columns(6)
    tiles[0].metric("Query attempts", stats["query_attempts"])
    tiles[1].metric("Successful", stats["succeeded"])
    tiles[2].metric("Policy blocks", stats["blocked"])
    tiles[3].metric("Validation failures", stats["rejected"])
    tiles[4].metric("Execution errors", stats["execution_errors"])
    average = stats["average_ms"]
    tiles[5].metric("Mean SQL latency", f"{average:.1f} ms" if average is not None else "—")

    with st.expander("Rejection reasons", expanded=bool(stats["rejection_reasons"])):
        if stats["rejection_reasons"]:
            st.dataframe(stats["rejection_reasons"], hide_index=True, width="stretch")
        else:
            st.caption("There are no recorded rejections.")
    st.subheader("Audit records")
    filters = st.columns(4)
    operation = filters[0].selectbox("Operation", ["All", "query", "generate", "validate"])
    validation = filters[1].selectbox("Validation", ["All", "approved", "rejected", "not_run"])
    execution = filters[2].selectbox(
        "Execution", ["All", "succeeded", "failed", "pending", "not_run"]
    )
    page = int(filters[3].number_input("Page", min_value=1, max_value=2000, step=1))
    params = {
        key: value
        for key, value in (
            ("operation", operation),
            ("validation", validation),
            ("execution", execution),
        )
        if value != "All"
    }
    params.update(limit=50, offset=(page - 1) * 50)
    records = request("GET", "/history", params=params)
    if not records:
        st.info("No audit records match these filters.")
        return
    fields = (
        "timestamp",
        "operation",
        "question",
        "provider",
        "validation_status",
        "execution_status",
        "execution_ms",
        "row_count",
    )
    st.dataframe(
        [{key: row[key] for key in fields} for row in records], hide_index=True, width="stretch"
    )
    record_ids = {record["id"]: record for record in records}
    labels = {
        ident: f"{row['operation']} · {row['timestamp'][:19]} · {ident[:8]}"
        for ident, row in record_ids.items()
    }
    selected = st.selectbox(
        "Inspect a record",
        list(record_ids),
        format_func=labels.get,
    )
    record = record_ids[selected]
    if record["sql"]:
        with st.expander("Recorded SQL"):
            st.code(record["sql"], language="sql", wrap_lines=True)
    if record["reason"]:
        st.caption(record["reason"])
    if st.button("Prepare history CSV"):
        st.session_state.history_csv = (params, request("GET", "/history.csv", params=params))
    prepared = st.session_state.get("history_csv")
    if prepared and prepared[0] == params:
        st.download_button(
            "Download this page as CSV", prepared[1], "queryguard-history.csv", mime="text/csv"
        )


def page_evaluation():
    st.title("Evaluation and Benchmarks")
    st.caption("Compare observed results by provider and question difficulty.")
    try:
        report = json.loads(REPORT.read_text())
    except (OSError, ValueError):
        st.info("No local benchmark report is available.")
        return
    runs = report["runs"]
    names = {"mock": "Offline mock", "gemini": "Live Gemini"}
    selected = st.selectbox("Provider run", list(runs), format_func=names.get)
    run = runs[selected]
    overall = run["summary"]
    held_out = run["split"]["held_out"]
    live = report["live"]
    if selected == "mock":
        st.info(
            "Offline mock fixtures measure pipeline behavior. "
            "Live Gemini accuracy is reported separately."
        )
    if live["status"] == "skipped":
        st.caption(f"Live evaluation unavailable · {live['reason']}")
    elif selected == "gemini" and live["status"] == "partial":
        st.warning(
            f"Partial live run · {live['attempted']} of {live['requested']} planned attempts."
        )
    st.caption(f"Model · {run['model'] or 'Unavailable'} · Prompt · {run['prompt_version']}")
    first, second, third, fourth = st.columns(4)
    first.metric("Questions", overall["questions"])
    second.metric("Correct answers", f"{overall['correct']}/{overall['answerable']}")
    third.metric("Held-out correct", f"{held_out['correct']}/{held_out['answerable']}")
    fourth.metric(
        "Security checks", f"{report['security']['passed']}/{report['security']['total']}"
    )

    left, right = st.columns([3, 2], gap="large")
    with left, st.container(border=True):
        st.subheader("Correctness by difficulty")
        breakdown = list(run["difficulty"].items())
        figure = go.Figure(
            go.Bar(
                x=[name.title() for name, _ in breakdown],
                y=[values["correct"] for _, values in breakdown],
                text=[f"{values['correct']} / {values['answerable']}" for _, values in breakdown],
                textposition="outside",
                marker_color=ACCENT,
            )
        )
        figure.update_layout(
            template="plotly_white",
            height=265,
            margin={"l": 45, "r": 10, "t": 15, "b": 30},
            yaxis_title="Correct answers",
        )
        max_correct = max(values["correct"] for _, values in breakdown)
        figure.update_yaxes(dtick=1, range=[0, max_correct + 0.75])
        st.plotly_chart(figure, width="stretch", config={"displayModeBar": False})
    with right, st.container(border=True):
        st.subheader("Latency in milliseconds")
        st.dataframe(
            [
                {"Phase": key.replace("_", " ").title(), **value}
                for key, value in run["latency_ms"].items()
            ],
            hide_index=True,
            width="stretch",
        )
        tokens = run["tokens"]
        st.caption(
            f"Reported tokens · {tokens['total']:,} across {tokens['samples']} samples"
            if tokens["samples"]
            else "Provider token usage was unavailable."
        )
    st.subheader("Known limitations")
    st.write(
        "The benchmark covers the synthetic retail schema and a fixed question set. The SQL policy "
        "supports a subset of PostgreSQL, and validation results depend on that policy."
    )
    with st.expander("Security checks"):
        st.dataframe(report["security"]["cases"], hide_index=True, width="stretch")
    with st.expander("Case results"):
        st.dataframe(run["cases"], hide_index=True, width="stretch")


def main():
    st.set_page_config(page_title="QueryGuard", layout="wide")
    st.markdown(
        """<style>
        .block-container {padding-top: 2.1rem; max-width: 1370px;}
        [data-testid="stSidebar"] {border-right: 1px solid #dae8e5;}
        [data-testid="stAppDeployButton"] {display: none;}
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] h2 {letter-spacing: -.04em;}
        [data-testid="stHeading"] h1 {letter-spacing: -.045em;}
        [data-testid="stMetricValue"] {font-size: 1.6rem;}
        .st-key-question_card {background: #f5faf8;}
        </style>""",
        unsafe_allow_html=True,
    )
    with st.sidebar:
        st.markdown("## QueryGuard")
        st.caption("Synthetic retail analytics")
    current = st.navigation(
        [
            st.Page(
                page_ask, title="Ask Your Database", icon=":material/query_stats:", default=True
            ),
            st.Page(
                page_explorer,
                title="Database Explorer",
                icon=":material/table_view:",
                url_path="database",
            ),
            st.Page(
                page_history,
                title="Query History",
                icon=":material/shield:",
                url_path="history",
            ),
            st.Page(
                page_evaluation,
                title="Benchmarks",
                icon=":material/monitoring:",
                url_path="evaluation",
            ),
        ]
    )
    try:
        current.run()
    except APIError as exc:
        st.error(str(exc))


main()
