\set ON_ERROR_STOP on

DO $$
DECLARE
    order_count INTEGER;
    order_line_count INTEGER;
    order_1002_status VARCHAR(20);
    order_1003_status VARCHAR(20);
BEGIN
    SELECT COUNT(*)
    INTO order_count
    FROM commerce.orders;

    IF order_count <> 6 THEN
        RAISE EXCEPTION
            'expected 6 orders after mutation, found %',
            order_count;
    END IF;

    SELECT COUNT(*)
    INTO order_line_count
    FROM commerce.order_lines;

    IF order_line_count <> 9 THEN
        RAISE EXCEPTION
            'expected 9 order lines after mutation, found %',
            order_line_count;
    END IF;

    SELECT order_status
    INTO order_1002_status
    FROM commerce.orders
    WHERE order_id = 'ORD-1002';

    IF order_1002_status <> 'confirmed' THEN
        RAISE EXCEPTION
            'ORD-1002 expected confirmed, found %',
            order_1002_status;
    END IF;

    SELECT order_status
    INTO order_1003_status
    FROM commerce.orders
    WHERE order_id = 'ORD-1003';

    IF order_1003_status <> 'cancelled' THEN
        RAISE EXCEPTION
            'ORD-1003 expected cancelled, found %',
            order_1003_status;
    END IF;
END
$$;

SELECT
    'incremental source validation passed' AS result,
    COUNT(DISTINCT orders.order_id) AS order_count,
    COUNT(order_lines.order_line_id) AS order_line_count,
    MAX(orders.updated_at) AS latest_update
FROM commerce.orders AS orders
JOIN commerce.order_lines AS order_lines
    ON order_lines.order_id = orders.order_id;
