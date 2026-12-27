-- Q9. Refunded GMV as % of GMV since launch, by the ORIGINAL order's time.
SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
       round(sum(refund_gmv), 2) AS refunded_gmv, round(sum(gmv), 2) AS gmv,
       round(100.0 * sum(refund_gmv) / sum(gmv), 2) AS refund_rate_pct
FROM orders_clean WHERE since_launch GROUP BY is_night ORDER BY period DESC;
