SET search_path = retail, pg_catalog;
CREATE TABLE regions (
    id integer PRIMARY KEY,
    name varchar(24) UNIQUE NOT NULL
);
CREATE TABLE branches (
    id integer PRIMARY KEY,
    region_id integer NOT NULL REFERENCES regions,
    name varchar(40) UNIQUE NOT NULL
);
CREATE TABLE customers (
    id integer PRIMARY KEY,
    home_region_id integer NOT NULL REFERENCES regions,
    segment varchar(24) NOT NULL CHECK (segment IN ('consumer', 'business', 'loyalty'))
);
CREATE TABLE categories (
    id integer PRIMARY KEY,
    name varchar(32) UNIQUE NOT NULL
);
CREATE TABLE products (
    id integer PRIMARY KEY,
    category_id integer NOT NULL REFERENCES categories,
    name varchar(64) UNIQUE NOT NULL,
    list_price numeric(10,2) NOT NULL CHECK (list_price > 0),
    unit_cost numeric(10,2) NOT NULL CHECK (unit_cost BETWEEN 0 AND list_price)
);
CREATE TABLE orders (
    id integer PRIMARY KEY,
    customer_id integer NOT NULL REFERENCES customers,
    branch_id integer NOT NULL REFERENCES branches,
    ordered_on date NOT NULL,
    status varchar(12) NOT NULL CHECK (status IN ('completed', 'cancelled')),
    channel varchar(12) NOT NULL CHECK (channel IN ('online', 'store'))
);
CREATE TABLE order_items (
    id integer PRIMARY KEY,
    order_id integer NOT NULL REFERENCES orders,
    product_id integer NOT NULL REFERENCES products,
    quantity integer NOT NULL CHECK (quantity > 0),
    unit_price numeric(10,2) NOT NULL CHECK (unit_price > 0),
    unit_cost numeric(10,2) NOT NULL CHECK (unit_cost >= 0),
    discount_rate numeric(5,4) NOT NULL CHECK (discount_rate BETWEEN 0 AND 1)
);
CREATE TABLE payments (
    order_id integer PRIMARY KEY REFERENCES orders,
    method varchar(16) NOT NULL CHECK (method IN ('card', 'wallet', 'cash', 'bank')),
    captured_amount numeric(12,2) NOT NULL CHECK (captured_amount >= 0)
);
CREATE TABLE returns (
    order_item_id integer PRIMARY KEY REFERENCES order_items,
    returned_on date NOT NULL,
    quantity integer NOT NULL CHECK (quantity > 0),
    reason varchar(24) NOT NULL
);
CREATE INDEX ON branches (region_id);
CREATE INDEX ON customers (home_region_id);
CREATE INDEX ON products (category_id);
CREATE INDEX ON orders (customer_id);
CREATE INDEX ON orders (branch_id);
CREATE INDEX ON orders (ordered_on);
CREATE INDEX ON order_items (order_id);
CREATE INDEX ON order_items (product_id);
CREATE INDEX ON returns (returned_on);
GRANT SELECT ON regions, branches, customers, categories, products, orders, order_items,
    payments, returns TO queryguard_reader;
