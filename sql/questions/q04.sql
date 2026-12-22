-- Q4. Average order value (GMV) since launch, night and day.
SELECT if(is_night, 'Night AOV', 'Day AOV') AS item, round(avg(gmv), 2) AS value
FROM orders_clean WHERE since_launch
GROUP BY is_night ORDER BY is_night DESC;
