# Multi-Source Retail Batch ETL & Data Quality Pipeline

This local, production-inspired portfolio project ingests synthetic retail files, validates and quarantines invalid records, and models valid order lines for reporting. The local PostgreSQL integration suite passed, the dashboard was inspected with synthetic pipeline data, and the first GitHub Actions run passed on commit `12d41cd`.

**Stack:** Python · PostgreSQL 16 · SQL · Docker Compose · pytest · GitHub Actions (configured) · Streamlit

**Observed local result:** five synthetic batches loaded 10 valid order lines; 9 distinct source records were quarantined with 11 rule findings. Replaying the latest batch produced a separate successful run and zero new fact rows. All 9 tests passed locally. Figures are demonstration data, not commercial results.

```mermaid
flowchart LR
    A[CSV + JSON + manifest] --> B[Raw staging and validation]
    B -->|invalid| C[Quarantine and run logs]
    B -->|valid| D[Dimensions and order-line facts]
    C --> E[Streamlit dashboard]
    D --> E
```

See [the project walkthrough](docs/PROJECT_WALKTHROUGH.md) for each stage, code responsibility, transaction, and interview talking point.

## Structure

- `sql/01_schemas.sql` through `sql/04_warehouse.sql`: ordered PostgreSQL initialization.
- `scripts/`: deterministic synthetic data generator.
- `src/`: ingestion, validation, and warehouse orchestration.
- `sql/transforms/`: parameterized warehouse SQL transformations.
- `tests/`: unit and PostgreSQL integration tests; `.github/workflows/ci.yml` configures CI.
- `dashboard/`: local Streamlit monitoring and optional batch controls.

## Local database

Install Docker Desktop with Compose, copy `.env.example` to `.env`, and run `docker compose up -d`. The health check indicates PostgreSQL readiness. Initialization SQL runs only when the named volume is first created; editing SQL does not migrate an existing database. `docker compose down -v` **deletes the local project database volume and all data in it**; use it only when a fresh initialization is intended. The default credentials are for local development only.

