# QueryGuard project status

## v0.1.0 completed

- Implemented the Python 3.12 package, PostgreSQL Compose service, and deterministic synthetic retail data.
- Verified PostgreSQL health and 2 passing tests, including live checks for payment reconciliation and return integrity.
- Next milestone is automatic schema discovery and the business glossary.

## v0.2.0 completed

- Implemented reader-scoped schema discovery and a business glossary for reporting and prompt construction.
- Verified 3 passing PostgreSQL-enabled tests, including primary and foreign keys, column types, and catalog exclusion.
- Next milestone is structured SQL generation.

## v0.3.0 completed

- Implemented structured SQL drafts, prompt versioning, the Gemini SDK adapter, and a labeled deterministic mock.
- Verified 8 passing PostgreSQL-enabled tests. Gemini request shape, usage and errors were exercised through SDK stubs.
- Gemini model discovery reported missing credentials. Live model availability, quotas and generation remain unverified.
- Next milestone is SQL policy validation and independent PostgreSQL privilege tests.

## v0.4.0 completed

- Implemented SQLGlot AST validation with allowlisted SQL nodes, functions, relations and nested scopes.
- Verified 41 passing PostgreSQL-enabled tests. Independent privilege checks confirmed the reader cannot write to business tables or create temporary tables even in a read-write transaction.
- Next milestone is the FastAPI backend and controlled execution.

## v0.5.0 completed

- Implemented the seven localhost FastAPI endpoints, bounded PostgreSQL execution, one safe regeneration attempt for eligible errors, and persistent SQLite history and statistics.
- Verified 51 passing tests with PostgreSQL enabled. The suite covered row limits, aggregate accuracy, error recovery, statement and lock timeouts, policy rejections, and persistence after restart. Ruff lint and format checks and `pip check` passed. Starlette's test client emitted one AnyIO deprecation warning.
- Smoke-tested the running HTTP server through health, question execution and statistics. The labeled mock returned South as the highest-revenue region at USD 3,234,675.04, agreeing with an independent payment-and-returns calculation.
- Live Gemini access and project quotas remain unverified because a Gemini API key was unavailable.
- Work paused at the requested v0.5.0 boundary. v0.6.0 covers automatic visualization.

## v0.6.0 completed

- Verified four visualization tests covering chart families, sorting, missing values, numeric strings and detailed or empty results.
- Next milestone is business insights and audit reporting.

## v0.7.0 completed

- Verified 14 analytics and API tests, including persisted audit data, credential redaction and revenue reconciliation.
- Next milestone is the four-page dashboard.

## v0.8.0 completed

- Verified 11 API tests and a browser smoke test covering all four pages, actual mock-to-PostgreSQL query execution, a Plotly chart, schema samples and the evaluation empty state.
- Next milestone is fixed reference evaluation and CI.

## v0.9.0 completed

- Verified all 43 reference results against PostgreSQL and passed the complete 91-test suite. Local lint and formatting passed. Hosted GitHub Actions has not run.
- Next milestone is benchmark measurement, documentation, and browser screenshots.

## v1.0.0 completed

- Completed automated benchmarking and browser capture against the running v1.0.0 app.
- Passed 91 tests with PostgreSQL, Ruff lint and format checks, and pip dependency verification. Starlette emitted one AnyIO deprecation warning in its test client.
- All 33 reported security checks passed. Five offline mock executions matched references. No Gemini credential was available for live model or quota verification.
- Release completed and tagged locally. The repository and GitHub Actions workflow remain local pending publication approval.

## Live Gemini evaluation completed

- Ran a bounded 12-question Gemini 3.5 Flash-Lite evaluation with the fixed corpus and prompt `retail-sql-1`.
- Gemini matched 4 of 7 answerable references, including 4 of 6 held-out references, and handled 4 of 5 expected clarifications. All 7 generated queries passed validation and executed. One response failed structured output validation.
- Saved the live measurements and captured separate screenshots of the Gemini-generated query and the live benchmark view. Retained the original offline measurements.
- Verified 91 PostgreSQL-enabled tests and the local Chrome capture.
