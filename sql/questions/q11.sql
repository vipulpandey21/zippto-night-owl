-- Q11. Raw rows whose timestamp is stamped in UTC (legacy_pos, ends in 'Z').
SELECT 'Raw rows in UTC' AS item, count(*) AS value
FROM orders_raw WHERE source_system = 'legacy_pos' AND created_at LIKE '%Z';
