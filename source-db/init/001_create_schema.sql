\set ON_ERROR_STOP on

CREATE SCHEMA IF NOT EXISTS commerce;

CREATE TABLE IF NOT EXISTS commerce.orders (
    order_id VARCHAR(32) PRIMARY KEY,
    customer_id VARCHAR(32) NOT NULL,
    order_status VARCHAR(20) NOT NULL,
    order_timestamp TIMESTAMPTZ NOT NULL,
    currency CHAR(3) NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,

    CONSTRAINT orders_status_check
        CHECK (
            order_status IN (
                'pending',
                'confirmed',
                'fulfilled',
                'cancelled',
                'refunded'
            )
        ),

    CONSTRAINT orders_currency_check
        CHECK (currency ~ '^[A-Z]{3}$'),

    CONSTRAINT orders_updated_after_creation_check
        CHECK (updated_at >= order_timestamp)
);

CREATE INDEX IF NOT EXISTS idx_orders_updated_at
    ON commerce.orders (updated_at);

CREATE INDEX IF NOT EXISTS idx_orders_order_timestamp
    ON commerce.orders (order_timestamp);

CREATE TABLE IF NOT EXISTS commerce.order_lines (
    order_id VARCHAR(32) NOT NULL,
    order_line_id VARCHAR(32) NOT NULL,
    product_id VARCHAR(32) NOT NULL,
    ordered_quantity INTEGER NOT NULL,
    unit_price NUMERIC(18, 2) NOT NULL,
    discount_amount NUMERIC(18, 2) NOT NULL,
    tax_amount NUMERIC(18, 2) NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,

    CONSTRAINT order_lines_primary_key
        PRIMARY KEY (order_id, order_line_id),

    CONSTRAINT order_lines_order_foreign_key
        FOREIGN KEY (order_id)
        REFERENCES commerce.orders (order_id)
        ON UPDATE RESTRICT
        ON DELETE RESTRICT,

    CONSTRAINT order_lines_quantity_check
        CHECK (ordered_quantity >= 1),

    CONSTRAINT order_lines_unit_price_check
        CHECK (unit_price >= 0),

    CONSTRAINT order_lines_discount_check
        CHECK (discount_amount >= 0),

    CONSTRAINT order_lines_tax_check
        CHECK (tax_amount >= 0),

    CONSTRAINT order_lines_discount_limit_check
        CHECK (
            discount_amount
            <= ordered_quantity * unit_price
        )
);

CREATE INDEX IF NOT EXISTS idx_order_lines_updated_at
    ON commerce.order_lines (updated_at);

CREATE INDEX IF NOT EXISTS idx_order_lines_product_id
    ON commerce.order_lines (product_id);
