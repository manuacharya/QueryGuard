from dataclasses import dataclass

import psycopg

from queryguard.config import db_params

SCHEMA = "retail"
RELATIONS = (
    "branches",
    "categories",
    "customers",
    "order_items",
    "orders",
    "payments",
    "products",
    "regions",
    "returns",
)

DESCRIPTIONS = {
    "id": "Synthetic unique identifier",
    "name": "Synthetic display name",
    "region_id": "Region where the branch operates",
    "home_region_id": "Customer's home region",
    "category_id": "Product category identifier",
    "segment": "Customer segment (consumer, business, or loyalty)",
    "branch_id": "Branch credited with the sale, including online orders",
    "customer_id": "Synthetic customer identifier",
    "order_id": "Order identifier",
    "order_item_id": "Order line identifier",
    "product_id": "Product identifier",
    "ordered_on": "Date the order was placed",
    "returned_on": "Date the return was received",
    "list_price": "Catalog unit price in USD",
    "unit_price": "Unit price at checkout before discounts in USD",
    "unit_cost": "Unit merchandise cost in USD",
    "quantity": "Number of units",
    "discount_rate": "Fraction off checkout price, from 0 to 1",
    "captured_amount": "Original payment captured in USD before returns",
    "status": "Order outcome (completed or cancelled)",
    "channel": "Order channel (online or store)",
    "method": "Payment method (card, wallet, cash, or bank)",
    "reason": "Synthetic return reason",
}

GLOSSARY = {
    "revenue": (
        "Net merchandise revenue in USD. Use completed orders only. Per order line, "
        "round(quantity * unit_price * (1 - discount_rate), 2) less the separately rounded "
        "equivalent for returned quantity. Attribute net sales and returns to the original "
        "order date unless asked about returns received. "
        "Include returns through the reference date."
    ),
    "gross_profit": (
        "Net merchandise revenue less unit_cost times retained units of completed order items. "
        "Returned units reverse merchandise cost. Shipping, taxes and overhead are excluded."
    ),
    "average_order_value": (
        "Net revenue divided by completed order count, including fully returned orders."
    ),
    "return_rate": (
        "Percentage of completed orders with at least one returned line, counted once per order. "
        "Apply the reference date to returned_on. For unit return rate, use returned units "
        "divided by units sold on completed orders."
    ),
    "repeat_customers": "Customers with at least two completed orders within the requested period.",
    "sales_contribution": (
        "Group net revenue divided by total net revenue in the same scope, "
        "expressed as a percentage."
    ),
    "order_status": (
        "Completed orders contribute to sales and returns. Cancelled orders contribute only "
        "to explicitly requested order counts or cancellation analysis."
    ),
    "transaction_grain": (
        "Orders are transactions and order_items are their lines. Payments has one captured "
        "payment per completed order. Returns has at most one return per line and may be partial. "
        "Never sum an order-level payment once per line. Use the sale branch's region for sales."
    ),
}

CATALOG_SCOPE = """
    FROM pg_catalog.pg_class c
    JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = %s AND c.relname = ANY(%s) AND c.relkind IN ('r', 'p', 'v', 'm')
      AND pg_catalog.has_table_privilege(c.oid, 'SELECT')
"""


@dataclass(frozen=True)
class Column:
    name: str
    data_type: str
    description: str


@dataclass(frozen=True)
class ForeignKey:
    columns: tuple[str, ...]
    target_table: str
    target_columns: tuple[str, ...]


@dataclass(frozen=True)
class Relation:
    name: str
    kind: str
    columns: tuple[Column, ...]
    primary_key: tuple[str, ...]
    foreign_keys: tuple[ForeignKey, ...]


@dataclass(frozen=True)
class BusinessSchema:
    relations: tuple[Relation, ...]

    @property
    def names(self) -> frozenset[str]:
        return frozenset(relation.name for relation in self.relations)

    def prompt_context(self) -> str:
        lines = [f"Authorized schema: {SCHEMA}"]
        for relation in self.relations:
            columns = ", ".join(
                f"{col.name} {col.data_type} ({col.description})" for col in relation.columns
            )
            lines.append(f"{relation.name} [{relation.kind}]: {columns}")
            if relation.primary_key:
                lines.append(f"  PK: {', '.join(relation.primary_key)}")
            for fk in relation.foreign_keys:
                lines.append(
                    f"  FK: ({', '.join(fk.columns)}) -> "
                    f"{fk.target_table}({', '.join(fk.target_columns)})"
                )
        lines.extend(f"{name}: {definition}" for name, definition in GLOSSARY.items())
        return "\n".join(lines)


def discover_schema() -> BusinessSchema:
    scope = (SCHEMA, list(RELATIONS))
    with psycopg.connect(**db_params()) as conn:
        columns = conn.execute(
            f"""
            WITH allowed AS (SELECT c.* {CATALOG_SCOPE})
            SELECT c.relname, c.relkind, a.attname,
                   pg_catalog.format_type(a.atttypid, a.atttypmod)
            FROM allowed c JOIN pg_catalog.pg_attribute a ON a.attrelid = c.oid
            WHERE a.attnum > 0 AND NOT a.attisdropped
            ORDER BY c.relname, a.attnum
            """,
            scope,
        ).fetchall()
        keys = conn.execute(
            f"""
            WITH allowed AS (SELECT c.* {CATALOG_SCOPE})
            SELECT source.relname, k.contype, target.relname,
                   array_agg(a.attname::text ORDER BY pair.position),
                   array_agg(b.attname::text ORDER BY pair.position)
            FROM pg_catalog.pg_constraint k
            JOIN allowed source ON source.oid = k.conrelid
            LEFT JOIN allowed target ON target.oid = k.confrelid
            CROSS JOIN LATERAL unnest(k.conkey, k.confkey) WITH ORDINALITY
                AS pair(source_num, target_num, position)
            JOIN pg_catalog.pg_attribute a ON a.attrelid = source.oid
               AND a.attnum = pair.source_num
            LEFT JOIN pg_catalog.pg_attribute b ON b.attrelid = target.oid
               AND b.attnum = pair.target_num
            WHERE k.contype = 'p' OR (k.contype = 'f' AND target.oid IS NOT NULL)
            GROUP BY source.relname, k.contype, target.relname, k.oid
            ORDER BY source.relname, k.contype, target.relname, k.conname
            """,
            scope,
        ).fetchall()

    by_relation: dict[str, list[Column]] = {}
    kinds = {}
    for name, kind, column, data_type in columns:
        by_relation.setdefault(name, []).append(
            Column(
                column, data_type, DESCRIPTIONS.get(column, column.replace("_", " ").capitalize())
            )
        )
        kinds[name] = {"v": "view", "m": "materialized view"}.get(kind, "table")
    primary = {}
    foreign: dict[str, list[ForeignKey]] = {}
    for name, kind, target, source_cols, target_cols in keys:
        if kind == "p":
            primary[name] = tuple(source_cols)
        else:
            foreign.setdefault(name, []).append(
                ForeignKey(tuple(source_cols), target, tuple(target_cols))
            )
    return BusinessSchema(
        tuple(
            Relation(
                name, kinds[name], tuple(cols), primary.get(name, ()), tuple(foreign.get(name, ()))
            )
            for name, cols in by_relation.items()
        )
    )
