-- Q10. Duplicate rows removed = raw rows minus distinct raw order_ids.
SELECT count(*) AS raw_rows, count(DISTINCT order_id) AS distinct_ids,
       count(*) - count(DISTINCT order_id) AS duplicate_rows_removed
FROM raw_orders;
