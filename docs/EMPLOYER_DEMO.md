# Employer demo: retail batch ETL

## What the project does

This is a locally run portfolio project using fictional retail data. Python reads daily order and product CSV files and a customer JSON snapshot, verifies file checksums, saves raw records, and applies quality rules. Invalid records are recorded in a quarantine table; valid records are loaded into a PostgreSQL star schema. A Streamlit dashboard presents run status, quality findings, and sales totals.

**One-sentence introduction:** “I built a local Python and PostgreSQL batch pipeline that validates synthetic retail feeds, quarantines bad records, tracks customer history, and makes its runs observable.”

## Workflow in plain English

1. **Prepare the files.** `scripts/generate_data.py` creates five dated batches with orders, customers and products. Each manifest records SHA-256 checksums.
2. **Check the delivery.** `src/run_pipeline.py` verifies the manifest and parses the files. A bad file or checksum fails before a run is registered.
3. **Record the attempt and stage input.** The pipeline creates a run log and retains the source values in PostgreSQL as JSONB, with a batch, file, and record position.
4. **Apply quality rules.** `src/validation.py` checks fields, numbers, timestamps, duplicate keys, and customer/product references. A bad record can have more than one rule finding.
5. **Quarantine and load.** Findings go to `audit.quarantine_errors`. Valid customers and products update dimensions; valid order lines become facts. The customer dimension keeps Type 2 history, while products use Type 1 updates.
6. **Observe and verify.** Run logs and warehouse facts feed the local dashboard. Tests exercise validation, history, replay and transaction rollback against disposable PostgreSQL databases.

The pipeline runs manually from a command line or the local dashboard sidebar. The sidebar generates synthetic batches and runs the next batch or replays the latest; it does not upload files or schedule jobs. Dashboard queries use read-only transactions, but sidebar commands write to the database. The interface has no authentication and must not be exposed publicly.

## What the screenshots show

- [Dashboard overview](screenshots/dashboard-overview.jpg): latest run, synthetic sales totals and run history. The latest batch was replayed, producing a new successful run with zero new fact rows.
- [Data quality view](screenshots/dashboard-quality.jpg): findings by validation rule and batch. Rule findings are counted per execution, so they are not the same as distinct bad source records.

The December 2026 sample contains 10 order lines, 20 units, $125 in fictional sales, and 9 distinct quarantined records from the five original batch runs. Those records produced 11 findings because some records violated more than one rule. These are demonstration results, not business performance metrics.

## Before a live demonstration

1. Start Docker Desktop. In PowerShell, navigate to `C:\Projects\DataEng` and start the database using the project configuration. On this machine, Docker's network pool was exhausted, so the optional override was used:

   ```powershell
   docker compose -p dataeng -f docker-compose.yml -f docker-compose.local.yml up -d
   ```

   If `docker` is not recognized, use the full executable path for your Docker Desktop installation. The local `.env` uses port `55432`; other machines may use the default `5432` in `.env.example`.

2. Start the dashboard from the project directory:

   ```powershell
   .\.venv\Scripts\python.exe -m streamlit run dashboard/app.py --server.address 127.0.0.1
   ```

   Open `http://127.0.0.1:8501`. If the dashboard is already running, open or refresh that address instead.

3. Open this guide and the [technical walkthrough](PROJECT_WALKTHROUGH.md). Make the dashboard and editor text large enough to read. Close unrelated windows and notifications. Do not display `.env` or credentials during the recording.

4. Use the existing five loaded batches. **Do not run `--all` again on this database:** the loader rejects older batches after a later batch succeeds. To demonstrate a supported replay, run:

   ```powershell
   .\.venv\Scripts\python.exe -m src.run_pipeline --batch-date 2025-01-10
   ```

   Alternatively, select `2025-01-10` in the sidebar and click **Run selected batch**. The new run should show `rows_loaded = 0`. Every replay adds another run record, so run counts and screenshot details will change. If the input files, database state, or environment have changed, results can differ.

## Suggested 2–3 minute narration

| Time | Show | Say |
| --- | --- | --- |
| 0:00–0:20 | Architecture diagram in the README | “This local project models daily retail feeds. I used Python and explicit SQL to make each transformation and its failure behavior easy to inspect.” |
| 0:20–0:45 | `data/incoming/2025-01-07/orders.csv`, manifest, and `src/validation.py` | “The data is synthetic. A manifest identifies each delivery; validation checks malformed timestamps, duplicate keys, invalid amounts and missing references.” |
| 0:45–1:10 | Dashboard run history and quarantine chart | “The first two batches contain nine distinct rejected records. They produce eleven rule findings because one record can break multiple rules. The valid lines continue into the warehouse.” |
| 1:10–1:40 | `sql/transforms/customer_close.sql`, `customer_insert.sql`, and `order_insert.sql` | “The fact grain is one order line. Customer changes create Type 2 versions; facts link to the version effective at order time. Product attributes use Type 1, while the fact retains the price at purchase.” |
| 1:40–2:05 | Replay command and refreshed run table | “Replaying the latest batch creates a new run record but inserts zero new facts. The business key, comparisons and database constraints help enforce that behavior.” |
| 2:05–2:25 | `tests/test_integration.py` and local pytest results if available | “I tested quarantine, temporal joins, replay and rollback against PostgreSQL. Nine tests passed locally. GitHub Actions is configured, but I haven't verified a hosted CI run.” |
| 2:25–2:40 | Dashboard or diagram | “The data is synthetic and this is a local demonstration. Later work could add a correction workflow, recovery for interrupted runs, and a secured hosted deployment.” |

The dashboard currently shows aggregated quarantine findings, not individual raw payloads or customer history. Use the code and SQL results for those details; do not narrate a dashboard drill-down that does not exist. The detailed [technical walkthrough](PROJECT_WALKTHROUGH.md) explains where each record and decision is stored.

## Recording the video

Use a screen recorder already available to you, such as Windows Snipping Tool's screen recording feature where supported, or another recorder you trust. Select the dashboard or screen region, enable your microphone if the recorder supports it, and make a 10-second test recording first. Check that your voice is clear, the text is readable, and no private notifications or credentials appear. Record the sections above in one take or short clips, then trim pauses with your preferred editor. Export a common format such as MP4 if your recorder supports it and play the finished file through once.

The video should use your own voice and accurately describe the work you can explain. Show the real local test output only if you rerun it successfully; do not present the GitHub Actions workflow as a completed hosted run. You can share the video with a repository link after deciding where to host it and reviewing its visibility settings. No video has been recorded or published by this project.

## Interview discussion

- **Why stage raw records?** It preserves source values and their positions even when a timestamp or number cannot be converted.
- **Why a separate batch and run?** The batch identifies a delivery; each attempt has its own audit trail.
- **Why Type 2?** It preserves observed customer attribute changes. The batch date is an assumed effective time, not proof of when the customer actually changed their details.
- **What makes the replay safe?** The loader compares existing order-line keys and attributes, and database constraints backstop uniqueness. Only the latest batch can currently be replayed.
- **What are the limits?** It is local, uses synthetic data, has no automatic recovery worker or arbitrary late-correction workflow, and has not been deployed to production. Dashboard queries are read-only; the unauthenticated sidebar runs write commands and the default account is not a dedicated SELECT-only role.
