import os
from contextlib import asynccontextmanager
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, Literal

import psycopg
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse, Response
from psycopg import sql as pg_sql
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from queryguard.analytics import insights_for, safe_csv
from queryguard.audit import AuditLog
from queryguard.config import ENV_FILE
from queryguard.executor import ExecutionError, execute
from queryguard.llm import GeminiProvider, MockProvider, Provider, ProviderError
from queryguard.prompts import MAX_QUESTION_LENGTH, MAX_SQL_LENGTH
from queryguard.schema import GLOSSARY, SCHEMA, BusinessSchema, discover_schema
from queryguard.validator import RejectedSQL, validate


def valid_text(value: str) -> str:
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("Text must be valid UTF-8.") from None
    if "\x00" in value:
        raise ValueError("Text must not contain null characters.")
    return value


Question = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUESTION_LENGTH),
    AfterValidator(valid_text),
]
SQL = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_SQL_LENGTH),
    AfterValidator(valid_text),
]
MAX_REQUEST_BYTES = 65536


class APISettings(BaseModel):
    provider: Literal["mock", "gemini"] = "mock"
    max_rows: int = Field(default=500, ge=1, le=1000)
    statement_timeout_ms: int = Field(default=3000, ge=1, le=10000)
    lock_timeout_ms: int = Field(default=500, ge=1, le=10000)
    audit_path: Path = Path("data/audit.sqlite3")

    @classmethod
    def from_env(cls):
        load_dotenv(ENV_FILE)
        return cls.model_validate(
            {
                name: os.environ[f"QUERYGUARD_{name.upper()}"]
                for name in cls.model_fields
                if f"QUERYGUARD_{name.upper()}" in os.environ
            }
        )


class APIRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class GenerateRequest(APIRequest):
    question: Question


class ValidateRequest(APIRequest):
    sql: SQL


class QueryRequest(APIRequest):
    question: Question | None = None
    sql: SQL | None = None
    draft_id: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")] | None = None

    @model_validator(mode="after")
    def choose_input(self):
        if sum(value is not None for value in (self.question, self.sql, self.draft_id)) != 1:
            raise ValueError("Supply exactly one of question, sql, and draft_id.")
        return self


class HistoryFilters(BaseModel):
    operation: Literal["query", "generate", "validate"] | None = None
    validation: Literal["approved", "rejected", "not_run"] | None = None
    execution: Literal["succeeded", "failed", "pending", "not_run"] | None = None
    provider: Literal["mock", "gemini"] | None = None
    limit: int = Field(default=50, ge=1, le=200)
    offset: int = Field(default=0, ge=0, le=100000)


class BodyLimitMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > MAX_REQUEST_BYTES:
                response = JSONResponse({"detail": "Request body is too large."}, status_code=413)
                await response(scope, receive, send)
                return
            body.extend(chunk)
            if not message.get("more_body"):
                break

        replayed = False

        async def replay():
            nonlocal replayed
            if replayed:
                return await receive()
            replayed = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, replay, send)


def current_schema() -> BusinessSchema:
    try:
        schema = discover_schema()
    except (psycopg.Error, ValueError):
        raise HTTPException(
            503,
            detail={"code": "database_unavailable", "message": "Check local PostgreSQL settings."},
        ) from None
    if not schema.relations:
        raise HTTPException(
            503,
            detail={
                "code": "schema_unavailable",
                "message": "No authorized retail relations were found.",
            },
        )
    return schema


