\set ON_ERROR_STOP on

DO $$
DECLARE
    order_count INTEGER;
    order_line_count INTEGER;
    invalid_currency_count INTEGER;
    orphan_line_count INTEGER;
BEGIN
    SELECT COUNT(*)
    INTO order_count
    FROM commerce.orders;

    IF order_count <> 5 THEN
        RAISE EXCEPTION
            'expected 5 baseline orders, found %',
            order_count;
    END IF;

    SELECT COUNT(*)
    INTO order_line_count
    FROM commerce.order_lines;

    IF order_line_count <> 8 THEN
        RAISE EXCEPTION
            'expected 8 baseline order lines, found %',
            order_line_count;
    END IF;

    SELECT COUNT(*)
    INTO invalid_currency_count
    FROM commerce.orders
    WHERE currency !~ '^[A-Z]{3}$';

    IF invalid_currency_count <> 0 THEN
        RAISE EXCEPTION
            'found % invalid currencies',
            invalid_currency_count;
    END IF;

    SELECT COUNT(*)
    INTO orphan_line_count
    FROM commerce.order_lines AS order_line
    LEFT JOIN commerce.orders AS orders
        ON orders.order_id = order_line.order_id
    WHERE orders.order_id IS NULL;

    IF orphan_line_count <> 0 THEN
        RAISE EXCEPTION
            'found % orphan order lines',
            orphan_line_count;
    END IF;
END
$$;

SELECT
    'baseline source validation passed' AS result,
    COUNT(DISTINCT orders.order_id) AS order_count,
    COUNT(order_lines.order_line_id) AS order_line_count
FROM commerce.orders AS orders
JOIN commerce.order_lines AS order_lines
    ON order_lines.order_id = orders.order_id;
