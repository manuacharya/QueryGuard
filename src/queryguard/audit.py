from contextlib import closing, contextmanager
from datetime import UTC, datetime
from os import getenv
from pathlib import Path
from sqlite3 import Row, connect
from uuid import uuid4


class AuditLog:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch(mode=0o600, exist_ok=True)
        with self.connection() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS query_audit (
                    id TEXT PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    operation TEXT NOT NULL,
                    question TEXT,
                    sql TEXT,
                    provider TEXT,
                    model TEXT,
                    prompt_version TEXT,
                    generation_ms REAL,
                    total_tokens INTEGER,
                    validation_status TEXT NOT NULL,
                    execution_status TEXT NOT NULL,
                    error_code TEXT,
                    reason TEXT,
                    execution_ms REAL,
                    row_count INTEGER
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS audit_timestamp ON query_audit (timestamp)")

    @staticmethod
    def redact(value: str | None) -> str | None:
        if value is not None:
            for key in ("POSTGRES_PASSWORD", "QUERYGUARD_READER_PASSWORD", "GEMINI_API_KEY"):
                secret = getenv(key)
                if secret:
                    value = value.replace(secret, "[redacted]")
        return value

    @contextmanager
    def connection(self):
        with closing(connect(self.path, timeout=3)) as conn, conn:
            conn.row_factory = Row
            yield conn

    def record(
        self,
        operation,
        *,
        question=None,
        statement=None,
        generation=None,
        draft=None,
        validation="not_run",
        execution="not_run",
        error_code=None,
        reason=None,
    ) -> str:
        audit_id = uuid4().hex
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO query_audit (
                    id, timestamp, operation, question, sql, provider, model, prompt_version,
                    generation_ms, total_tokens, validation_status, execution_status,
                    error_code, reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    audit_id,
                    datetime.now(UTC).isoformat(),
                    operation,
                    self.redact(question),
                    self.redact(statement),
                    generation.provider if generation else (draft or {}).get("provider"),
                    generation.model if generation else (draft or {}).get("model"),
                    generation.prompt_version
                    if generation
                    else (draft or {}).get("prompt_version"),
                    generation.duration_ms if generation else None,
                    generation.total_tokens if generation else None,
                    validation,
                    execution,
                    error_code,
                    self.redact(reason),
                ),
            )
        return audit_id

    def approved_draft(self, audit_id: str):
        with self.connection() as conn:
            row = conn.execute(
                """
                SELECT question, sql, provider, model, prompt_version FROM query_audit
                WHERE id = ? AND operation = 'generate' AND validation_status = 'approved'
                  AND instr(sql, '[redacted]') = 0
                """,
                (audit_id,),
            ).fetchone()
        return dict(row) if row else None

    def finish(
        self, audit_id, *, status, duration_ms, row_count=None, error_code=None, reason=None
    ):
        with self.connection() as conn:
            conn.execute(
                """
                UPDATE query_audit
                SET execution_status = ?, execution_ms = ?, row_count = ?,
                    error_code = ?, reason = ?
                WHERE id = ?
                """,
                (status, duration_ms, row_count, error_code, self.redact(reason), audit_id),
            )

    def history(
        self,
        limit: int,
        *,
        offset: int = 0,
        operation: str | None = None,
        validation: str | None = None,
        execution: str | None = None,
        provider: str | None = None,
    ):
        with self.connection() as conn:
            return [
                dict(row)
                for row in conn.execute(
                    """
                    SELECT * FROM query_audit
                    WHERE (? IS NULL OR operation = ?) AND (? IS NULL OR validation_status = ?)
                      AND (? IS NULL OR execution_status = ?) AND (? IS NULL OR provider = ?)
                    ORDER BY timestamp DESC, id DESC LIMIT ? OFFSET ?
                    """,
                    (
                        operation,
                        operation,
                        validation,
                        validation,
                        execution,
                        execution,
                        provider,
                        provider,
                        limit,
                        offset,
                    ),
                )
            ]

    def statistics(self):
        with self.connection() as conn:
            row = conn.execute("""
                SELECT count(*) FILTER (WHERE operation = 'query') AS query_attempts,
                       count(*) FILTER (WHERE execution_status = 'succeeded') AS succeeded,
                       count(*) FILTER (WHERE validation_status = 'rejected') AS rejected,
                       count(*) FILTER (WHERE error_code = 'sql_policy') AS blocked,
                       count(*) FILTER (WHERE execution_status = 'failed') AS execution_errors,
                       avg(execution_ms) FILTER (WHERE execution_status = 'succeeded') AS average_ms
                FROM query_audit
            """).fetchone()
            reasons = conn.execute("""
                SELECT error_code, reason, count(*) AS attempts
                FROM query_audit WHERE validation_status = 'rejected'
                GROUP BY error_code, reason ORDER BY attempts DESC, reason LIMIT 12
            """).fetchall()
        return {**dict(row), "rejection_reasons": [dict(reason) for reason in reasons]}
