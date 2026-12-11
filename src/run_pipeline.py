"""Stage, validate, quarantine, and promote a synthetic retail batch."""
import argparse
import csv
import hashlib
import io
import json
import os
import sys
from datetime import date, datetime, time, timezone
from decimal import Decimal
from pathlib import Path

from src.validation import key, validate

FILES = {"orders": "orders.csv", "customers": "customers.json", "products": "products.csv"}
SQL_DIR = Path(__file__).resolve().parent.parent / "sql" / "transforms"


def sql(name):
    return (SQL_DIR / (name + ".sql")).read_text(encoding="utf-8")


def read_batch(root, batch_date):
    folder = root / batch_date.isoformat()
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("batch_date") != batch_date.isoformat() or manifest.get("algorithm") != "sha256" or set(manifest.get("files", {})) != set(FILES.values()):
        raise ValueError("Manifest date, algorithm, or file list is invalid.")
    contents = {kind: (folder / name).read_bytes() for kind, name in FILES.items()}
    hashes = {FILES[kind]: hashlib.sha256(data).hexdigest() for kind, data in contents.items()}
    if hashes != manifest["files"]:
        raise ValueError("Source checksum does not match manifest.")
    records = {}
    for kind, data in contents.items():
        text = data.decode("utf-8-sig")
        if kind == "customers":
            records[kind] = json.loads(text)
            if not isinstance(records[kind], list):
                raise ValueError("customers.json must contain an array.")
        else:
            reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
            if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)):
                raise ValueError(f"Invalid CSV header: {FILES[kind]}")
            records[kind] = list(reader)
            if any(None in row for row in records[kind]):
                raise ValueError(f"Extra CSV columns in {FILES[kind]}")
    return records, hashes


def run(conn, root, batch_date):
    from psycopg.types.json import Jsonb
    # Parse and verify before registration: an unreadable delivery cannot safely be identified.
    records, hashes = read_batch(root, batch_date)
    # Session lock covers registration, promotion and failure logging as one serialized operation.
    conn.execute("SELECT pg_advisory_lock(745192)")
    try:
        return _run_locked(conn, batch_date, records, hashes, Jsonb)
    finally:
        conn.execute("SELECT pg_advisory_unlock(745192)")


