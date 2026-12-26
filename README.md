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
