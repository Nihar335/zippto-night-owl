-- Q11. Raw rows stamped in UTC (trailing 'Z'; all come from legacy_pos).
SELECT count(*) AS utc_rows FROM raw_orders WHERE created_at LIKE '%Z';
