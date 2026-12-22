-- Q6. Contribution margin per order since launch. Store cost comes from store_nights,
--     so a night with no orders would still be charged.
SELECT 'Night CM per order' AS item,
       round((sum(variable_cm) - (SELECT sum(store_cost) FROM store_nights)) / count(*), 2) AS value
FROM order_margin WHERE since_launch AND is_night
UNION ALL
SELECT 'Day CM per order', round(avg(variable_cm), 2)
FROM order_margin WHERE since_launch AND NOT is_night;
