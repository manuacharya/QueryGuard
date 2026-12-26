import psycopg
import pytest

from queryguard.config import db_params
from queryguard.seed import fixtures


def test_seed_reproducibility():
    data = fixtures()
    assert data == fixtures()
    assert {
        name: len(data[name]) for name in ("customers", "products", "orders", "order_items")
    } == {
        "customers": 5000,
        "products": 200,
        "orders": 20000,
        "order_items": 50000,
    }
    assert len({row[3].month for row in data["orders"]}) == 12


@pytest.mark.postgres
def test_seeded_database_integrity(postgres):
    with psycopg.connect(**db_params()) as conn:
        assert conn.execute("SELECT count(*) FROM order_items").fetchone() == (50000,)
        assert conn.execute(
            """
            SELECT count(*) FROM orders o LEFT JOIN payments p ON p.order_id = o.id
            LEFT JOIN (
                SELECT order_id, sum(round(quantity * unit_price * (1-discount_rate), 2)) AS total
                FROM order_items GROUP BY order_id
            ) i ON i.order_id = o.id
            WHERE i.total IS NULL
               OR (o.status = 'completed' AND p.captured_amount IS DISTINCT FROM i.total)
               OR (o.status = 'cancelled' AND p.order_id IS NOT NULL)
            """
        ).fetchone() == (0,)
        assert conn.execute(
            """
            SELECT count(*) FROM returns r
            JOIN order_items i ON i.id = r.order_item_id JOIN orders o ON o.id = i.order_id
            WHERE r.quantity > i.quantity OR o.status <> 'completed' OR r.returned_on < o.ordered_on
            """
        ).fetchone() == (0,)
