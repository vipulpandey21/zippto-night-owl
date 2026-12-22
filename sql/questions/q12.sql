-- Q12. Night orders per ASSIGNED user since launch (users with zero orders count).
WITH per_user AS (
    SELECT e.customer_id, e.experiment_group, count(o.order_id) AS n
    FROM experiment e
    LEFT JOIN orders_clean o
           ON o.customer_id = e.customer_id AND o.since_launch AND o.is_night
    GROUP BY ALL
), g AS (
    SELECT avg(n) FILTER (experiment_group = 'free_delivery') AS f,
           avg(n) FILTER (experiment_group = 'control')       AS c
    FROM per_user
)
SELECT 'Free delivery: night orders per user' AS item, round(f, 4) AS value FROM g
UNION ALL SELECT 'Control: night orders per user', round(c, 4) FROM g
UNION ALL SELECT 'Lift %', round(100 * (f / c - 1), 2) FROM g;