On Windows PowerShell, with Python 3.11+ and Docker Desktop running:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
docker compose up -d
python scripts/generate_data.py
python -m src.run_pipeline --all
streamlit run dashboard/app.py --server.address 127.0.0.1
```

Wait for PostgreSQL to be healthy before running the pipeline. The generator refuses to overwrite existing batch folders; omit the generation command if they already exist. A fresh database is required for the first `--all` run. On this machine, port 5432 is occupied; the local `.env` uses 55432. If Docker's default address pool is exhausted, use `docker compose -f docker-compose.yml -f docker-compose.local.yml up -d` to use Docker's existing bridge network; the default Compose command otherwise creates its own network.

## Synthetic input

Run `python scripts/generate_data.py` from the repository root, or pass `--output-dir` to choose a destination. The generator uses fixed values and dates rather than randomness; repeated generation into separate empty directories produces identical bytes. It refuses to overwrite any of its five batch directories. Generated input is ignored by Git. Each manifest lists SHA-256 digests of the three source files (the manifest does not hash itself). Customer addresses use the reserved `.invalid` domain and all records are fictional.

The batches run from 2025-01-06 to 2025-01-10, with 7, 6, 3, 2, and 2 order rows respectively. Day 1 includes two identical `DUP001` keys, blank quantity, zero total, and negative quantity and total. Day 2 contains malformed and future timestamps, plus missing customer and product references. Day 3 repeats the original `O001` line unchanged from day 1. Customer C001 changes email on day 3, city on day 4, and loyalty tier on day 5. Product P001 changes its current price on day 4; order-time prices remain explicit in the orders.

## Design contracts

One batch date identifies one immutable delivery, with a SHA-256 checksum for each source file. A run is one execution and raw record identity is its source file and one-based record position within that run. A changed delivery for a registered date and out-of-order processing after a later successful date are rejected. The loader uses an advisory lock to serialize cooperating pipeline executions.

Raw JSON preserves field values prior to typing. File-level parsing failures stop processing before a run is registered; record-level failures can be quarantined. A quarantine row represents one failed rule on one source record in one run. Counts represent source records read, staged, newly inserted fact lines, and distinct quarantined source records, respectively; rule findings can exceed quarantined records. On a replay, loaded counts newly inserted facts, not previously existing facts.

The fact grain is an order line, uniquely identified by order ID and line number. Prices and line totals are positive decimal currency values with two fractional digits; quantity is a positive integer and total equals quantity times price rounded to two decimals. UTC is the business timezone. Customer snapshot changes become effective at 00:00 UTC on the batch date, an observation-time assumption rather than proof of the actual change time. Customer intervals are start-inclusive and end-exclusive. Orders without an effective customer version are quarantined. The calendar covers 2020–2035; dates outside it must be rejected or the calendar deliberately extended.

Surrogate keys make dimension relationships stable. Unique business keys support repeatability; the customer exclusion constraint prevents overlapping intervals and the partial unique index allows at most one current version. Fact foreign-key indexes support dimension joins. The schema does not guarantee every customer has a current version or enforce cross-table timestamp alignment; loading logic and tests must do so.

The loader commits run registration separately and groups staging, quarantine, and warehouse changes in a transaction. On failure it attempts to record failure separately. A terminated process can leave a run marked running. Replay and rollback behavior passed the local integration suite.

Corrections and late arrivals are deliberately rejected initially. A later design could version deliveries and rebuild affected history and facts under a controlled, tested correction policy.

## Running the pipeline

After installing requirements and starting PostgreSQL with a fresh initialized volume, run `python -m src.run_pipeline --batch-date 2025-01-06` or `python -m src.run_pipeline --all`. `--input-dir` selects a different input root. The command verifies the manifest before registering a batch, records a run, stages raw records, validates and promotes valid records, and reports counts. Data changes and final success status commit together. Use a fresh database if you previously ran the Phase 3-only implementation: its successful run records do not imply warehouse loading.

For a duplicate business key in one file, every occurrence is quarantined because there is no trustworthy winner. Orders must reference a valid customer and product in the same batch. The timestamp must include a timezone and be earlier than the end of the batch date in UTC; this reproducible batch cutoff is not a wall-clock check. Invalid records can have multiple findings. Malformed files, invalid manifests, or checksum mismatches fail before a run is registered, so those preflight failures appear on stderr rather than in the database run log. Database failures after registration are recorded as failed when the database remains reachable. A crash can leave a running record.

The loader uses a session advisory lock to serialize cooperating pipeline executions, including registration and promotion. It rejects a batch older than the latest successful batch, including a replay of an older successful batch; a replay of the latest batch is allowed. `--all` is therefore intended for a fresh database, not replaying all dates after a complete load. A repeated order line with unchanged business attributes is skipped; a conflicting reuse of its key is quarantined. Missing effective customer versions, products, or calendar dates are quarantined.

## Tests and CI

Run `python -m pytest -q -rs` after installing requirements. Unit tests run without PostgreSQL; integration tests skip unless `TEST_DATABASE_URL` points to an explicitly designated PostgreSQL test server. The test account needs permission to create and drop databases and create `btree_gist`. Each integration test creates a uniquely named `retail_test_<uuid>` database, initializes it with the project DDL, and drops that database afterward. Use only a disposable test server, never production. On PowerShell, for a dedicated local service, set `$env:TEST_DATABASE_URL = 'postgresql://postgres:postgres@localhost:5432/postgres'` using that service's actual credentials, then run pytest. GitHub Actions configures a PostgreSQL 16 service and sets this variable automatically.

The tests exercise quarantine routing, valid fact loading, customer history and temporal joins, replay, changed deliveries, conflicting keys, and rollback. All 9 tests passed locally against Docker PostgreSQL 16. The [first GitHub Actions run](https://github.com/Marvin-smiisd/ecommerce-etl-pipeline/actions/runs/48728479589) passed for commit `12d41cd`; check Actions for the current commit's result.

## Dashboard and employer demonstration

After installing requirements and initializing the database, run `streamlit run dashboard/app.py --server.address 127.0.0.1`. The local page shows recent runs, quarantine findings by rule and batch, and order-line sales. Its sidebar can generate synthetic input and invoke the local pipeline for the next batch or replay the latest. Dashboard queries request read-only transactions, but the controls execute database-writing commands. **This interface has no authentication and must remain local; do not expose it publicly.** A shared instance would need authentication, authorization, isolation, and separate database roles. Metrics come from database records; re-runs add audit findings, so quarantine charts count findings across runs rather than unique business records.

The [employer demo guide](docs/EMPLOYER_DEMO.md) explains the workflow, includes a timed presentation script and recording instructions, and links to local dashboard screenshots. The [operator guide](docs/OPERATOR_GUIDE.md) walks through both command-line and click-based operation. No video or hosted application has been created.

![Dashboard overview with synthetic data](docs/screenshots/dashboard-overview.jpg)

![Quarantine findings from synthetic data](docs/screenshots/dashboard-quality.jpg)

![Local batch controls](docs/screenshots/dashboard-controls.jpg)

## Resume wording after verification

- Developed a local Python and PostgreSQL batch pipeline for synthetic CSV and JSON retail feeds, with validation, quarantine, and a dimensional order-line model.
- Implemented SQL-based customer Type 2 history, product Type 1 updates, and replay checks; added PostgreSQL integration tests and a GitHub Actions workflow to exercise these behaviors.
- Built a local Streamlit view of pipeline runs, quarantine findings, and warehouse metrics.

Use these draft portfolio bullets after the relevant work and tests are verified. Do not imply production deployment, real customer data, or a successful CI run unless those facts are established.
