-- Q5. On-time % (delivered_minutes <= promised_minutes) since launch.
SELECT if(is_night, 'Night on-time %', 'Day on-time %') AS item,
       round(100.0 * avg((delivered_minutes <= promised_minutes)::INT), 2) AS value
FROM orders_clean WHERE since_launch
GROUP BY is_night ORDER BY is_night DESC;
