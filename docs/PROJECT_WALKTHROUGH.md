# Project walkthrough and interview guide

This guide follows the implementation from files to dashboard. All inputs are synthetic. On December 10, 2026, all nine tests passed locally against PostgreSQL 16, the five batches were loaded, and the dashboard was visually inspected. The GitHub Actions workflow has not yet run.

## 1. The problem and the shape of the solution

A retailer receives orders and product CSV files plus a customer JSON snapshot each day. Some rows are malformed or reference missing entities. The project checks each delivery, preserves its original records, separates quality findings, and loads acceptable records into a reporting star schema. Run metadata makes the processing inspectable.

```mermaid
flowchart LR
    G[Synthetic generator] --> F[Daily CSV and JSON + SHA-256 manifest]
    F --> P[Manifest and file parsing]
    P --> S[Raw staging and run log]
    S --> V[Validation]
    V -->|invalid| Q[Quarantine findings]
    V -->|valid| W[Customer and product dimensions + order-line facts]
    W --> D[Read-only dashboard]
    Q --> D
    S --> D
    T[pytest + GitHub Actions] -. verify .-> P
    T -. verify .-> W
```

## 2. Files and responsibilities

| Location | Responsibility |
| --- | --- |
| `docker-compose.yml`, `.env.example` | Local PostgreSQL service, configuration, persistent volume, health check, and ordered initialization mounts. |
| `sql/01_schemas.sql`–`04_warehouse.sql` | Create the staging, audit and warehouse schemas, tables, constraints, indexes and date dimension. |
| `scripts/generate_data.py` | Produce five reproducible deliveries and checksums. It refuses to overwrite a batch directory. |
| `src/run_pipeline.py` | Parse arguments and files, check manifests, coordinate database work, execute SQL, and log outcomes. |
| `src/validation.py` | Apply record-level rules and return findings without depending on the database. |
| `sql/transforms/` | Parameterized customer history, product upsert, and fact lookup/insert statements. |
| `tests/`, `.github/workflows/ci.yml` | Exercise the behavior and configure a PostgreSQL-backed CI job. |
| `dashboard/app.py` | Query run logs, findings and facts; optionally launch local synthetic generation and batch processing. |

## 3. Source generation and delivery identity

`generate_data.py` writes five fixed dates. Each folder has `orders.csv`, `products.csv`, `customers.json`, and `manifest.json`. Its manifest stores the date and SHA-256 digest of each source file. `read_batch()` checks the file list, date and digests before parsing. The loader records those digests in `staging.batch_files`; if a registered date later arrives with different content, it rejects the delivery. A checksum detects changed bytes; it does not authenticate who supplied them.

The generator includes both valid lines and cases such as `BADTIME`, `ORPHANC`, and two `DUP001` rows. C001 changes email, city, then loyalty tier on successive dates. The earlier order `O001` is repeated unchanged in the third delivery to exercise cross-batch replay handling.

## 4. Entry, run identity, and staging

`python -m src.run_pipeline --batch-date 2025-01-06` invokes `main()`, which reads `.env`, opens a connection, and calls `run()`. `--all` discovers dates and sorts them. Before any run is registered, `read_batch()` verifies and parses the files; malformed files and checksum failures report to stderr and do not produce a database run record.

`run()` obtains a PostgreSQL session advisory lock; `_run_locked()` checks chronological order, registers the batch and hashes if needed, and commits a `running` record. One batch identifies a delivery; one run identifies an execution of that delivery. Staging uses `(run_id, source_file, record_position)` to identify a source record, with its pre-validation content stored as JSONB. A retry produces separate staging and audit evidence.

## 5. Validation and quarantine

`validate()` checks expected fields, required values, types, positive amounts and quantities, order-line total, timestamps, duplicates, and whether orders reference valid customer and product records in the current batch. Duplicate business keys in a file are all rejected; picking the first would make the result depend on an arbitrary ordering. The future-date rule compares the order timestamp with the end of the batch date in UTC, giving deterministic results.

Findings are keyed by source type and record position. Later, each `(run, source, position, rule)` becomes an `audit.quarantine_errors` row containing a readable reason and raw JSONB payload. A single bad record may have multiple findings. The run's `rows_quarantined` counts distinct records, while the dashboard's rule counts count findings. Valid rows continue. Warehouse lookup failures can add further findings.

## 6. Dimensions, fact grain, and SQL

