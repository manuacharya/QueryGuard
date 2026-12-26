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
