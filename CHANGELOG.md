# Changelog

## Live evaluation follow-up

- Recorded a 12-question Gemini 3.5 Flash-Lite evaluation against the existing reference corpus and preserved the offline benchmark.
- Captured the live Gemini query and evaluation views from the local dashboard.

## v1.0.0

- Released the complete local application with reproducible benchmark results, four browser-captured dashboard screenshots, setup and security documentation, and portfolio material.
- The release reconciled 43 reference outputs, blocked all 27 prohibited SQL statements, and recorded no false rejections in the 43-query legitimate reference set.

## v0.9.0

- Added a 48-question evaluation corpus, 43 expected result snapshots, security regression cases, and a GitHub Actions workflow.

## v0.8.0

- Added the four-page Streamlit dashboard, reviewed-draft execution, synthetic samples and CSV downloads.

## v0.7.0

- Added deterministic business observations, filtered SQLite history, CSV export and rejection statistics.

## v0.6.0

- Added deterministic chart selection and Plotly rendering for KPI, bar, line, donut and scatter views with table fallback.

## v0.5.0

- Added the localhost FastAPI endpoints for schema, generation, validation, execution, history and statistics.
- Added read-only server-side execution with row limits, timeouts and a single sanitized regeneration attempt.
- Added persistent SQLite audit records and end-to-end PostgreSQL verification.

## v0.4.0

- Added deny-by-default SQLGlot validation, scoped relation resolution, and query complexity limits.
- Verified PostgreSQL reader privileges independently of the SQL validator.

## v0.3.0

- Added versioned Gemini structured generation and a labeled offline mock.
- Added model discovery and sanitized provider error handling.

## v0.2.0

- Added allowlisted PostgreSQL schema discovery and model context with column descriptions and relationships.
- Documented retail metrics and transaction grain.

## v0.1.0

- Added the PostgreSQL Compose service, separate initialization and reader identities, and the nine-table synthetic retail dataset.
- Added the deterministic seed and PostgreSQL integration checks for relational and financial integrity.