The fact grain is **one order line**, keyed by `(order_id, line_number)`. A line stores quantity, line total, the order-time price, order timestamp, a batch reference, and surrogate keys to customer, product, and date dimensions. The `UNIQUE` constraint is a database backstop against duplicate fact keys. Foreign keys ensure referenced dimension rows exist; indexes on them help joins. Amount checks and the total check protect the stored values.

For each valid customer, `customer_close.sql` compares the current attributes using null-safe `IS DISTINCT FROM`. When they change, it closes the current interval at the batch date's midnight UTC. `customer_insert.sql` creates a current version when none exists. Intervals are `[effective_from, effective_to)`; an exclusion constraint prevents overlaps and a partial unique index allows at most one current row. A snapshot tells us when the change was observed, not its actual business occurrence time.

`product_upsert.sql` implements Type 1: update changed product attributes in place. Facts keep `unit_price_at_order` so a later product price update does not rewrite sales history. `order_lookup.sql` compares an existing business key's attributes: an identical repeat is skipped; a changed one is quarantined. `order_insert.sql` joins the customer interval containing the order timestamp, the product, and the UTC calendar date. An unresolved reference is quarantined.

## 7. Transactions, reruns, and limits

The session lock serializes cooperating pipeline processes. The run registration commits first. Raw staging, dimensions, facts, findings, and final success status commit together; a failure rolls back that transaction, followed by an attempt to record failure separately. If the database is unreachable or the process terminates abruptly, a run can remain `running`; there is no recovery worker. External writers that ignore the advisory lock are not serialized by it.

An identical latest-batch rerun adds a run and findings while inserting no duplicate facts or unchanged customer versions; this was checked locally. An older batch after a later successful batch is rejected, even for replay; consequently `--all` is for an initially empty warehouse. Changed deliveries and arbitrary late corrections are unsupported. The calendar covers 2020–2035.

## 8. Tests and observability

`tests/test_validation.py` checks generated edge cases and checksums without PostgreSQL. `tests/test_integration.py` provisions a separate temporary database per test and exercises loading, history, replay, quarantine and rollback. All nine tests passed locally. The GitHub workflow starts PostgreSQL 16, installs dependencies and runs pytest; check the repository for its current status. Dashboard queries use read-only transactions; sidebar controls separately launch commands that write. The interface has no authentication and is for localhost only.

Counts are deliberately different: `rows_read` and `rows_staged` count source records; `rows_loaded` counts newly inserted fact lines; `rows_quarantined` counts distinct source records with at least one finding. The dashboard's error breakdown counts rule findings across executions, so replaying a batch increases that breakdown without necessarily increasing warehouse facts.

## 9. Employer presentation script

For a more detailed, timed recording plan, use [the employer demo guide](EMPLOYER_DEMO.md). A short walkthrough can follow this sequence:

1. Show the architecture diagram and say: “I built a local batch pipeline that handles synthetic retail data with explicit Python and SQL.”
2. Show the generated source files and `BADTIME` alongside a valid order. Explain the manifest and raw staging.
3. Show the already-loaded batches in the dashboard and a quarantine reason, then explain why one record may have multiple findings.
4. Show `dim_customers` history and an order joined to its effective version. Explain the observed-date assumption and the Type 1 product trade-off.
5. Replay the latest batch and show a new run with zero new facts. Point to the passing local integration test; the GitHub Actions workflow has not yet run.
6. Close with limitations: synthetic data, local environment, no automated recovery or late-correction workflow, and no production deployment.

Share a repository link with this guide, README, captured screenshots and a link to your recording. The screenshots have been captured from the local synthetic-data run; no video, repository publication, or deployment has been created yet. In a live interview the same local dashboard, SQL files and tests can support a deeper discussion.

## 10. Questions to practice

- **Why an order line grain?** A single order can contain several products; `(order_id, line_number)` identifies each contribution to sales.
- **Why separate a batch and a run?** A delivery stays fixed while each attempt gets its own status and audit evidence.
- **Why keep both quarantine and raw staging?** Raw staging retains input; quarantine adds explainable rule-specific findings tied back to it.
- **Why can a run succeed with rejected records?** Documented record-level rules isolate invalid rows; a file or system failure instead fails the run.
- **How do you know a replay is safe?** Explain the business key, comparison, uniqueness constraints, history intervals and passing local integration test. The supported replay is the latest batch; arbitrary late replay is rejected.
