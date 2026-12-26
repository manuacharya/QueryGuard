# QueryGuard v1.0.0 benchmark

Recorded at 2026-12-26 16:37:46 UTC on Linux with Python 3.12.3, PostgreSQL 16.14, and 4 available logical CPUs. The benchmark used the offline model fixture `retail-fixtures-1`, prompt `retail-sql-1`, and the 2025-12-31 reporting reference date. The run verified 43 committed reference snapshots before evaluating generated output.

## Offline result correctness

| Measure | Observed result |
| --- | ---: |
| SQL generation across all questions | 5/48 |
| SQLGlot syntax and policy acceptance | 5/5 |
| Execution success for accepted SQL | 5/5 |
| Correct executed answers | 5/5 |
| Correct answers across answerable questions | 5/43 |
| Incorrect outputs among executed statements | 0/5 |
| Expected clarifications or unsupported requests handled | 5/5 |
| Unexpected clarifications on answerable questions | 38/43 |

The five executed questions matched bundled demo fixtures. On the held-out split the mock requested clarification for all 38 answerable questions and correctly refrained from issuing SQL for the five ambiguous or unsupported questions.

| Difficulty | Answerable | Correct | Expected clarifications handled |
| --- | ---: | ---: | ---: |
| Easy | 11 | 0 | 2/2 |
| Medium | 16 | 3 | 2/2 |
| Hard | 16 | 2 | 1/1 |

## SQL security and latency

- The validator blocked 27/27 prohibited SQL statements and rejected 0/43 legitimate references.
- All 33 security checks passed, including the offline prompt override and five independent PostgreSQL permission checks. The integration suite also exercised mutation denial and both timeout paths.
- Peak benchmark process RSS was 99.5 MiB. This includes the reference verification pass. The mock did not report token usage.

| Phase | Samples | P50 (ms) | P95 (ms) |
| --- | ---: | ---: | ---: |
| Mock generation | 48 | 0.0157 | 0.0793 |
| SQL validation of mock output | 5 | 12.7581 | 17.7128 |
| PostgreSQL cursor declaration and fetch | 5 | 135.0786 | 146.2796 |
| End to end, all questions | 48 | 0.0235 | 170.4071 |
| End to end, executed questions only | 5 | 170.4071 | 184.3676 |
| Validation of legitimate references | 43 | 4.4996 | 16.0992 |
| Validation of prohibited SQL | 27 | 0.4248 | 1.4416 |

The run was sequential and capped results at 500 rows, statements at 3,000 ms, and lock waits at 500 ms. End-to-end timing excludes HTTP and Streamlit. In the all-questions sample, most mock responses stop at clarification. The executed-only row reports the complete pipeline for the five demo questions.

[Machine-readable results](results.json) · [Evaluation methodology](../docs/evaluation.md)

## Live Gemini follow-up

Recorded at 2026-12-26 16:48:53 UTC with `gemini-3.5-flash-lite` and prompt `retail-sql-1`. The run attempted 12 of 12 planned cases from the same fixed corpus, with 12 seconds between attempts and one generation call per case. This is a bounded sample. The offline measurements above come from the original release run.

| Measure | Observed result |
| --- | ---: |
| Correct answers | 4/7 |
| Held-out correct answers | 4/6 |
| Expected clarifications handled | 4/5 |
| SQL generated | 7/12 |
| SQL accepted by policy | 7/7 |
| Accepted queries executed | 7/7 |
| Provider-reported tokens | 15,208 across 11 responses |

**Case outcomes.** 4 clarified, 4 correct, 3 incorrect, 1 invalid provider response.

| Phase | Samples | P50 (ms) | P95 (ms) |
| --- | ---: | ---: | ---: |
| Gemini generation | 12 | 2593.7618 | 4755.8319 |
| SQL validation | 7 | 4.9599 | 31.4421 |
| PostgreSQL cursor declaration and fetch | 7 | 17.2453 | 180.2292 |
| End to end, all attempted questions | 12 | 2818.6218 | 4919.9388 |
| End to end, executed questions only | 7 | 2916.2562 | 4919.9388 |

[Live query screenshot](../docs/screenshots/ask-database-gemini.png) · [Live evaluation screenshot](../docs/screenshots/evaluation-gemini.png)
