-- Q8. Of customers with a night order since launch, % with two or more.
SELECT 'Night repeat rate %' AS item, round(100.0 * avg((n >= 2)::INT), 2) AS value
FROM (SELECT customer_id, count(*) AS n FROM orders_clean
      WHERE since_launch AND is_night GROUP BY customer_id);
