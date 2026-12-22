-- Q3. Share of orders since launch that are night orders (%).
SELECT 'Night share %' AS item, round(100.0 * avg(is_night::INT), 2) AS value
FROM orders_clean WHERE since_launch;
