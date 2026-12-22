-- Q10. Duplicate order rows removed (extra copies of an order_id in the raw file).
SELECT 'Duplicate rows removed' AS item, count(*) - count(DISTINCT order_id) AS value
FROM orders_raw;
