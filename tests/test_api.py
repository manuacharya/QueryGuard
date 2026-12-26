from decimal import Decimal

import psycopg
import pytest
from fastapi.testclient import TestClient

from queryguard.api import APISettings, create_app
from queryguard.config import db_params
from queryguard.llm import MOCK_ANSWERS, Generation, SQLDraft

QUESTION = "Which region generated the highest revenue?"


def client_for(tmp_path, *, provider=None, **settings):
    return TestClient(
        create_app(APISettings(audit_path=tmp_path / "audit.sqlite3", **settings), provider),
        base_url="http://localhost",
    )


def test_request_validation_and_body_bound(tmp_path):
    with client_for(tmp_path) as client:
        assert client.post("/query", json={}).status_code == 422
        assert (
            client.post("/query", json={"question": "Sales", "sql": "SELECT 1"}).status_code == 422
        )
        assert client.post("/generate", json={"question": "a" * 1001}).status_code == 422
        assert client.post("/generate", content=b"x" * 65537).status_code == 413
        assert (
            client.post(
                "/generate",
                content=b'{"question": "\\ud800"}',
                headers={"content-type": "application/json"},
            ).status_code
            == 422
        )
        assert client.get("/history", params={"limit": 201}).status_code == 422
        assert client.get("/health", headers={"host": "external.example"}).status_code == 400


def test_database_unavailable_is_sanitized(tmp_path, monkeypatch):
    def unavailable():
        raise psycopg.OperationalError("internal connection details")

    monkeypatch.setattr("queryguard.api.discover_schema", unavailable)
    with client_for(tmp_path) as client:
        response = client.get("/health")
        assert response.status_code == 503
        assert response.json()["detail"]["code"] == "database_unavailable"
        assert "internal connection details" not in response.text


@pytest.mark.postgres
def test_full_pipeline_and_audit_persistence(tmp_path, postgres):
    with psycopg.connect(**db_params()) as conn:
        expected = conn.execute(
            """
            WITH refunds AS (
                SELECT i.order_id, sum(round(r.quantity * i.unit_price * (1 - i.discount_rate), 2))
                    AS amount
                FROM returns r JOIN order_items i ON i.id = r.order_item_id
                WHERE r.returned_on <= DATE '2025-12-31' GROUP BY i.order_id
            )
            SELECT r.name, sum(p.captured_amount - coalesce(f.amount, 0)) AS revenue
            FROM payments p JOIN orders o ON o.id = p.order_id
            JOIN branches b ON b.id = o.branch_id JOIN regions r ON r.id = b.region_id
            LEFT JOIN refunds f ON f.order_id = o.id
            GROUP BY r.name ORDER BY revenue DESC, r.name LIMIT 1
            """
        ).fetchone()
    with client_for(tmp_path, max_rows=3) as client:
        assert client.get("/health").json()["status"] == "ok"
        assert len(client.get("/schema").json()["relations"]) == 9
        draft = client.post("/generate", json={"question": QUESTION}).json()
        assert draft["approved"] is True
        assert draft["generation"]["provider"] == "mock"
        validated = client.post(
            "/validate", json={"sql": draft["generation"]["draft"]["sql"]}
        ).json()
        response = client.post("/query", json={"question": QUESTION})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["sql"] == validated["sql"] == draft["validated_sql"]
        assert body["result"]["columns"] == ["region", "revenue"]
        assert body["result"]["rows"][0][0] == expected[0]
        assert Decimal(body["result"]["rows"][0][1]) == expected[1]
        audit_id = body["audit_id"]

        result = client.post("/query", json={"sql": "SELECT id FROM orders ORDER BY id"}).json()[
            "result"
        ]
        assert result["rows"] == [[1], [2], [3]]
        assert result["row_count"] == 3
        assert result["truncated"] is True

        result = client.post("/query", json={"sql": "SELECT COUNT(*) AS n FROM orders"}).json()[
            "result"
        ]
        assert result["rows"] == [[20000]]
        assert result["truncated"] is False
        result = client.post("/query", json={"sql": "SELECT id FROM orders WHERE id < 0"}).json()[
            "result"
        ]
        assert result["columns"] == ["id"]
        assert result["rows"] == []
        assert result["row_count"] == 0

        response = client.post("/query", json={"question": "Which categories had declining sales?"})
        assert response.json()["status"] == "clarification_required"
        response = client.post(
            "/query", json={"sql": "UPDATE orders SET status = status WHERE false"}
        )
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "sql_policy"
        rejected_id = response.json()["detail"]["audit_id"]

    with client_for(tmp_path) as restarted:
        rows = {row["id"]: row for row in restarted.get("/history").json()}
        assert rows[audit_id]["execution_status"] == "succeeded"
        assert rows[audit_id]["row_count"] == 1
        assert rows[audit_id]["provider"] == "mock"
        assert rows[rejected_id]["validation_status"] == "rejected"
        assert rows[rejected_id]["execution_status"] == "not_run"
        assert restarted.get("/statistics").json()["succeeded"] == 4


