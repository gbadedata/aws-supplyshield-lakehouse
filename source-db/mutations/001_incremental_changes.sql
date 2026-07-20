\set ON_ERROR_STOP on

BEGIN;

UPDATE commerce.orders
SET
    order_status = 'confirmed',
    updated_at = '2026-07-02 10:00:00+00'
WHERE
    order_id = 'ORD-1002'
    AND updated_at < '2026-07-02 10:00:00+00';

UPDATE commerce.orders
SET
    order_status = 'cancelled',
    updated_at = '2026-07-02 10:30:00+00'
WHERE
    order_id = 'ORD-1003'
    AND updated_at < '2026-07-02 10:30:00+00';

INSERT INTO commerce.orders (
    order_id,
    customer_id,
    order_status,
    order_timestamp,
    currency,
    updated_at
)
VALUES (
    'ORD-1006',
    'CUS-005',
    'pending',
    '2026-07-02 11:00:00+00',
    'GBP',
    '2026-07-02 11:00:00+00'
)
ON CONFLICT (order_id) DO UPDATE
SET
    customer_id = EXCLUDED.customer_id,
    order_status = EXCLUDED.order_status,
    order_timestamp = EXCLUDED.order_timestamp,
    currency = EXCLUDED.currency,
    updated_at = EXCLUDED.updated_at
WHERE
    EXCLUDED.updated_at > commerce.orders.updated_at;

INSERT INTO commerce.order_lines (
    order_id,
    order_line_id,
    product_id,
    ordered_quantity,
    unit_price,
    discount_amount,
    tax_amount,
    updated_at
)
VALUES (
    'ORD-1006',
    'LINE-001',
    'P1007',
    2,
    19.95,
    0.00,
    7.98,
    '2026-07-02 11:00:00+00'
)
ON CONFLICT (order_id, order_line_id) DO UPDATE
SET
    product_id = EXCLUDED.product_id,
    ordered_quantity = EXCLUDED.ordered_quantity,
    unit_price = EXCLUDED.unit_price,
    discount_amount = EXCLUDED.discount_amount,
    tax_amount = EXCLUDED.tax_amount,
    updated_at = EXCLUDED.updated_at
WHERE
    EXCLUDED.updated_at
    > commerce.order_lines.updated_at;

COMMIT;
