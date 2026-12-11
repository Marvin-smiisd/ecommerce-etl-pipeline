-- A batch is a fixed delivery for one UTC business date. Checksums identify files.
CREATE TABLE staging.batches (
    batch_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_date date NOT NULL UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE staging.batch_files (
    batch_id bigint NOT NULL REFERENCES staging.batches(batch_id),
    source_file text NOT NULL,
    sha256 char(64) NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    PRIMARY KEY (batch_id, source_file)
);
CREATE TABLE staging.etl_run_logs (
    run_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_id bigint NOT NULL REFERENCES staging.batches(batch_id),
    status text NOT NULL CHECK (status IN ('running', 'succeeded', 'failed')),
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    rows_read bigint NOT NULL DEFAULT 0 CHECK (rows_read >= 0),
    rows_staged bigint NOT NULL DEFAULT 0 CHECK (rows_staged >= 0),
    rows_loaded bigint NOT NULL DEFAULT 0 CHECK (rows_loaded >= 0),
    rows_quarantined bigint NOT NULL DEFAULT 0 CHECK (rows_quarantined >= 0),
    error_summary text,
    CHECK ((status = 'running' AND finished_at IS NULL) OR
           (status IN ('succeeded', 'failed') AND finished_at IS NOT NULL))
);
CREATE INDEX etl_run_logs_batch_idx ON staging.etl_run_logs (batch_id, started_at DESC);

-- Each run retains its own raw records; values are not cast before validation.
CREATE TABLE staging.raw_records (
    run_id bigint NOT NULL REFERENCES staging.etl_run_logs(run_id),
    source_file text NOT NULL,
    record_position bigint NOT NULL CHECK (record_position > 0),
    source_type text NOT NULL CHECK (source_type IN ('orders', 'customers', 'products')),
    raw_payload jsonb NOT NULL,
    ingested_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (run_id, source_file, record_position)
);
CREATE INDEX raw_records_type_idx ON staging.raw_records (run_id, source_type);
