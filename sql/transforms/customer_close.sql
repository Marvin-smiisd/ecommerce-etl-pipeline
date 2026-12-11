UPDATE warehouse.dim_customers
SET effective_to = %(effective_at)s, is_current = false
WHERE customer_id = %(customer_id)s AND is_current
  AND (full_name, email, city, loyalty_tier) IS DISTINCT FROM
      (%(full_name)s, %(email)s, %(city)s, %(loyalty_tier)s);