def _run_locked(conn, batch_date, records, hashes, Jsonb):
    with conn.transaction():
        latest = conn.execute("SELECT max(b.batch_date) FROM staging.batches b JOIN staging.etl_run_logs r ON r.batch_id=b.batch_id WHERE r.status='succeeded'").fetchone()[0]
        if latest is not None and batch_date < latest:
            raise ValueError(f"Out-of-order batch {batch_date}; latest successful batch is {latest}.")
        row = conn.execute("SELECT batch_id FROM staging.batches WHERE batch_date = %s", (batch_date,)).fetchone()
        if row:
            batch_id = row[0]
            existing = dict(conn.execute("SELECT source_file, sha256 FROM staging.batch_files WHERE batch_id = %s", (batch_id,)).fetchall())
            if existing != hashes:
                raise ValueError("Changed delivery for an existing batch date is not supported.")
        else:
            batch_id = conn.execute("INSERT INTO staging.batches (batch_date) VALUES (%s) RETURNING batch_id", (batch_date,)).fetchone()[0]
            for name, digest in hashes.items():
                conn.execute("INSERT INTO staging.batch_files (batch_id, source_file, sha256) VALUES (%s, %s, %s)", (batch_id, name, digest))
        run_id = conn.execute("INSERT INTO staging.etl_run_logs (batch_id, status) VALUES (%s, 'running') RETURNING run_id", (batch_id,)).fetchone()[0]
    try:
        with conn.transaction():
            findings = validate(records, batch_date)
            total = sum(map(len, records.values()))
            for kind, rows in records.items():
                for pos, row in enumerate(rows, 1):
                    conn.execute("INSERT INTO staging.raw_records (run_id, source_file, record_position, source_type, raw_payload) VALUES (%s, %s, %s, %s, %s)", (run_id, FILES[kind], pos, kind, Jsonb(row)))
            effective_at = datetime.combine(batch_date, time.min, timezone.utc)
            for pos, row in enumerate(records['customers'], 1):
                if ('customers', pos) not in findings:
                    values = {field: (value.strip() or None) if isinstance(value, str) else value for field, value in row.items()}
                    values['effective_at'] = effective_at
                    conn.execute(sql('customer_close'), values)
                    conn.execute(sql('customer_insert'), values)
            for pos, row in enumerate(records['products'], 1):
                if ('products', pos) not in findings:
                    values = {field: (value.strip() or None) if isinstance(value, str) else value for field, value in row.items()}
                    conn.execute(sql('product_upsert'), values)
            loaded = 0
            for pos, row in enumerate(records['orders'], 1):
                if ('orders', pos) in findings:
                    continue
                values = {field: value.strip() for field, value in row.items()}
                values['line_number'] = int(values['line_number'])
                values['quantity'] = int(values['quantity'])
                values['unit_price_at_order'] = Decimal(values['unit_price_at_order'])
                values['line_total'] = Decimal(values['line_total'])
                values['order_timestamp'] = datetime.fromisoformat(values['order_timestamp'].replace('Z', '+00:00'))
                values['batch_id'] = batch_id
                existing = conn.execute(sql('order_lookup'), values).fetchone()
                expected = tuple(values[name] for name in ('order_id', 'line_number', 'customer_id', 'product_id', 'quantity', 'unit_price_at_order', 'line_total', 'order_timestamp'))
                if existing is not None:
                    if tuple(existing) != expected:
                        findings[('orders', pos)] = [('conflicting_order_line', 'Existing order-line key has different attributes; corrections are unsupported.')]
                    continue
                inserted = conn.execute(sql('order_insert'), values).fetchone()
                if inserted is None:
                    findings[('orders', pos)] = [('unresolved_warehouse_reference', 'No effective customer version, product, or calendar date matches this order.')]
                else:
                    loaded += 1
            for kind, rows in records.items():
                for pos, row in enumerate(rows, 1):
                    record_key = '|'.join(key(kind, row)) if isinstance(row, dict) else None
                    for code, reason in findings.get((kind, pos), []):
                        conn.execute("INSERT INTO audit.quarantine_errors (run_id, source_file, record_position, record_key, rule_code, error_reason, raw_payload) VALUES (%s, %s, %s, %s, %s, %s, %s)", (run_id, FILES[kind], pos, record_key, code, reason, Jsonb(row)))
            conn.execute("UPDATE staging.etl_run_logs SET status='succeeded', finished_at=now(), rows_read=%s, rows_staged=%s, rows_loaded=%s, rows_quarantined=%s WHERE run_id=%s", (total, total, loaded, len(findings), run_id))
        print(f"run={run_id} batch={batch_date} read={total} staged={total} quarantined={len(findings)} loaded={loaded}")
    except Exception as exc:
        with conn.transaction():
            conn.execute("UPDATE staging.etl_run_logs SET status='failed', finished_at=now(), error_summary=%s WHERE run_id=%s", (str(exc)[:2000], run_id))
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--batch-date", type=date.fromisoformat)
    group.add_argument("--all", action="store_true")
    parser.add_argument("--input-dir", type=Path, default=Path("data/incoming"))
    args = parser.parse_args()
    try:
        from dotenv import load_dotenv
        import psycopg
        load_dotenv()
        dates = [args.batch_date] if args.batch_date else sorted(date.fromisoformat(p.name) for p in args.input_dir.iterdir() if p.is_dir())
        if not dates:
            raise ValueError("No batches found.")
        with psycopg.connect(host="127.0.0.1", port=os.getenv("POSTGRES_PORT", "5432"), dbname=os.getenv("POSTGRES_DB", "retail_etl"), user=os.getenv("POSTGRES_USER", "retail_etl"), password=os.getenv("POSTGRES_PASSWORD", "local_development_only"), autocommit=True) as conn:
            for day in dates:
                run(conn, args.input_dir, day)
    except Exception as exc:
        print(f"Pipeline failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
