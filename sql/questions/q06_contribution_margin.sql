-- Q6. Contribution margin per order since launch. Night carries the full store
-- cost of every store-night, whether or not it had orders.
WITH store AS (SELECT sum(store_cost) AS total FROM store_nights)
SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
       count(*) AS orders,
       round(avg(net_revenue), 2) AS net_revenue,
       round(avg(rider_cost), 2) AS rider,
       round(avg(packaging_cost), 2) AS packaging,
       round(CASE WHEN is_night THEN any_value(store.total) / count(*) ELSE 0 END, 2) AS store,
       round((sum(variable_margin) - CASE WHEN is_night THEN any_value(store.total) ELSE 0 END)
             / count(*), 2) AS margin_per_order
FROM orders_clean CROSS JOIN store
WHERE since_launch GROUP BY is_night ORDER BY period DESC;
