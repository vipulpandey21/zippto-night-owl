-- STEP 2. Contribution margin per order.
--   net revenue  = 22% x (GMV - discount) + delivery fee
--   variable CM  = net revenue - rider cost (by hour) - packaging (Rs 7)
--   full CM      = variable CM - night store cost (Rs 2,300 per enabled store per night)

-- 2a. Every enabled store x every night since launch, INCLUDING nights with no orders.
CREATE OR REPLACE TABLE store_nights AS
WITH nights AS (
    SELECT CAST(d AS DATE) AS night_date
    FROM generate_series(TIMESTAMP '2026-09-28',
                         (SELECT CAST(max(order_date) AS TIMESTAMP) FROM orders_clean),
                         INTERVAL 1 DAY) AS t(d)
)
SELECT s.store_id, s.city, n.night_date,
       (SELECT night_store_cost FROM costs) AS store_cost,
       count(o.order_id) AS night_orders
FROM stores s
CROSS JOIN nights n
LEFT JOIN orders_clean o
       ON o.store_id = s.store_id AND o.order_date = n.night_date AND o.is_night
WHERE s.night_enabled
GROUP BY ALL;

-- 2b. Order-level margin. A store-night's cost is spread over that store-night's orders.
CREATE OR REPLACE TABLE order_margin AS
SELECT *,
       net_revenue - rider_cost - packaging_cost                    AS variable_cm,
       net_revenue - rider_cost - packaging_cost - night_store_cost AS cm
FROM (
    SELECT o.*,
           e.experiment_group,
           c.gross_margin * (o.gmv - o.discount) + o.delivery_fee AS net_revenue,
           r.rider_cost_per_order                                 AS rider_cost,
           c.packaging_cost                                       AS packaging_cost,
           CASE WHEN o.is_night AND o.since_launch
                THEN sn.store_cost / sn.night_orders ELSE 0 END   AS night_store_cost
    FROM orders_clean o
    CROSS JOIN costs c
    JOIN rider_costs r ON r.hour = o.hour_ist
    LEFT JOIN experiment e USING (customer_id)
    LEFT JOIN store_nights sn
           ON sn.store_id = o.store_id AND sn.night_date = o.order_date
);
