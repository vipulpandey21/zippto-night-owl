-- Q7. Contribution margin per night order by city, most negative first.
SELECT m.city AS item, round((sum(m.variable_cm) - any_value(s.cost)) / count(*), 2) AS value
FROM order_margin m
JOIN (SELECT city, sum(store_cost) AS cost FROM store_nights GROUP BY city) s USING (city)
WHERE m.since_launch AND m.is_night
GROUP BY m.city ORDER BY value;
