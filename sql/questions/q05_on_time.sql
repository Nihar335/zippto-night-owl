-- Q5. On-time % (delivered minutes <= promised minutes) since launch.
SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
       round(100.0 * avg(CAST(on_time AS INTEGER)), 2) AS on_time_pct
FROM orders_clean WHERE since_launch GROUP BY is_night ORDER BY period DESC;
