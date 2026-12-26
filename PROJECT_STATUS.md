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
