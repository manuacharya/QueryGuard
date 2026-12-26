# QueryGuard

Ask Naturally. Query Safely. Understand Instantly.

QueryGuard turns a business question into reviewed PostgreSQL, then shows the results, a suitable chart, and insights calculated from the returned data. The application runs locally against a reproducible synthetic retail dataset.

![QueryGuard dashboard showing a completed retail query](docs/screenshots/ask-database.png)

- **Ask Your Database** reviews generated SQL and executes the approved draft.
- **Database Explorer** shows authorized schema metadata, join keys, bounded samples, and business definitions.
- **Query History and Security** shows execution outcomes, rejection reasons, and filtered audit records.
- **Evaluation and Benchmarks** shows verified results by provider and difficulty.

## Architecture

```mermaid
flowchart LR
    UI["Streamlit dashboard"] --> API["FastAPI"]
    PG[("PostgreSQL retail data")] --> Schema["Authorized metadata and glossary"]
    Schema --> Provider["Gemini or offline mock"]
    API --> Provider
    Provider --> Draft["Structured SQL draft"]
    API --> Validator["SQLGlot validation"]
    Draft --> Validator
    Validator -->|approved| Reader["Read-only executor and timeouts"]
    Reader --> PG
    Reader --> Results["Bounded rows and verified insights"]
    Results --> UI
    Validator -->|rejected| Audit[("SQLite audit trail")]
    Reader --> Audit
    Audit --> API
```

Python 3.12 runs FastAPI, the Gemini SDK, Psycopg, SQLGlot, Pandas, Plotly, and Streamlit in one virtual environment. Docker Compose runs PostgreSQL. SQLite stores local audit history. Pytest and Ruff run in GitHub Actions.

[Database entity relationships](docs/database.md) · [Business glossary](docs/business-glossary.md) · [Evaluation methodology](docs/evaluation.md) · [Benchmark report](benchmarks/REPORT.md)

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

Try “Which region generated the highest revenue?”, “Compare monthly sales during the last quarter”, or “Rank branches by revenue within each region”.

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
| `POST /query` | Execute an approved `draft_id`, or supply `question` or `sql` for validation and execution. |
| `GET /sample/{name}` | Return up to 20 synthetic rows from an approved relation. |
| `GET /history` and `GET /history.csv` | Read or export filtered, paginated audit records. |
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

[Database Explorer screenshot](docs/screenshots/database-explorer.png) · [Query History and Security screenshot](docs/screenshots/query-history.png) · [Evaluation and Benchmarks screenshot](docs/screenshots/evaluation.png)

## Release verification

```bash
ruff check .
ruff format --check .
QUERYGUARD_TEST_POSTGRES=1 pytest -q
python -m queryguard.benchmark --output /tmp/queryguard-results.json
```

The release benchmark checked 48 questions, reconciled 43 reference outputs, and blocked all 27 statements in the SQL security set. All 91 automated tests passed. In a separate 12-question live run, Gemini 3.5 Flash-Lite answered 4 of 7 answerable questions and handled 4 of 5 expected clarifications. All 7 generated queries passed validation and executed. [Benchmark report](benchmarks/REPORT.md)

To run a bounded live evaluation, first confirm project quotas and configure Gemini, then supply `--live-max-questions` and a quota-appropriate `--live-delay` in seconds. The report records mock and live runs separately.

The screenshots were captured with Playwright on a running local app. To reproduce them, install the `screenshots` extra, start the API with the mock provider and run the dashboard from the repository root, then run `python scripts/capture_dashboard.py`. The capture adds a rejected validation and an approved retail query to local audit history. [Playwright browser launch options](https://playwright.dev/python/docs/api/class-browsertype)

For live screenshots, start the API with `QUERYGUARD_PROVIDER=gemini python -m queryguard.api` and run `python scripts/capture_dashboard.py --provider gemini` after recording a live benchmark. The capture makes one Gemini generation request and executes the reviewed read-only draft. [Live query screenshot](docs/screenshots/ask-database-gemini.png) · [Live evaluation screenshot](docs/screenshots/evaluation-gemini.png)

## Known limitations

- The offline provider answers its fixed fixture questions. Open-ended generation requires Gemini credentials, a compatible model, and project quota.
- The validator supports a conservative PostgreSQL subset, and the dashboard summarizes only returned rows.
- SQLite auditing and the localhost services are designed for one trusted operator using synthetic data. Multi-user or production use requires further review.

[Release notes](CHANGELOG.md) · [Portfolio bullets and interview notes](docs/portfolio.md)
