-- Q4. Average order value (GMV) since launch.
SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
       count(*) AS orders, round(avg(gmv), 2) AS aov
FROM orders_clean WHERE since_launch GROUP BY is_night ORDER BY period DESC;
