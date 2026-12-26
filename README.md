# QueryGuard

Ask Naturally. Query Safely. Understand Instantly.

QueryGuard is a local database analytics project with a reproducible, entirely synthetic retail dataset.

## Local setup

Use Python 3.12 and Docker Compose. Run commands from the repository root.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
python -m queryguard.config
docker compose up -d --wait
python -m queryguard.seed
QUERYGUARD_TEST_POSTGRES=1 pytest
```

The credential command creates a private, Git-ignored `.env` once. PostgreSQL listens on `127.0.0.1:55432` by default. Set `QUERYGUARD_DB_PORT` before startup to change the host port. Docker applies the schema and role setup on the first start of its data volume. Seeding replaces the nine synthetic tables transactionally. Use the owner identity for initialization and seeding and the reader for analytics.

The fixed seed simulates 2025 orders and their subsequent returns. The 5,000 customers contain synthetic IDs and segments only.

[Business glossary](docs/business-glossary.md)

Schema discovery uses the local reader identity. It exposes columns, types, primary keys and relationships for the approved retail relations and builds a compact model context from metadata and the glossary.

## SQL generation

The default mock provider returns deterministic fixtures for six of the project’s sample questions. It requests clarification for unspecified category comparison periods and for questions outside its fixture set. Responses identify the provider and prompt version. The reporting reference date is December 31, 2025. “Last quarter” refers to July through September 2025.

For live generation, set `GEMINI_API_KEY` in the private `.env`, then run `python -m queryguard.llm` to list models accessible to your project. Check the project’s available quota and select a model that supports structured output. Set `GEMINI_MODEL` to its identifier and `QUERYGUARD_PROVIDER=gemini` for the API. [Gemini structured outputs](https://ai.google.dev/gemini-api/docs/structured-output), [project rate limits](https://aistudio.google.com/rate-limit)

## SQL policy

SQLGlot parses one PostgreSQL SELECT or UNION, checks nested queries against explicit syntax and analytical function allowlists, then renders approved SQL with schema-qualified physical table names. The policy accepts nonrecursive CTEs, subqueries, aggregation, and common window functions. It requires joins to use matching qualified columns or `USING`. It rejects other syntax by default and bounds query length, AST size, depth, join count, and explicit limits.

The PostgreSQL reader independently has SELECT on the approved retail relations, no ownership or administrative membership, and no schema creation or temporary-table rights. It uses a restricted search path, read-only transactions by default, and statement and lock timeouts. These controls are designed for a localhost demonstration with synthetic data. Production use requires further review.

## Run the API

After seeding PostgreSQL, start the API with `python -m queryguard.api`. It listens on `127.0.0.1:8000`. Interactive API documentation is available at [localhost:8000/docs](http://127.0.0.1:8000/docs).

```bash
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/query \
  -H 'Content-Type: application/json' \
  -d '{"question":"Which region generated the highest revenue?"}'
```

| Endpoint | Behavior |
| --- | --- |
| `GET /health` | Check access to the approved database schema. |
| `GET /schema` | Inspect relations, columns, keys, and the glossary. |
| `POST /generate` | Generate and inspect a SQL draft using a `question`. |
| `POST /validate` | Check supplied `sql` and return the normalized form if approved. |
| `POST /query` | Supply a `question` or `sql` to generate where applicable, validate, and execute. |
| `GET /history` | View recent audit records. Use `limit` between 1 and 200. |
| `GET /statistics` | View attempt counts, policy rejections, execution errors, and average successful SQL latency. |

The API executes the exact normalized statement returned by the validator. A server-side cursor fetches at most 501 rows by default and returns at most 500, with a truncation indicator. This keeps the aggregate and ranking semantics of the original statement. Numeric and date values that require an exact textual representation, including monetary decimals, use JSON strings. PostgreSQL timeouts cancel blocked or long-running statements and the connection is closed on completion or failure. If the HTTP client disconnects during a query, PostgreSQL’s configured limits continue to bound execution.

A generated query may retry once after a syntax or known schema/type error. Each attempt is validated and audited. Local history persists in `data/audit.sqlite3` and includes submitted questions and SQL. Use synthetic questions and data. Row limits, statement and lock timeouts, and the audit path are configurable in `.env`. The local API is intended for a single trusted operator.

## Run the dashboard

Keep the API running and start Streamlit in a second terminal from the repository root.

```bash
source .venv/bin/activate
streamlit run src/queryguard/dashboard.py
```

Open [the dashboard](http://127.0.0.1:8501) and select an example question to try the offline pipeline. The Query History and Security page shows local records, filters, rejection reasons, and per-page CSV export.
