# The 12 answers, each with its query

Written by `src/pipeline.py`. The queries run on tables built by [01_clean.sql](../sql/01_clean.sql) and [02_margin.sql](../sql/02_margin.sql).

## Q1. Delivered orders after cleaning, all 16 weeks.

| Item | Value |
|---|---:|
| Delivered orders | 316,981 |

```sql
SELECT 'Delivered orders' AS item, count(*) AS value FROM orders_clean;
```

## Q2. Net GMV (GMV minus refunds of those orders) by city since launch, ranked.

| Item | Value |
|---|---:|
| Bengaluru | 32,123,771.74 |
| Mumbai | 29,164,027.49 |
| Gurugram | 17,017,372.66 |
| Hyderabad | 16,815,852.52 |

```sql
-- refund_gmv is a positive amount, so it is subtracted.
SELECT city AS item, round(sum(gmv) - sum(refund_gmv), 2) AS value
FROM orders_clean WHERE since_launch
GROUP BY city ORDER BY value DESC;
```

## Q3. Share of orders since launch that are night orders (%).

| Item | Value |
|---|---:|
| Night share % | 16.89 |

```sql
SELECT 'Night share %' AS item, round(100.0 * avg(is_night::INT), 2) AS value
FROM orders_clean WHERE since_launch;
```

## Q4. Average order value (GMV) since launch, night and day.

| Item | Value |
|---|---:|
| Night AOV | 475.08 |
| Day AOV | 575.3 |

```sql
SELECT if(is_night, 'Night AOV', 'Day AOV') AS item, round(avg(gmv), 2) AS value
FROM orders_clean WHERE since_launch
GROUP BY is_night ORDER BY is_night DESC;
```

## Q5. On-time % (delivered_minutes <= promised_minutes) since launch.

| Item | Value |
|---|---:|
| Night on-time % | 80.31 |
| Day on-time % | 66.58 |

```sql
SELECT if(is_night, 'Night on-time %', 'Day on-time %') AS item,
       round(100.0 * avg((delivered_minutes <= promised_minutes)::INT), 2) AS value
FROM orders_clean WHERE since_launch
GROUP BY is_night ORDER BY is_night DESC;
```

## Q6. Contribution margin per order since launch. Store cost comes from store_nights,

| Item | Value |
|---|---:|
| Night CM per order | -21.52 |
| Day CM per order | 97.17 |

```sql
--     so a night with no orders would still be charged.
SELECT 'Night CM per order' AS item,
       round((sum(variable_cm) - (SELECT sum(store_cost) FROM store_nights)) / count(*), 2) AS value
FROM order_margin WHERE since_launch AND is_night
UNION ALL
SELECT 'Day CM per order', round(avg(variable_cm), 2)
FROM order_margin WHERE since_launch AND NOT is_night;
```

## Q7. Contribution margin per night order by city, most negative first.

| Item | Value |
|---|---:|
| Hyderabad | -52.14 |
| Gurugram | -50.65 |
| Mumbai | -9.41 |
| Bengaluru | -1.77 |

```sql
SELECT m.city AS item, round((sum(m.variable_cm) - any_value(s.cost)) / count(*), 2) AS value
FROM order_margin m
JOIN (SELECT city, sum(store_cost) AS cost FROM store_nights GROUP BY city) s USING (city)
WHERE m.since_launch AND m.is_night
GROUP BY m.city ORDER BY value;
```

## Q8. Of customers with a night order since launch, % with two or more.

| Item | Value |
|---|---:|
| Night repeat rate % | 85.72 |

```sql
SELECT 'Night repeat rate %' AS item, round(100.0 * avg((n >= 2)::INT), 2) AS value
FROM (SELECT customer_id, count(*) AS n FROM orders_clean
      WHERE since_launch AND is_night GROUP BY customer_id);
```

## Q9. Refunded GMV as % of GMV since launch, by the time of the ORIGINAL order.

| Item | Value |
|---|---:|
| Night refund rate % | 2.72 |
| Day refund rate % | 1.81 |

```sql
SELECT if(is_night, 'Night refund rate %', 'Day refund rate %') AS item,
       round(100.0 * sum(refund_gmv) / sum(gmv), 2) AS value
FROM orders_clean WHERE since_launch
GROUP BY is_night ORDER BY is_night DESC;
```

## Q10. Duplicate order rows removed (extra copies of an order_id in the raw file).

| Item | Value |
|---|---:|
| Duplicate rows removed | 3,702 |

```sql
SELECT 'Duplicate rows removed' AS item, count(*) - count(DISTINCT order_id) AS value
FROM orders_raw;
```

## Q11. Raw rows whose timestamp is stamped in UTC (legacy_pos, ends in 'Z').

| Item | Value |
|---|---:|
| Raw rows in UTC | 102,224 |

```sql
SELECT 'Raw rows in UTC' AS item, count(*) AS value
FROM orders_raw WHERE source_system = 'legacy_pos' AND created_at LIKE '%Z';
```

## Q12. Night orders per ASSIGNED user since launch (users with zero orders count).

| Item | Value |
|---|---:|
| Free delivery: night orders per user | 0.7467 |
| Control: night orders per user | 0.6501 |
| Lift % | 14.85 |

```sql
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
```
