# Portfolio notes

## Resume bullets

- Built QueryGuard, a local Text-to-SQL analytics app that connects structured Gemini or deterministic mock output to FastAPI, PostgreSQL, and a four-page Streamlit dashboard.
- Implemented deny-by-default SQLGlot validation and independent PostgreSQL permissions, blocking 27 of 27 prohibited SQL cases and accepting all 43 legitimate reference queries in the release benchmark.
- Built a 48-question execution-equivalence evaluation and automated 91 checks covering reference reconciliation, database privileges, timeouts, bounded results, visualization, and audit persistence.

## Interview questions

1. **Why use an AST for SQL validation?** SQLGlot exposes nested CTEs, functions, joins, and referenced relations. QueryGuard checks those structures and renders the approved statement before execution.
2. **How is PostgreSQL protected independently?** A separate reader can select approved retail relations. It lacks owner membership, write privileges, schema creation rights, and temporary-table access. Its transactions default to read-only.
3. **How do row limits preserve aggregate semantics?** A server-side cursor fetches only the display budget plus one row after PostgreSQL applies the original aggregation, ordering, or ranking.
4. **What does Gemini receive?** The user’s business question, a compact authorized schema, the glossary, and the fixed reporting date. For an eligible retry it receives a sanitized error category.
5. **How do retries work?** The query endpoint allows one additional attempt for SQL syntax or supported schema/type errors. The regenerated SQL passes the same policy checks.
6. **Why compare results rather than SQL strings?** Different joins, CTEs, and filters can produce the same correct result. The evaluator compares values, preserving duplicates and order when the question requires it.
7. **How do you calculate net revenue?** Sum completed checkout line amounts after discount and subtract the independently rounded refunded amounts for eligible returned units.
8. **What makes the results reproducible?** A fixed random seed, a versioned prompt, a fixed reference date, committed expected results, pinned direct dependencies, and a PostgreSQL integration workflow.
9. **What did the live benchmark measure?** Gemini 3.5 Flash-Lite returned matching results for 4 of 7 answerable questions, including 4 of 6 held-out answerable questions. All 7 generated queries passed the policy and executed, demonstrating that SQL safety and answer correctness are separate outcomes.
10. **When does the dashboard use a table?** Tables handle empty, highly detailed, or otherwise unsuitable results. Chart options depend on column types, missing values, and category counts.
