from dataclasses import dataclass
from typing import Literal, NoReturn

from sqlglot import ErrorLevel, exp, parse
from sqlglot.errors import OptimizeError, ParseError, TokenError, UnsupportedError
from sqlglot.optimizer.normalize_identifiers import normalize_identifiers
from sqlglot.optimizer.scope import Scope, traverse_scope

from queryguard.prompts import MAX_SQL_LENGTH
from queryguard.schema import SCHEMA

# Exact AST class names. Unknown nodes are rejected before SQL serialization.
NODES = frozenset(
    """
    Select From Join Table TableAlias Identifier Column Star Alias
    With CTE Subquery Union Paren Distinct Where Group Having Order Ordered Limit Offset
    Window WindowSpec Filter
    Literal Null Boolean Case If
    And Or Not EQ NEQ GT GTE LT LTE Is Between In Exists Like ILike Neg Add Sub Mul Div Mod
    DataType DataTypeParam Interval Var
""".split()
)

FUNCTIONS = frozenset(
    """
    Abs Avg Cast Ceil Coalesce Count DateTrunc DenseRank Extract Floor Greatest Lag Lead
    Least Lower Max Min Nullif Rank Round RowNumber Sum TimeToStr TimestampTrunc Upper
""".split()
)

DATATYPES = frozenset(
    """
    BIGINT BOOLEAN DATE DECIMAL DOUBLE FLOAT INT SMALLINT TEXT TIMESTAMP TIMESTAMPTZ VARCHAR
""".split()
)

DATE_UNITS = frozenset(
    """
    CENTURY DAY DECADE DOW DOY EPOCH HOUR ISODOW ISOYEAR MICROSECONDS
    MILLENNIUM MILLISECONDS MINUTE MONTH QUARTER SECOND WEEK YEAR
    """.split()
)

MAX_NODES = 500
MAX_DEPTH = 40
MAX_JOINS = 8
SYSTEM_COLUMNS = frozenset({"ctid", "tableoid", "xmin", "xmax", "cmin", "cmax"})


@dataclass(frozen=True)
class ValidatedQuery:
    sql: str


class RejectedSQL(Exception):
    def __init__(self, kind: Literal["sql_syntax", "sql_policy"], message: str):
        super().__init__(message)
        self.kind = kind


def reject(message: str) -> NoReturn:
    raise RejectedSQL("sql_policy", message)


def has_key_equality(condition: exp.Expression) -> bool:
    if isinstance(condition, exp.Paren):
        return has_key_equality(condition.this)
    if isinstance(condition, exp.And):
        return has_key_equality(condition.this) or has_key_equality(condition.expression)
    if isinstance(condition, exp.EQ):
        left, right = condition.this, condition.expression
        return (
            isinstance(left, exp.Column)
            and isinstance(right, exp.Column)
            and bool(left.table and right.table)
            and left.table != right.table
        )
    return False


def validate(statement: str, relations: frozenset[str]) -> ValidatedQuery:
    try:
        return _validate(statement, relations)
    except (OptimizeError, UnsupportedError, RecursionError):
        reject("The query uses unsupported syntax or exceeds the complexity limit.")


def _validate(statement: str, relations: frozenset[str]) -> ValidatedQuery:
    if not statement.strip() or len(statement) > MAX_SQL_LENGTH or "\x00" in statement:
        reject(f"SQL must contain 1 to {MAX_SQL_LENGTH} characters.")

    try:
        statements = [node for node in parse(statement, read="postgres") if node is not None]
    except (ParseError, TokenError):
        raise RejectedSQL("sql_syntax", "Use valid PostgreSQL SELECT syntax.") from None

    if len(statements) != 1:
        reject("Submit one SELECT statement at a time.")
    tree = statements[0]
    if type(tree) not in (exp.Select, exp.Union):
        reject("Only read-only SELECT queries are allowed.")

    normalize_identifiers(tree, dialect="postgres")
    joins = 0
    for index, node in enumerate(tree.walk(), 1):
        if index > MAX_NODES or node.depth > MAX_DEPTH:
            reject("Simplify the query to stay within the complexity limit.")
        name = type(node).__name__
        if node.comments:
            reject("Remove SQL comments before submitting the query.")
        if name not in NODES and name not in FUNCTIONS:
            if isinstance(node, exp.Func):
                reject("Use only the approved analytical functions.")
            reject(f"The SQL clause or expression {name} is not supported.")
        if isinstance(node, exp.With) and node.args.get("recursive"):
            reject("Recursive CTEs are disabled.")
        if isinstance(node, exp.Join):
            joins += 1
            if joins > MAX_JOINS:
                reject("Reduce the number of joins.")
            if node.args.get("method") or not (node.args.get("on") or node.args.get("using")):
                reject("Every join needs an explicit ON or USING condition.")
            if node.kind not in ("", "INNER", "OUTER") or node.side not in (
                "",
                "LEFT",
                "RIGHT",
                "FULL",
            ):
                reject("Use a standard inner or outer join.")
            condition = node.args.get("on")
            if condition is not None and not has_key_equality(condition):
                reject("Join with USING or an equality between qualified columns.")
        if isinstance(node, exp.Column) and (node.catalog or node.name.lower() in SYSTEM_COLUMNS):
            reject("Only business columns are allowed.")
        if isinstance(node, exp.DataType) and node.this.name not in DATATYPES:
            reject("Cast only to approved scalar PostgreSQL types.")
        if isinstance(node, exp.Var) and node.name.upper() not in DATE_UNITS:
            reject("Use an approved date or interval unit.")
        if isinstance(node, exp.Identifier) and len(node.name.encode("utf-8")) > 63:
            reject("Keep SQL identifiers within PostgreSQL's 63-byte limit.")
        if isinstance(node, exp.Literal) and len(node.this) > 200:
            reject("Shorten the SQL literal.")
        if isinstance(node, (exp.Limit, exp.Offset)):
            amount = node.expression
            if (
                not isinstance(amount, exp.Literal)
                or not amount.is_int
                or not 0 <= int(amount.this) <= 50000
            ):
                reject("LIMIT and OFFSET require a nonnegative integer no larger than 50000.")
        if isinstance(node, exp.Table) and set(node.args) - {"this", "db", "catalog", "alias"}:
            reject("Table modifiers are disabled.")

    seen_tables = set()
    for scope in traverse_scope(tree):
        for _, (reference, source) in scope.selected_sources.items():
            if not isinstance(reference, exp.Table):
                continue
            seen_tables.add(id(reference))
            if not isinstance(reference.this, exp.Identifier):
                reject("Only approved business tables and CTEs may be queried.")
            if isinstance(source, Scope) and not reference.db and not reference.catalog:
                continue
            if (
                reference.catalog
                or reference.db not in ("", SCHEMA)
                or reference.name not in relations
            ):
                reject("Use only approved relations in the retail schema.")
            reference.set("db", exp.to_identifier(SCHEMA))

    if any(id(table) not in seen_tables for table in tree.find_all(exp.Table)):
        reject("The query contains an unsupported table reference.")
    return ValidatedQuery(tree.sql(dialect="postgres", unsupported_level=ErrorLevel.RAISE))
