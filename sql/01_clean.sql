-- STEP 1. Clean the raw orders. Input: orders_raw (every column loaded as text).
-- Rule order: de-duplicate -> drop test orders -> fix city -> convert to IST.

-- 1a. One row per order_id. Both copies of a duplicate describe the same instant
--     (one stamped UTC, one IST) and the same amounts, so either copy can be kept.
CREATE OR REPLACE TABLE orders_dedup AS
SELECT * EXCLUDE (rn)
FROM (
    SELECT *, row_number() OVER (PARTITION BY order_id ORDER BY created_at) AS rn
    FROM orders_raw
)
WHERE rn = 1;

-- 1b. Types, city names and time zone.
CREATE OR REPLACE TABLE orders_typed AS
SELECT
    order_id,
    customer_id,
    store_id,
    rider_id,
    -- trim() matters: 'bengaluru ' and 'hyderabad ' carry a trailing space.
    CASE lower(trim(city))
        WHEN 'bengaluru' THEN 'Bengaluru'
        WHEN 'bangalore' THEN 'Bengaluru'
        WHEN 'blr'       THEN 'Bengaluru'
        WHEN 'mumbai'    THEN 'Mumbai'
        WHEN 'bombay'    THEN 'Mumbai'
        WHEN 'gurugram'  THEN 'Gurugram'
        WHEN 'gurgaon'   THEN 'Gurugram'
        WHEN 'hyderabad' THEN 'Hyderabad'
        WHEN 'hyd'       THEN 'Hyderabad'
    END AS city,
    -- legacy_pos stamps UTC ('...Z'); the app stamps IST. IST = UTC + 5h30m.
    CASE WHEN source_system = 'legacy_pos'
         THEN CAST(replace(rtrim(created_at, 'Z'), 'T', ' ') AS TIMESTAMP) + INTERVAL 330 MINUTE
         ELSE CAST(created_at AS TIMESTAMP)
    END AS ts_ist,
    source_system,
    status,
    CAST(gmv AS DOUBLE)          AS gmv,
    CAST(discount AS DOUBLE)     AS discount,
    CAST(delivery_fee AS DOUBLE) AS delivery_fee,
    promo_code,
    CAST(promised_minutes AS INTEGER)  AS promised_minutes,
    CAST(delivered_minutes AS DOUBLE)  AS delivered_minutes
FROM orders_dedup
WHERE lower(is_test) = 'false';

-- 1c. Refunds are negative rows named '<order_id>-R', booked 6 hours after the order.
--     Link them to the ORIGINAL order, so a refund of a 1 AM order counts as night.
--     Their gmv is negative in the raw file, so -gmv makes refund_gmv a POSITIVE amount.
CREATE OR REPLACE TABLE refunds AS
SELECT replace(order_id, '-R', '') AS order_id, -gmv AS refund_gmv, ts_ist AS refund_ts_ist
FROM orders_typed
WHERE status = 'REFUNDED';

-- 1d. Final fact table: delivered orders with time flags.
CREATE OR REPLACE TABLE orders_clean AS
SELECT
    o.* EXCLUDE (status),
    hour(o.ts_ist)                                AS hour_ist,
    CAST(o.ts_ist AS DATE)                        AS order_date,
    hour(o.ts_ist) < 4                            AS is_night,
    o.ts_ist >= TIMESTAMP '2026-09-28 00:00:00'   AS since_launch,
    1 + date_diff('day', DATE '2026-08-03', CAST(o.ts_ist AS DATE)) // 7 AS week_no,
    coalesce(r.refund_gmv, 0)                     AS refund_gmv
FROM orders_typed o
LEFT JOIN refunds r USING (order_id)
WHERE o.status = 'DELIVERED';
