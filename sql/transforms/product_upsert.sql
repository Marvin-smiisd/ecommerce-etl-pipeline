INSERT INTO warehouse.dim_products (product_id, product_name, category, unit_price)
VALUES (%(product_id)s, %(product_name)s, %(category)s, %(unit_price)s)
ON CONFLICT (product_id) DO UPDATE
SET product_name = EXCLUDED.product_name, category = EXCLUDED.category,
    unit_price = EXCLUDED.unit_price, updated_at = now()
WHERE (warehouse.dim_products.product_name, warehouse.dim_products.category, warehouse.dim_products.unit_price)
      IS DISTINCT FROM (EXCLUDED.product_name, EXCLUDED.category, EXCLUDED.unit_price);
