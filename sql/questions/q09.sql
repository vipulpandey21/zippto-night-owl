-- Q9. Refunded GMV as % of GMV since launch, by the time of the ORIGINAL order.
SELECT if(is_night, 'Night refund rate %', 'Day refund rate %') AS item,
       round(100.0 * sum(refund_gmv) / sum(gmv), 2) AS value
FROM orders_clean WHERE since_launch
GROUP BY is_night ORDER BY is_night DESC;