@pytest.mark.postgres
def test_all_answerable_mock_fixtures_execute(tmp_path, postgres):
    with client_for(tmp_path) as client:
        for question in MOCK_ANSWERS:
            response = client.post("/query", json={"question": question})
            assert response.status_code == 200, (question, response.text)
            assert response.json()["result"]["row_count"] > 0


class ScriptedProvider:
    def __init__(self, *statements):
        self.statements = iter(statements)
        self.calls = []

    def generate(self, question, schema, retry=None):
        self.calls.append(retry)
        draft = SQLDraft(
            sql=next(self.statements),
            intent="Count orders",
            tables=["orders"],
            assumptions=[],
            clarification_required=False,
        )
        return Generation(draft, "stub", "test", 1)


@pytest.mark.postgres
@pytest.mark.parametrize(
    ("first", "category"),
    [("SELECT (", "sql_syntax"), ("SELECT missing_column FROM orders", "unknown_column")],
)
def test_retry_runs_once_with_sanitized_context(tmp_path, postgres, first, category):
    provider = ScriptedProvider(first, "SELECT COUNT(*) FROM orders")
    with client_for(tmp_path, provider=provider) as client:
        response = client.post("/query", json={"question": "Count orders"})
        assert response.status_code == 200, response.text
        assert response.json()["result"]["rows"] == [[20000]]
        assert provider.calls == [None, category]
        records = client.get("/history").json()
        assert records[1]["error_code"] == category
        assert records[0]["execution_status"] == "succeeded"


@pytest.mark.postgres
@pytest.mark.parametrize(
    ("statements", "calls"),
    [
        (("UPDATE orders SET status = status WHERE false",), [None]),
        (
            ("SELECT missing_column FROM orders", "SELECT pg_backend_pid()"),
            [None, "unknown_column"],
        ),
    ],
)
def test_policy_rejection_is_recorded_and_never_retried(tmp_path, postgres, statements, calls):
    provider = ScriptedProvider(*statements)
    with client_for(tmp_path, provider=provider) as client:
        response = client.post("/query", json={"question": "Count orders"})
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "sql_policy"
        assert provider.calls == calls
        latest = client.get("/history").json()[0]
        assert latest["validation_status"] == "rejected"
        assert latest["execution_status"] == "not_run"


@pytest.mark.postgres
@pytest.mark.parametrize(
    ("statement_ms", "lock_ms", "code"),
    [(40, 1000, "statement_timeout"), (1000, 40, "lock_timeout")],
)
def test_postgres_timeouts_release_connection(tmp_path, postgres, statement_ms, lock_ms, code):
    with client_for(tmp_path, statement_timeout_ms=statement_ms, lock_timeout_ms=lock_ms) as client:
        with (
            psycopg.connect(**db_params(owner=True)) as owner,
            owner.transaction(force_rollback=True),
        ):
            owner.execute("LOCK TABLE retail.orders IN ACCESS EXCLUSIVE MODE")
            response = client.post("/query", json={"sql": "SELECT COUNT(*) FROM orders"})
            assert response.status_code == 504, response.text
            assert response.json()["detail"]["code"] == code
        recovered = client.post("/query", json={"sql": "SELECT COUNT(*) FROM orders"})
        assert recovered.status_code == 200, recovered.text


@pytest.mark.postgres
def test_dashboard_sample_and_approved_draft(tmp_path, postgres):
    with client_for(tmp_path) as client:
        sample = client.get("/sample/orders", params={"limit": 2}).json()
        assert sample["row_count"] == 2
        assert [row[0] for row in sample["rows"]] == [1, 2]
        assert client.get("/sample/unapproved").status_code == 404
        assert client.get("/sample/orders", params={"limit": 21}).status_code == 422
        draft = client.post("/generate", json={"question": QUESTION}).json()
        response = client.post("/query", json={"draft_id": draft["audit_id"]})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["sql"] == draft["validated_sql"]
        history = client.get("/history", params={"operation": "query", "provider": "mock"}).json()
        assert len(history) == 1
        assert history[0]["question"] == QUESTION
        assert history[0]["generation_ms"] is None
        assert client.post("/query", json={"draft_id": body["audit_id"]}).status_code == 404
        csv = client.get("/history.csv", params={"operation": "query", "provider": "mock"})
        assert csv.status_code == 200 and QUESTION in csv.text
