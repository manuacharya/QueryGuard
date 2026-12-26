import csv
import io

from queryguard.analytics import insights_for, safe_csv
from queryguard.executor import QueryResult


def test_insights_use_displayed_values_and_mark_truncation():
    result = QueryResult(["region", "revenue"], [["South", "30.00"], ["East", "10.00"]], 2, True, 0)
    assert insights_for(result) == [
        "Observations cover the displayed rows. More rows are available.",
        "South has the highest displayed revenue at 30.00.",
        "South accounts for 75.0% of the displayed revenue.",
    ]


def test_growth_is_chronological_and_zero_baseline_uses_absolute_change():
    result = QueryResult(["month", "sales"], [["2025-12-01", 25], ["2025-11-01", 0]], 2, False, 0)
    assert insights_for(result) == ["Sales increased by 25 from 2025-11-01 to 2025-12-01."]


def test_safe_csv_keeps_numeric_and_quotes_text():
    export = safe_csv(["name", "total"], [["=formula", "-32.50"], ["South, East", 10]])
    assert list(csv.reader(io.StringIO(export))) == [
        ["name", "total"],
        ["'=formula", "-32.50"],
        ["South, East", "10"],
    ]


def test_audit_filters_redacts_and_reports(tmp_path, monkeypatch):
    from queryguard.audit import AuditLog

    monkeypatch.setenv("GEMINI_API_KEY", "private-test-credential")
    path = tmp_path / "audit.sqlite3"
    audit = AuditLog(path)
    audit.record(
        "validate",
        validation="rejected",
        error_code="sql_policy",
        reason="Only approved relations are allowed.",
    )
    audit.record(
        "query",
        question="private-test-credential",
        statement="SELECT 1",
        validation="approved",
        execution="succeeded",
    )
    history = AuditLog(path).history(10, execution="succeeded")
    assert len(history) == 1
    assert history[0]["question"] == "[redacted]"
    assert AuditLog(path).statistics()["rejection_reasons"][0]["attempts"] == 1
