\set ON_ERROR_STOP on

INSERT INTO commerce.orders (
    order_id,
    customer_id,
    order_status,
    order_timestamp,
    currency,
    updated_at
)
VALUES
    (
        'ORD-1001',
        'CUS-001',
        'fulfilled',
        '2026-07-01 08:15:00+00',
        'GBP',
        '2026-07-01 12:30:00+00'
    ),
    (
        'ORD-1002',
        'CUS-002',
        'pending',
        '2026-07-01 09:10:00+00',
        'GBP',
        '2026-07-01 09:10:00+00'
    ),
    (
        'ORD-1003',
        'CUS-003',
        'confirmed',
        '2026-07-01 09:45:00+00',
        'GBP',
        '2026-07-01 10:00:00+00'
    ),
    (
        'ORD-1004',
        'CUS-001',
        'refunded',
        '2026-07-01 11:25:00+00',
        'EUR',
        '2026-07-01 16:40:00+00'
    ),
    (
        'ORD-1005',
        'CUS-004',
        'fulfilled',
        '2026-07-01 13:05:00+00',
        'GBP',
        '2026-07-01 18:20:00+00'
    )
ON CONFLICT (order_id) DO NOTHING;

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
VALUES
    (
        'ORD-1001',
        'LINE-001',
        'P1001',
        2,
        24.99,
        0.00,
        10.00,
        '2026-07-01 12:30:00+00'
    ),
    (
        'ORD-1001',
        'LINE-002',
        'P1002',
        1,
        79.50,
        5.00,
        14.90,
        '2026-07-01 12:30:00+00'
    ),
    (
        'ORD-1002',
        'LINE-001',
        'P1003',
        3,
        12.00,
        0.00,
        7.20,
        '2026-07-01 09:10:00+00'
    ),
    (
        'ORD-1003',
        'LINE-001',
        'P1001',
        1,
        24.99,
        0.00,
        5.00,
        '2026-07-01 10:00:00+00'
    ),
    (
        'ORD-1003',
        'LINE-002',
        'P1004',
        2,
        45.00,
        10.00,
        16.00,
        '2026-07-01 10:00:00+00'
    ),
    (
        'ORD-1004',
        'LINE-001',
        'P1005',
        1,
        125.00,
        0.00,
        25.00,
        '2026-07-01 16:40:00+00'
    ),
    (
        'ORD-1005',
        'LINE-001',
        'P1002',
        2,
        79.50,
        9.00,
        30.00,
        '2026-07-01 18:20:00+00'
    ),
    (
        'ORD-1005',
        'LINE-002',
        'P1006',
        4,
        8.75,
        0.00,
        7.00,
        '2026-07-01 18:20:00+00'
    )
ON CONFLICT (order_id, order_line_id) DO NOTHING;
