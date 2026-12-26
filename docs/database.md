# Retail database

The seed creates 4 regions, 10 branches, 5,000 synthetic customers, 5 categories, 200 products, 20,000 orders, and 50,000 order lines. Payments are captured for completed orders, and eligible order lines can have one full or partial return. The simulation includes seasonal sales, repeat buyers, varied payment methods, and return receipts that can fall in January 2026. No real customer records are used.

```mermaid
erDiagram
    REGIONS ||--o{ BRANCHES : contains
    REGIONS ||--o{ CUSTOMERS : home_region
    BRANCHES ||--o{ ORDERS : records
    CUSTOMERS ||--o{ ORDERS : places
    CATEGORIES ||--o{ PRODUCTS : classifies
    PRODUCTS ||--o{ ORDER_ITEMS : sold_as
    ORDERS ||--|{ ORDER_ITEMS : includes
    ORDERS ||--o| PAYMENTS : settled_by
    ORDER_ITEMS ||--o| RETURNS : may_have

    REGIONS {
        integer id PK
        varchar name
    }
    BRANCHES {
        integer id PK
        integer region_id FK
        varchar name
    }
    CUSTOMERS {
        integer id PK
        integer home_region_id FK
        varchar segment
    }
    CATEGORIES {
        integer id PK
        varchar name
    }
    PRODUCTS {
        integer id PK
        integer category_id FK
        varchar name
        numeric list_price
        numeric unit_cost
    }
    ORDERS {
        integer id PK
        integer customer_id FK
        integer branch_id FK
        date ordered_on
        varchar status
        varchar channel
    }
    ORDER_ITEMS {
        integer id PK
        integer order_id FK
        integer product_id FK
        integer quantity
        numeric unit_price
        numeric unit_cost
        numeric discount_rate
    }
    PAYMENTS {
        integer order_id PK, FK
        varchar method
        numeric captured_amount
    }
    RETURNS {
        integer order_item_id PK, FK
        date returned_on
        integer quantity
        varchar reason
    }
```

Payment amounts reconcile to completed checkout totals after line discounts. Returns reverse the rounded value of returned units. Revenue and profit use checkout line prices and costs. [Business glossary](business-glossary.md)
