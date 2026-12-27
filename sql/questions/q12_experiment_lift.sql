-- Q12. Night orders per ASSIGNED user (users with zero night orders count).
WITH u AS (
  SELECT e.customer_id, e.experiment_group, count(o.order_id) AS n
  FROM experiment e
  LEFT JOIN orders_clean o ON o.customer_id = e.customer_id AND o.since_launch AND o.is_night
  GROUP BY ALL),
g AS (SELECT experiment_group, count(*) AS users, sum(n) AS night_orders, avg(n) AS per_user
      FROM u GROUP BY experiment_group)
SELECT experiment_group, users, night_orders, round(per_user, 4) AS orders_per_user,
       round(100 * (per_user / (SELECT per_user FROM g WHERE experiment_group = 'control') - 1), 2) AS lift_vs_control_pct
FROM g ORDER BY experiment_group DESC;
