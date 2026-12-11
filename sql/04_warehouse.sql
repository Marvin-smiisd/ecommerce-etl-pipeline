-- The exclusion constraint requires PostgreSQL's bundled btree_gist extension.
CREATE EXTENSION IF NOT EXISTS btree_gist;
CREATE TABLE warehouse.dim_customers (
    customer_sk bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id text NOT NULL,
    full_name text NOT NULL,
    email text,
    city text,
    loyalty_tier text,
    effective_from timestamptz NOT NULL,
    effective_to timestamptz,
    is_current boolean NOT NULL,
    CHECK (effective_to IS NULL OR effective_to > effective_from),
    CHECK (is_current = (effective_to IS NULL)),
    UNIQUE (customer_id, effective_from),
    EXCLUDE USING gist (customer_id WITH =,
        tstzrange(effective_from, effective_to, '[)') WITH &&)
);
CREATE UNIQUE INDEX dim_customers_current_idx ON warehouse.dim_customers (customer_id) WHERE is_current;
CREATE TABLE warehouse.dim_products (
    product_sk bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    product_id text NOT NULL UNIQUE,
    product_name text NOT NULL,
    category text,
    unit_price numeric(12,2) NOT NULL CHECK (unit_price > 0),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE warehouse.dim_date (
    date_key integer PRIMARY KEY,
    full_date date NOT NULL UNIQUE,
    year integer NOT NULL,
    quarter integer NOT NULL,
    month integer NOT NULL,
    month_name text NOT NULL,
    day_of_week integer NOT NULL,
    is_weekend boolean NOT NULL
);
INSERT INTO warehouse.dim_date
SELECT to_char(d, 'YYYYMMDD')::integer, d::date, extract(year FROM d)::integer,
       extract(quarter FROM d)::integer, extract(month FROM d)::integer,
       trim(to_char(d, 'Month')), extract(isodow FROM d)::integer,
       extract(isodow FROM d) IN (6, 7)
FROM generate_series(timestamp '2020-01-01', timestamp '2035-12-31', interval '1 day') AS d;
CREATE TABLE warehouse.fact_order_lines (
    order_line_sk bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id text NOT NULL,
    line_number integer NOT NULL CHECK (line_number > 0),
    customer_sk bigint NOT NULL REFERENCES warehouse.dim_customers(customer_sk),
    product_sk bigint NOT NULL REFERENCES warehouse.dim_products(product_sk),
    date_key integer NOT NULL REFERENCES warehouse.dim_date(date_key),
    quantity integer NOT NULL CHECK (quantity > 0),
    unit_price_at_order numeric(12,2) NOT NULL CHECK (unit_price_at_order > 0),
    line_total numeric(14,2) NOT NULL CHECK (line_total > 0),
    order_timestamp timestamptz NOT NULL,
    batch_id bigint NOT NULL REFERENCES staging.batches(batch_id),
    UNIQUE (order_id, line_number),
    CHECK (line_total = round(quantity * unit_price_at_order, 2))
);
CREATE INDEX fact_order_lines_customer_idx ON warehouse.fact_order_lines (customer_sk);
CREATE INDEX fact_order_lines_product_idx ON warehouse.fact_order_lines (product_sk);
CREATE INDEX fact_order_lines_date_idx ON warehouse.fact_order_lines (date_key);