def create_app(settings: APISettings | None = None, provider: Provider | None = None) -> FastAPI:
    settings = settings or APISettings.from_env()

    @asynccontextmanager
    async def lifespan(app):
        app.state.audit = AuditLog(settings.audit_path)
        app.state.provider = provider or MockProvider()
        if provider is None and settings.provider == "gemini":
            try:
                app.state.provider = GeminiProvider()
            except ProviderError as exc:
                app.state.provider = exc
        try:
            yield
        finally:
            if isinstance(app.state.provider, GeminiProvider):
                app.state.provider.close()

    app = FastAPI(title="QueryGuard", version=version("queryguard"), lifespan=lifespan)
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request, exc):
        details = [
            {"loc": error["loc"], "type": error["type"], "msg": error["msg"]}
            for error in exc.errors()
        ]
        return JSONResponse({"detail": details}, status_code=422)

    def draft_for(operation, question, schema, retry=None):
        try:
            if isinstance(app.state.provider, ProviderError):
                raise app.state.provider
            return app.state.provider.generate(question, schema, retry)
        except ProviderError as exc:
            audit_id = app.state.audit.record(
                operation, question=question, error_code=exc.code, reason=str(exc)
            )
            status = 429 if exc.code == "provider_quota" else 503
            raise HTTPException(
                status, detail={"code": exc.code, "message": str(exc), "audit_id": audit_id}
            ) from None

    @app.get("/health")
    def health():
        current_schema()
        return {"status": "ok", "provider": settings.provider}

    @app.get("/schema")
    def schema():
        return {"schema": SCHEMA, "relations": current_schema().relations, "glossary": GLOSSARY}

    @app.get("/sample/{name}")
    def sample(name: str, limit: Annotated[int, Query(ge=1, le=20)] = 8):
        discovered = current_schema()
        relation = next((entry for entry in discovered.relations if entry.name == name), None)
        if relation is None:
            raise HTTPException(404, detail="This retail relation is not available.")
        statement = pg_sql.SQL("SELECT * FROM {}").format(pg_sql.Identifier(SCHEMA, relation.name))
        if relation.primary_key:
            keys = pg_sql.SQL(", ").join(map(pg_sql.Identifier, relation.primary_key))
            statement += pg_sql.SQL(" ORDER BY {}").format(keys)
        statement += pg_sql.SQL(" LIMIT {}").format(pg_sql.Literal(limit))
        try:
            approved = validate(statement.as_string(), discovered.names)
            return execute(
                approved,
                max_rows=limit,
                statement_timeout_ms=settings.statement_timeout_ms,
                lock_timeout_ms=settings.lock_timeout_ms,
            )
        except (ExecutionError, RejectedSQL):
            raise HTTPException(
                503, detail="The synthetic sample is temporarily unavailable."
            ) from None

    @app.post("/generate")
    def generate(request: GenerateRequest):
        discovered = current_schema()
        generation = draft_for("generate", request.question, discovered)
        try:
            approved = (
                None
                if generation.draft.clarification_required
                else validate(generation.draft.sql, discovered.names)
            )
        except RejectedSQL as exc:
            audit_id = app.state.audit.record(
                "generate",
                question=request.question,
                statement=generation.draft.sql,
                generation=generation,
                validation="rejected",
                error_code=exc.kind,
                reason=str(exc),
            )
            return {
                "generation": generation,
                "audit_id": audit_id,
                "approved": False,
                "code": exc.kind,
                "reason": str(exc),
            }
        audit_id = app.state.audit.record(
            "generate",
            question=request.question,
            statement=approved.sql if approved else generation.draft.sql,
            generation=generation,
            validation="approved" if approved else "not_run",
        )
        return {
            "generation": generation,
            "audit_id": audit_id,
            "approved": bool(approved),
            "validated_sql": approved.sql if approved else None,
        }

    @app.post("/validate")
    def validate_sql(request: ValidateRequest):
        discovered = current_schema()
        try:
            query = validate(request.sql, discovered.names)
        except RejectedSQL as exc:
            audit_id = app.state.audit.record(
                "validate",
                statement=request.sql,
                validation="rejected",
                error_code=exc.kind,
                reason=str(exc),
            )
            return {"approved": False, "code": exc.kind, "reason": str(exc), "audit_id": audit_id}
        audit_id = app.state.audit.record("validate", statement=query.sql, validation="approved")
        return {"approved": True, "sql": query.sql, "audit_id": audit_id}

    @app.post("/query")
    def query(request: QueryRequest):
        discovered = current_schema()
        audit = app.state.audit
        question = request.question
        draft = None
        submitted = request.sql
        if request.draft_id:
            draft = audit.approved_draft(request.draft_id)
            if draft is None:
                raise HTTPException(404, detail="No approved SQL draft matches this identifier.")
            submitted = draft["sql"]
        retry = None
        for attempt in range(2):
            generation = draft_for("query", question, discovered, retry) if question else None
            if generation and generation.draft.clarification_required:
                audit_id = audit.record("query", question=question, generation=generation)
                return {
                    "status": "clarification_required",
                    "generation": generation,
                    "audit_id": audit_id,
                }
            statement = generation.draft.sql if generation else submitted
            try:
                approved = validate(statement, discovered.names)
            except RejectedSQL as exc:
                audit_id = audit.record(
                    "query",
                    question=draft["question"] if draft else question,
                    statement=statement,
                    generation=generation,
                    draft=draft,
                    validation="rejected",
                    error_code=exc.kind,
                    reason=str(exc),
                )
                if question and attempt == 0 and exc.kind == "sql_syntax":
                    retry = "sql_syntax"
                    continue
                raise HTTPException(
                    422, detail={"code": exc.kind, "message": str(exc), "audit_id": audit_id}
                ) from None

            audit_id = audit.record(
                "query",
                question=draft["question"] if draft else question,
                statement=approved.sql,
                generation=generation,
                draft=draft,
                validation="approved",
                execution="pending",
            )
            try:
                result = execute(
                    approved,
                    max_rows=settings.max_rows,
                    statement_timeout_ms=settings.statement_timeout_ms,
                    lock_timeout_ms=settings.lock_timeout_ms,
                )
            except ExecutionError as exc:
                audit.finish(
                    audit_id,
                    status="failed",
                    duration_ms=exc.duration_ms,
                    error_code=exc.code,
                    reason=str(exc),
                )
                if question and attempt == 0 and exc.retry:
                    retry = exc.retry
                    continue
                status = {
                    "statement_timeout": 504,
                    "lock_timeout": 504,
                    "database_unavailable": 503,
                    "database_configuration": 503,
                    "database_denied": 403,
                }.get(exc.code, 422)
                raise HTTPException(
                    status, detail={"code": exc.code, "message": str(exc), "audit_id": audit_id}
                ) from None
            audit.finish(
                audit_id,
                status="succeeded",
                duration_ms=result.duration_ms,
                row_count=result.row_count,
            )
            return {
                "status": "succeeded",
                "sql": approved.sql,
                "generation": generation,
                "result": result,
                "insights": insights_for(result),
                "audit_id": audit_id,
            }

    @app.get("/history")
    def history(filters: Annotated[HistoryFilters, Query()]):
        return app.state.audit.history(**filters.model_dump())

    @app.get("/history.csv")
    def history_csv(filters: Annotated[HistoryFilters, Query()]):
        entries = app.state.audit.history(**filters.model_dump())
        headings = (
            "id",
            "timestamp",
            "operation",
            "question",
            "sql",
            "provider",
            "model",
            "prompt_version",
            "generation_ms",
            "total_tokens",
            "validation_status",
            "execution_status",
            "error_code",
            "reason",
            "execution_ms",
            "row_count",
        )
        return Response(
            safe_csv(headings, ([entry[key] for key in headings] for entry in entries)),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="queryguard-history.csv"'},
        )

    @app.get("/statistics")
    def statistics():
        return app.state.audit.statistics()

    return app


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(create_app(), host="127.0.0.1", port=8000, limit_concurrency=16)
