from contextlib import closing, contextmanager
from datetime import UTC, datetime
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
                    question,
                    statement,
                    generation.provider if generation else None,
                    generation.model if generation else None,
                    generation.prompt_version if generation else None,
                    generation.duration_ms if generation else None,
                    generation.total_tokens if generation else None,
                    validation,
                    execution,
                    error_code,
                    reason,
                ),
            )
        return audit_id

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
                (status, duration_ms, row_count, error_code, reason, audit_id),
            )

    def history(self, limit: int):
        with self.connection() as conn:
            return [
                dict(row)
                for row in conn.execute(
                    "SELECT * FROM query_audit ORDER BY timestamp DESC, id DESC LIMIT ?", (limit,)
                )
            ]

    def statistics(self):
        with self.connection() as conn:
            row = conn.execute("""
                SELECT count(*) FILTER (WHERE operation = 'query') AS query_attempts,
                       count(*) FILTER (WHERE execution_status = 'succeeded') AS succeeded,
                       count(*) FILTER (WHERE validation_status = 'rejected') AS rejected,
                       count(*) FILTER (WHERE execution_status = 'failed') AS execution_errors,
                       avg(execution_ms) FILTER (WHERE execution_status = 'succeeded') AS average_ms
                FROM query_audit
            """).fetchone()
        return dict(row)
