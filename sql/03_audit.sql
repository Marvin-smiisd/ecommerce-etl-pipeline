CREATE TABLE audit.quarantine_errors (
    quarantine_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id bigint NOT NULL,
    source_file text NOT NULL,
    record_position bigint NOT NULL,
    record_key text,
    rule_code text NOT NULL,
    error_reason text NOT NULL,
    raw_payload jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (run_id, source_file, record_position)
        REFERENCES staging.raw_records (run_id, source_file, record_position),
    UNIQUE (run_id, source_file, record_position, rule_code)
);
CREATE INDEX quarantine_rule_idx ON audit.quarantine_errors (rule_code, created_at);
