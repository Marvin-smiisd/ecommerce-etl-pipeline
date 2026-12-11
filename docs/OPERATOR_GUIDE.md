# Run and interpret the complete workflow

This is a synthetic, local demonstration. The sidebar can run jobs; keep Streamlit bound to `127.0.0.1` and do not expose it to an untrusted network. It has no authentication or upload feature.

## One-time setup

Install Python 3.11+ and Docker Desktop, start Docker, and open PowerShell in the project root. Create the virtual environment and install dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
docker compose up -d
```

Only copy `.env.example` if `.env` does not already exist; preserve existing settings. Wait for the PostgreSQL health check. On the development machine, port 5432 was already occupied, so `.env` uses 55432; its Docker address pool was exhausted, so `docker compose -p dataeng -f docker-compose.yml -f docker-compose.local.yml up -d` uses the existing bridge network. The PostgreSQL initialization files run only on a fresh volume; starting a container does not clear its data.

## Click-based workflow

1. Start ` .\.venv\Scripts\python.exe -m streamlit run dashboard/app.py --server.address 127.0.0.1` and open the displayed local URL. PostgreSQL must be healthy first.
2. In **Local pipeline controls**, click **Generate synthetic batches** if no batch directories exist. Existing batches disable the button; the generator refuses overwrites. Five dated folders and manifests appear in `data/incoming`.
3. Choose the earliest available batch under **Batch date** and click **Run selected batch**. Repeat for each subsequent date. The interface offers the latest successful batch for replay and the next unprocessed date; the backend rejects dates older than the latest success. Check the displayed result after each click.
4. Read **Recent pipeline runs**: `rows_read` and `rows_staged` count source records across all three feeds; `rows_loaded` counts newly inserted order lines; `rows_quarantined` counts distinct rejected source records. `succeeded` can include quarantined records. An unhandled file/system failure stops processing.
5. **Quarantine by rule** counts rule findings, not unique records; one record can fail multiple checks and replays create new findings. **Quarantine by batch date** groups those findings by delivery date. **Sales** and **Units** aggregate valid synthetic order-line facts, not real commercial performance.
6. To demonstrate idempotency, select the latest successful batch and click **Run selected batch** again. A new successful run should report zero newly loaded facts. This is only supported for the latest batch; do not replay older dates after later success.

## Command-line equivalent

For a fresh database and no existing generated folders:

```powershell
.\.venv\Scripts\python.exe scripts/generate_data.py
.\.venv\Scripts\python.exe -m src.run_pipeline --all
```

For the existing example after all batches have loaded:

```powershell
.\.venv\Scripts\python.exe -m src.run_pipeline --batch-date 2025-01-10
```

Do not run `--all` against an already fully loaded database: the first date is older than the latest success. The generator deliberately refuses to overwrite existing batches. Do not reset the Docker volume unless you deliberately intend to erase the project's local database.

## What happens inside

The loader verifies each file against its manifest, registers a delivery and run, stages source records as JSONB, applies validation, promotes valid customer/product and order-line data, stores quarantine findings, and commits results. Customer snapshots assume changes become effective at midnight UTC on the batch date. Facts link to the customer version effective at order time. A failed database transaction is rolled back and the pipeline attempts to log failure; preflight file errors happen before a run exists. Interrupted processes can leave a `running` log.

See [the technical walkthrough](PROJECT_WALKTHROUGH.md) for code-level details and [the employer demo guide](EMPLOYER_DEMO.md) for a recorded presentation script. Local PostgreSQL tests passed; inspect GitHub Actions for the current hosted CI result rather than assuming it passed.
