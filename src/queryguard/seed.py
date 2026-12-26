from collections.abc import Sequence
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from random import Random

import psycopg
from psycopg import sql

from queryguard.config import db_params

SEED = 20250101
START = date(2025, 1, 1)
REGIONS = ["North", "South", "East", "West"]
CATEGORIES = ["Electronics", "Home", "Sports", "Apparel", "Books"]


def fixtures(seed: int = SEED) -> dict[str, list[tuple]]:
    rng = Random(seed)
    regions = list(enumerate(REGIONS, 1))
    branches = [(i, (i - 1) % 4 + 1, f"Branch {i:02}") for i in range(1, 11)]
    customers = [
        (i, rng.randint(1, 4), rng.choices(["consumer", "business", "loyalty"], [7, 1, 2])[0])
        for i in range(1, 5001)
    ]
    categories = list(enumerate(CATEGORIES, 1))
    products = []
    for i in range(1, 201):
        category = (i - 1) // 40
        minimum, maximum = [
            (4500, 70000),
            (1200, 30000),
            (2100, 27000),
            (1600, 12500),
            (600, 3800),
        ][category]
        price = rng.randint(minimum, maximum)
        cost = price * rng.randint(39, 76) // 100
        products.append(
            (i, category + 1, f"{CATEGORIES[category]} {i:03}", money(price), money(cost))
        )

    days = [START + timedelta(days=i) for i in range(365)]
    sale_days = rng.choices(days, [2.2 if day.month >= 11 else 1 for day in days], k=20000)
    customer_choices = rng.choices(
        customers, [4 if row[2] == "loyalty" else 1 for row in customers], k=20000
    )
    sizes = [2, 3] * 10000
    rng.shuffle(sizes)
    orders, items, payments, returns = [], [], [], []
    for order_id, (day, customer, size) in enumerate(zip(sale_days, customer_choices, sizes), 1):
        customer_id, home_region, _ = customer
        branch = rng.choices(branches, [4 if row[1] == home_region else 1 for row in branches])[0]
        cancelled = rng.random() < 0.045
        channel = rng.choices(["online", "store"], [3, 2])[0]
        orders.append(
            (
                order_id,
                customer_id,
                branch[0],
                day,
                "cancelled" if cancelled else "completed",
                channel,
            )
        )
        total = Decimal("0")
        for _ in range(size):
            product_id, category_id, _, price, cost = products[int(rng.random() ** 1.35 * 200)]
            quantity = rng.choices([1, 2, 3, 4], [70, 20, 8, 2])[0]
            discount = money(rng.choices([0, 5, 10, 15, 25], [50, 12, 18, 15, 5])[0])
            item_id = len(items) + 1
            items.append((item_id, order_id, product_id, quantity, price, cost, discount))
            total += (quantity * price * (1 - discount)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            if not cancelled and rng.random() < (0.09 if category_id == 4 else 0.035):
                returns.append(
                    (
                        item_id,
                        day + timedelta(days=rng.randint(1, 21)),
                        rng.randint(1, quantity),
                        rng.choice(["fit", "changed mind", "defect"]),
                    )
                )
        if not cancelled:
            methods = ["card", "wallet", "bank"] if channel == "online" else ["card", "cash"]
            payments.append((order_id, rng.choice(methods), total))
    return {
        "regions": regions,
        "branches": branches,
        "customers": customers,
        "categories": categories,
        "products": products,
        "orders": orders,
        "order_items": items,
        "payments": payments,
        "returns": returns,
    }


def money(cents: int) -> Decimal:
    return Decimal(cents).scaleb(-2)


def seed_database(data: dict[str, Sequence[tuple]]) -> None:
    with psycopg.connect(**db_params(owner=True)) as connection, connection.cursor() as cursor:
        names = [sql.Identifier("retail", table) for table in data]
        cursor.execute(sql.SQL("TRUNCATE {}").format(sql.SQL(", ").join(names)))
        for name, rows in zip(names, data.values(), strict=True):
            with cursor.copy(sql.SQL("COPY {} FROM STDIN").format(name)) as copy:
                for row in rows:
                    copy.write_row(row)
        for name in names:
            cursor.execute(sql.SQL("ANALYZE {}").format(name))


if __name__ == "__main__":
    data = fixtures()
    seed_database(data)
    print("Seeded synthetic data:", {table: len(rows) for table, rows in data.items()})
