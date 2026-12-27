-- Zippto Night Owl: raw CSV rows -> clean tables.
-- Run from the project root (python analysis/build.py does this).

-- 1. RAW: load everything as text so nothing is silently re-typed.
CREATE OR REPLACE TABLE raw_orders AS
SELECT row_number() OVER () AS row_id, *
FROM read_csv('DATASET/orders.csv', header = true, all_varchar = true);

CREATE OR REPLACE TABLE stores    AS SELECT * FROM read_csv('DATASET/stores.csv');
CREATE OR REPLACE TABLE customers AS SELECT * FROM read_csv('DATASET/customers.csv');
CREATE OR REPLACE TABLE experiment AS SELECT * FROM read_csv('DATASET/experiment_assignment.csv');
CREATE OR REPLACE TABLE rider_cost AS SELECT * FROM read_csv('DATASET/cost_rider_by_hour.csv');
CREATE OR REPLACE TABLE costs AS SELECT * FROM read_json('DATASET/cost_sheet.json');

-- Fixed dates used everywhere. Data ends 22 Nov 2026, so there are 56 launch nights.
CREATE OR REPLACE TABLE params AS
SELECT TIMESTAMP '2026-09-28 00:00:00' AS launch_ts,
       DATE '2026-08-03' AS first_day,
       DATE '2026-11-22' AS last_day,
       date_diff('day', DATE '2026-09-28', DATE '2026-11-22') + 1 AS launch_nights;

-- 2. TYPED: cast, fix city spellings, move every timestamp to IST.
--    legacy_pos rows end in 'Z' (UTC), so add 5h30m. app rows are already IST.
CREATE OR REPLACE TABLE typed_orders AS
SELECT
    row_id,
    order_id AS raw_order_id,
    regexp_replace(order_id, '-R$', '') AS order_id,   -- refund rows are '<order_id>-R'
    customer_id, store_id, rider_id,
    CASE lower(trim(city))
        WHEN 'bengaluru' THEN 'Bengaluru' WHEN 'bangalore' THEN 'Bengaluru' WHEN 'blr' THEN 'Bengaluru'
        WHEN 'mumbai'    THEN 'Mumbai'    WHEN 'bombay'    THEN 'Mumbai'
        WHEN 'gurugram'  THEN 'Gurugram'  WHEN 'gurgaon'   THEN 'Gurugram'
        WHEN 'hyderabad' THEN 'Hyderabad' WHEN 'hyd'       THEN 'Hyderabad'
    END AS city,
    source_system,
    CASE WHEN created_at LIKE '%Z'
         THEN CAST(replace(rtrim(created_at, 'Z'), 'T', ' ') AS TIMESTAMP) + INTERVAL 330 MINUTE
         ELSE CAST(created_at AS TIMESTAMP)
    END AS ts_ist,
    status,
    CAST(gmv AS DOUBLE) AS gmv,
    CAST(discount AS DOUBLE) AS discount,
    CAST(delivery_fee AS DOUBLE) AS delivery_fee,
    nullif(promo_code, '') AS promo_code,
    CAST(promised_minutes AS INTEGER) AS promised_minutes,
    CAST(nullif(delivered_minutes, '') AS DOUBLE) AS delivered_minutes,
    lower(is_test) = 'true' AS is_test
FROM raw_orders;

-- 3. DEDUPE: one row per raw order_id. Many copies are the same order logged by
--    both systems (one IST, one UTC), so DISTINCT on whole rows would miss them.
--    Keep the app copy when there is one.
CREATE OR REPLACE TABLE deduped_orders AS
SELECT * FROM typed_orders
QUALIFY row_number() OVER (PARTITION BY raw_order_id ORDER BY source_system, row_id) = 1;

-- 4. REFUNDS: separate table, one positive amount per original order.
CREATE OR REPLACE TABLE refunds AS
SELECT order_id, sum(-gmv) AS refund_gmv
FROM deduped_orders
WHERE status = 'REFUNDED' AND NOT is_test
GROUP BY order_id;

-- 5. CLEAN: delivered, non-test, one row per order, with margin.
--    A refund inherits day/night from its ORIGINAL order. Refund rows are stamped
--    6 hours later, so using their own time would put night refunds into day.
CREATE OR REPLACE TABLE orders_clean AS
SELECT
    o.order_id, o.customer_id, o.store_id, o.city, o.ts_ist,
    CAST(o.ts_ist AS DATE) AS order_date,
    hour(o.ts_ist) AS hour_ist,
    hour(o.ts_ist) < 4 AS is_night,
    o.ts_ist >= p.launch_ts AS since_launch,
    date_diff('day', p.first_day, CAST(o.ts_ist AS DATE)) // 7 + 1 AS week_no,
    CASE WHEN hour(o.ts_ist) < 4  THEN '00-04 Night'
         WHEN hour(o.ts_ist) < 8  THEN '04-08 Early'
         WHEN hour(o.ts_ist) < 12 THEN '08-12 Morning'
         WHEN hour(o.ts_ist) < 16 THEN '12-16 Afternoon'
         WHEN hour(o.ts_ist) < 20 THEN '16-20 Evening'
         ELSE '20-24 Late evening' END AS hour_band,
    e.experiment_group,
    o.promo_code, o.gmv, o.discount, o.delivery_fee,
    coalesce(r.refund_gmv, 0) AS refund_gmv,
    o.promised_minutes, o.delivered_minutes,
    o.delivered_minutes <= o.promised_minutes AS on_time,
    -- cost_sheet.json: net revenue = 22% of (GMV - discount) + delivery fee
    c.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee AS net_revenue,
    rc.rider_cost_per_order AS rider_cost,
    c.packaging_cost_per_order AS packaging_cost,
    -- contribution before the fixed night store cost
    c.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee
        - rc.rider_cost_per_order - c.packaging_cost_per_order AS variable_margin
FROM deduped_orders o
CROSS JOIN params p
CROSS JOIN costs c
JOIN rider_cost rc ON rc.hour = hour(o.ts_ist)
LEFT JOIN experiment e USING (customer_id)
LEFT JOIN refunds r USING (order_id)
WHERE o.status = 'DELIVERED' AND NOT o.is_test;

-- 6. NIGHT STORE COST: built from the calendar, not from orders, so a night
--    with zero orders still costs Rs 2,300.
CREATE OR REPLACE TABLE store_nights AS
SELECT s.store_id, s.city, CAST(d.night AS DATE) AS night,
       date_diff('day', p.first_day, CAST(d.night AS DATE)) // 7 + 1 AS week_no,
       c.night_store_cost_per_store_per_night_inr AS store_cost
FROM stores s
CROSS JOIN params p
CROSS JOIN costs c
CROSS JOIN generate_series(p.launch_ts, CAST(p.last_day AS TIMESTAMP), INTERVAL 1 DAY) AS d(night)
WHERE s.night_enabled;
