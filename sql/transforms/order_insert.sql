INSERT INTO warehouse.fact_order_lines
    (order_id, line_number, customer_sk, product_sk, date_key, quantity,
     unit_price_at_order, line_total, order_timestamp, batch_id)
SELECT %(order_id)s, %(line_number)s, c.customer_sk, p.product_sk, d.date_key,
       %(quantity)s, %(unit_price_at_order)s, %(line_total)s, %(order_timestamp)s, %(batch_id)s
FROM warehouse.dim_customers c
JOIN warehouse.dim_products p ON p.product_id = %(product_id)s
JOIN warehouse.dim_date d ON d.full_date = (%(order_timestamp)s::timestamptz AT TIME ZONE 'UTC')::date
WHERE c.customer_id = %(customer_id)s
  AND c.effective_from <= %(order_timestamp)s::timestamptz
  AND (c.effective_to IS NULL OR %(order_timestamp)s::timestamptz < c.effective_to)
ON CONFLICT (order_id, line_number) DO NOTHING
RETURNING order_line_sk;
