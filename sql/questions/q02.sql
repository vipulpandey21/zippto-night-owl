-- Q2. Net GMV (GMV minus refunds of those orders) by city since launch, ranked.
-- refund_gmv is a positive amount, so it is subtracted.
SELECT city AS item, round(sum(gmv) - sum(refund_gmv), 2) AS value
FROM orders_clean WHERE since_launch
GROUP BY city ORDER BY value DESC;
