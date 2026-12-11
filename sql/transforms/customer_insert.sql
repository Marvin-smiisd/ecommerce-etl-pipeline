INSERT INTO warehouse.dim_customers
    (customer_id, full_name, email, city, loyalty_tier, effective_from, is_current)
SELECT %(customer_id)s, %(full_name)s, %(email)s, %(city)s, %(loyalty_tier)s, %(effective_at)s, true
WHERE NOT EXISTS (SELECT 1 FROM warehouse.dim_customers WHERE customer_id = %(customer_id)s AND is_current);
