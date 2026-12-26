import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from time import perf_counter

from sqlglot import parse
from sqlglot.errors import ParseError, TokenError

from queryguard.executor import ExecutionError, QueryResult, execute
from queryguard.llm import Provider, ProviderError
from queryguard.schema import BusinessSchema
from queryguard.validator import RejectedSQL, validate

DATA = Path("benchmarks")
NUMERIC_OIDS = frozenset({20, 21, 23, 700, 701, 1700})
ABS_TOLERANCE = Decimal("0.0000001")
REL_TOLERANCE = Decimal("0.00000001")
RUN_OPTIONS = {"max_rows": 500, "statement_timeout_ms": 3000, "lock_timeout_ms": 500}


@dataclass(frozen=True)
class Case:
    id: str
    difficulty: str
    question: str
    split: str
    expected: str
    ordered: bool
    reference_sql: str | None


def load_cases(path: Path = DATA / "questions.json") -> list[Case]:
    return [Case(**case) for case in json.loads(path.read_text())]


@dataclass(frozen=True)
class ExpectedResult:
    rows: list[list]
    type_oids: list[int]


def values_match(left, right, left_numeric, right_numeric) -> bool:
    if left is None or right is None:
        return left is None and right is None
    if left_numeric != right_numeric:
        return False
    if left_numeric:
        a, b = Decimal(str(left)), Decimal(str(right))
        if not a.is_finite() or not b.is_finite():
            return str(a) == str(b)
        return abs(a - b) <= max(ABS_TOLERANCE, REL_TOLERANCE * max(abs(a), abs(b)))
    return type(left) is type(right) and left == right


def equivalent(actual: QueryResult, expected: ExpectedResult, *, ordered: bool) -> bool:
    if actual.truncated or len(actual.rows) != len(expected.rows):
        return False
    if len(actual.type_oids) != len(expected.type_oids):
        return False
    numeric = [
        (a in NUMERIC_OIDS, b in NUMERIC_OIDS)
        for a, b in zip(actual.type_oids, expected.type_oids, strict=True)
    ]

    def row_matches(left, right):
        return all(
            values_match(a, b, an, bn) for a, b, (an, bn) in zip(left, right, numeric, strict=True)
        )

    if ordered:
        return all(row_matches(a, b) for a, b in zip(actual.rows, expected.rows, strict=True))
    if all(not an and not bn for an, bn in numeric):
        return sorted(actual.rows, key=json.dumps) == sorted(expected.rows, key=json.dumps)

    # A one-to-one match preserves multiplicity even when tolerance intervals overlap.
    edges = [
        [j for j, target in enumerate(expected.rows) if row_matches(row, target)]
        for row in actual.rows
    ]
    matches: dict[int, int] = {}

    def assign(index: int, visited: set[int]) -> bool:
        for j in edges[index]:
            if j in visited:
                continue
            visited.add(j)
            if j not in matches or assign(matches[j], visited):
                matches[j] = index
                return True
        return False

    return all(assign(i, set()) for i in range(len(actual.rows)))


def reference_results(cases: list[Case], schema: BusinessSchema) -> dict[str, ExpectedResult]:
    expected = {}
    for case in cases:
        if case.reference_sql is None:
            continue
        try:
            result = execute(validate(case.reference_sql, schema.names), **RUN_OPTIONS)
        except (ExecutionError, RejectedSQL) as exc:
            raise ValueError(f"{case.id} reference query failed: {exc}") from None
        if result.truncated:
            raise ValueError(f"{case.id} reference result exceeds the evaluation row cap.")
        rows = result.rows if case.ordered else sorted(result.rows, key=json.dumps)
        expected[case.id] = ExpectedResult(rows, result.type_oids)
    return expected


def evaluate_case(
    case: Case, schema: BusinessSchema, expected: ExpectedResult | None, provider: Provider
) -> dict:
    start = perf_counter()
    row = {
        "id": case.id,
        "question": case.question,
        "difficulty": case.difficulty,
        "split": case.split,
        "expected": case.expected,
        "status": "",
        "sql_generated": False,
        "syntax_valid": False,
        "accepted": False,
        "executed": False,
        "generation_ms": None,
        "validation_ms": None,
        "postgres_ms": None,
        "tokens": None,
        "model": None,
    }

    def finish(status):
        row["status"] = status
        row["end_to_end_ms"] = (perf_counter() - start) * 1000
        return row

    try:
        generation = provider.generate(case.question, schema)
    except ProviderError as exc:
        row["generation_ms"] = (perf_counter() - start) * 1000
        return finish(exc.code)

    row.update(
        generation_ms=generation.duration_ms, tokens=generation.total_tokens, model=generation.model
    )
    if generation.draft.clarification_required:
        return finish("clarified" if expected is None else "unexpected_clarification")

    row["sql_generated"] = True
    began_validation = perf_counter()
    try:
        approved = validate(generation.draft.sql, schema.names)
    except RejectedSQL as exc:
        row["validation_ms"] = (perf_counter() - began_validation) * 1000
        if exc.kind == "sql_policy":
            try:
                row["syntax_valid"] = any(parse(generation.draft.sql, read="postgres"))
            except (ParseError, TokenError, RecursionError):
                pass
        return finish(exc.kind)
    row.update(
        validation_ms=(perf_counter() - began_validation) * 1000, syntax_valid=True, accepted=True
    )
    try:
        result = execute(approved, **RUN_OPTIONS)
    except ExecutionError as exc:
        row["postgres_ms"] = exc.duration_ms
        return finish(exc.code)

    row.update(executed=True, postgres_ms=result.duration_ms)
    if expected is not None and equivalent(result, expected, ordered=case.ordered):
        return finish("correct")
    return finish("incorrect")
