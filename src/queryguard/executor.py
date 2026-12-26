from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from math import isfinite
from time import perf_counter

import psycopg

from queryguard.config import db_params
from queryguard.llm import RetryReason
from queryguard.validator import ValidatedQuery

Cell = str | int | float | bool | None

RETRYABLE: dict[str, RetryReason] = {
    "42601": "sql_syntax",
    "42703": "unknown_column",
    "42P01": "undefined_relation",
    "42804": "type_mismatch",
    "42883": "type_mismatch",
}


@dataclass(frozen=True)
class QueryResult:
    columns: list[str]
    rows: list[list[Cell]]
    row_count: int
    truncated: bool
    duration_ms: float
    type_oids: list[int] = field(default_factory=list)


class ExecutionError(Exception):
    def __init__(
        self, code: str, message: str, duration_ms: float, retry: RetryReason | None = None
    ):
        super().__init__(message)
        self.code = code
        self.retry = retry
        self.duration_ms = duration_ms


def json_cell(value) -> Cell:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal) or (isinstance(value, float) and not isfinite(value)):
        return str(value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def execute(
    query: ValidatedQuery, *, max_rows: int, statement_timeout_ms: int, lock_timeout_ms: int
) -> QueryResult:
    started = perf_counter()
    try:
        with psycopg.connect(**db_params()) as conn:
            conn.read_only = True
            conn.execute("SET LOCAL search_path TO pg_catalog, retail")
            conn.execute("SET LOCAL standard_conforming_strings TO on")
            conn.execute(
                """
                SELECT set_config('statement_timeout', %s, true),
                       set_config('lock_timeout', %s, true)
                """,
                (f"{statement_timeout_ms}ms", f"{lock_timeout_ms}ms"),
            )
            with conn.cursor(name="queryguard_results") as cursor:
                started = perf_counter()
                cursor.execute(query.sql)
                fetched = cursor.fetchmany(max_rows + 1)
                duration = (perf_counter() - started) * 1000
                columns = [column.name for column in cursor.description]
                type_oids = [column.type_code for column in cursor.description]
    except psycopg.Error as exc:
        duration = (perf_counter() - started) * 1000
        code = exc.sqlstate
        if code == "57014":
            raise ExecutionError(
                "statement_timeout", "PostgreSQL cancelled the query.", duration
            ) from None
        if code == "55P03":
            raise ExecutionError(
                "lock_timeout", "A database lock prevented the query from running.", duration
            ) from None
        if code in RETRYABLE:
            reason = RETRYABLE[code]
            raise ExecutionError(
                reason, "Check the SQL syntax, column names, and types.", duration, reason
            ) from None
        if code in ("42501", "25006"):
            raise ExecutionError(
                "database_denied", "The read-only database rejected the query.", duration
            ) from None
        if code is None or code.startswith("08"):
            raise ExecutionError(
                "database_unavailable", "PostgreSQL is unavailable.", duration
            ) from None
        raise ExecutionError(
            "query_failed", "PostgreSQL could not complete the query.", duration
        ) from None
    except ValueError:
        raise ExecutionError(
            "database_configuration",
            "Check the local PostgreSQL settings.",
            (perf_counter() - started) * 1000,
        ) from None

    rows = [[json_cell(value) for value in row] for row in fetched[:max_rows]]
    return QueryResult(columns, rows, len(rows), len(fetched) > max_rows, duration, type_oids)
