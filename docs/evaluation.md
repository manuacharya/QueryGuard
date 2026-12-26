# Evaluation methodology

The corpus contains 48 fixed business questions across easy, medium, and hard difficulty. Five overlap with bundled demo prompts and are labeled `demo`. The other 43 are held out from the demo fixtures. The corpus includes 43 answerable questions, three ambiguous questions, and two requests outside the schema. The fixed reporting reference date is December 31, 2025.

Each answerable question has hand-written reference SQL and an expected result snapshot from the seeded PostgreSQL database. The integration suite reruns every reference and reconciles the snapshots. Cross-checks cover customer and product counts, order volumes, running revenue totals, category shares, profit, and missing values in period comparisons. Several demo references use order-level payment totals less valid refunds to independently check generated order-line calculations.

The evaluator compares columns by position and ignores alias spelling. Order matters for explicitly ranked or chronological results. Other results are compared as multisets with one-to-one row matching, retaining duplicate counts and SQL NULLs. PostgreSQL numeric types use absolute tolerance of 1e-7 or relative tolerance of 1e-8, whichever is larger. Numeric text remains text. Results truncated by the 500-row execution limit receive no correctness credit.

The evaluation records SQL generation, SQLGlot syntax parsing, policy acceptance, execution success, correct and incorrect answers, and clarification handling separately. Correct-answer rates use answerable questions as the denominator. The incorrect-answer rate uses executed outputs as the denominator. Syntax and policy rates use generated SQL, execution success uses accepted statements, and clarification accuracy uses ambiguous and unsupported questions. Rate fields are absent where the denominator is zero.

The separate SQL security set sends statements to the validator only. Integration tests check actual permissions on the isolated synthetic PostgreSQL database and confirm that refused statements never enter the application execution path. CI runs the mock provider without network model calls.

Timing uses sequential, single-process measurements with one generation attempt per case. End-to-end timing includes generation, validation, PostgreSQL and result comparison. SQL execution timing measures cursor declaration and fetch. Percentiles use nearest rank. No prompt changes are driven by held-out scores.
