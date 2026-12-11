SELECT f.order_id, f.line_number, c.customer_id, p.product_id,
       f.quantity, f.unit_price_at_order, f.line_total, f.order_timestamp
FROM warehouse.fact_order_lines f
JOIN warehouse.dim_customers c ON c.customer_sk = f.customer_sk
JOIN warehouse.dim_products p ON p.product_sk = f.product_sk
WHERE f.order_id = %(order_id)s AND f.line_number = %(line_number)s;
