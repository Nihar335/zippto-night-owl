-- Q8. Of customers with a night order since launch, % with 2 or more.
WITH c AS (SELECT customer_id, count(*) AS n FROM orders_clean
           WHERE since_launch AND is_night GROUP BY customer_id)
SELECT count(*) AS night_customers, count(*) FILTER (n >= 2) AS repeat_customers,
       round(100.0 * count(*) FILTER (n >= 2) / count(*), 2) AS repeat_rate_pct
FROM c;
