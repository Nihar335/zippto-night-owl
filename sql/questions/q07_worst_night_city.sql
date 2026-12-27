-- Q7. Contribution margin per night order by city; the first row is the worst.
WITH o AS (SELECT city, count(*) AS n, sum(variable_margin) AS vm
           FROM orders_clean WHERE since_launch AND is_night GROUP BY city),
     s AS (SELECT city, sum(store_cost) AS sc FROM store_nights GROUP BY city)
SELECT city, n AS night_orders, round(vm / n, 2) AS before_store_cost,
       round(sc / n, 2) AS store_cost, round((vm - sc) / n, 2) AS margin_per_order
FROM o JOIN s USING (city) ORDER BY margin_per_order;
