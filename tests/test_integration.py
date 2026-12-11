import hashlib
import json
from datetime import date
from decimal import Decimal

import pytest

import src.run_pipeline as pipeline

pytestmark = pytest.mark.integration


def load_all(db, batches):
    for day in range(6, 11):
        pipeline.run(db, batches, date(2025, 1, day))


def scalar(db, query):
    return db.execute(query).fetchone()[0]


def test_quarantine_and_valid_records_are_loaded(db, batches):
    pipeline.run(db, batches, date(2025, 1, 6))
    assert db.execute('SELECT rows_read, rows_staged, rows_loaded, rows_quarantined, status FROM staging.etl_run_logs').fetchone() == (11, 11, 2, 5, 'succeeded')
    assert scalar(db, 'SELECT count(*) FROM warehouse.fact_order_lines') == 2
    assert scalar(db, "SELECT count(*) FROM audit.quarantine_errors WHERE rule_code = 'duplicate_key'") == 2
    assert scalar(db, "SELECT count(*) FROM audit.quarantine_errors WHERE raw_payload->>'order_id' = 'BADNULL'") >= 1


def test_history_temporal_join_and_replay(db, batches):
    load_all(db, batches)
    rows = db.execute("SELECT effective_from::date, effective_to::date, is_current FROM warehouse.dim_customers WHERE customer_id='C001' ORDER BY effective_from").fetchall()
    assert rows == [(date(2025,1,6), date(2025,1,8), False), (date(2025,1,8), date(2025,1,9), False), (date(2025,1,9), date(2025,1,10), False), (date(2025,1,10), None, True)]
    assert db.execute("SELECT f.order_id, c.effective_from::date FROM warehouse.fact_order_lines f JOIN warehouse.dim_customers c USING(customer_sk) WHERE f.line_number=1 ORDER BY f.order_id").fetchall() == [('O001', date(2025,1,6)), ('O002', date(2025,1,6)), ('O003', date(2025,1,8)), ('O004', date(2025,1,9)), ('O005', date(2025,1,10))]
    assert scalar(db, 'SELECT count(*) FROM warehouse.fact_order_lines') == 10
    assert db.execute("SELECT f.unit_price_at_order,p.unit_price FROM warehouse.fact_order_lines f JOIN warehouse.dim_products p USING(product_sk) WHERE f.order_id='O001' AND f.line_number=1").fetchone() == (Decimal('10.00'), Decimal('12.00'))
    before = db.execute('SELECT count(*), max(customer_sk) FROM warehouse.dim_customers').fetchone()
    pipeline.run(db, batches, date(2025, 1, 10))
    assert db.execute('SELECT count(*), max(customer_sk) FROM warehouse.dim_customers').fetchone() == before
    assert scalar(db, 'SELECT count(*) FROM warehouse.fact_order_lines') == 10
    assert db.execute('SELECT rows_loaded,status FROM staging.etl_run_logs ORDER BY run_id DESC LIMIT 1').fetchone() == (0, 'succeeded')
    with pytest.raises(ValueError, match='Out-of-order'):
        pipeline.run(db, batches, date(2025, 1, 6))


def test_changed_delivery_is_rejected(db, batches):
    day = date(2025, 1, 6)
    pipeline.run(db, batches, day)
    folder = batches / day.isoformat()
    file = folder / 'orders.csv'
    file.write_bytes(file.read_bytes() + b'\n')
    manifest_path = folder / 'manifest.json'
    manifest = json.loads(manifest_path.read_text())
    manifest['files']['orders.csv'] = hashlib.sha256(file.read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='Changed delivery'):
        pipeline.run(db, batches, day)
    assert scalar(db, 'SELECT count(*) FROM warehouse.fact_order_lines') == 2


def test_failure_rolls_back_promotion_and_records_failure(db, batches, monkeypatch):
    original = pipeline.sql
    def fail_on_order(name):
        if name == 'order_insert':
            raise RuntimeError('injected failure')
        return original(name)
    monkeypatch.setattr(pipeline, 'sql', fail_on_order)
    with pytest.raises(RuntimeError, match='injected failure'):
        pipeline.run(db, batches, date(2025, 1, 6))
    assert scalar(db, 'SELECT count(*) FROM warehouse.dim_customers') == 0
    assert scalar(db, 'SELECT count(*) FROM staging.raw_records') == 0
    assert db.execute('SELECT status, error_summary FROM staging.etl_run_logs').fetchone() == ('failed', 'injected failure')


def test_replay_keeps_findings_per_run_without_duplicate_facts(db, batches):
    day = date(2025, 1, 6)
    pipeline.run(db, batches, day)
    pipeline.run(db, batches, day)
    assert scalar(db, 'SELECT count(*) FROM warehouse.fact_order_lines') == 2
    assert db.execute('SELECT rows_loaded, rows_quarantined FROM staging.etl_run_logs ORDER BY run_id').fetchall() == [(2, 5), (0, 5)]
    assert [row[0] for row in db.execute('SELECT count(*) FROM audit.quarantine_errors GROUP BY run_id ORDER BY run_id').fetchall()] == [7, 7]


def test_conflicting_existing_order_is_quarantined(db, batches):
    pipeline.run(db, batches, date(2025, 1, 6))
    folder = batches / '2025-01-08'
    file = folder / 'orders.csv'
    content = file.read_text(encoding='utf-8').replace('O001,1,C001,P001,2,10.00,20.00', 'O001,1,C001,P001,3,10.00,30.00')
    file.write_text(content, encoding='utf-8', newline='\n')
    manifest_path = folder / 'manifest.json'
    manifest = json.loads(manifest_path.read_text())
    manifest['files']['orders.csv'] = hashlib.sha256(file.read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps(manifest))
    pipeline.run(db, batches, date(2025, 1, 8))
    assert scalar(db, "SELECT count(*) FROM audit.quarantine_errors WHERE rule_code='conflicting_order_line'") == 1
    assert db.execute("SELECT quantity FROM warehouse.fact_order_lines WHERE order_id='O001' AND line_number=1").fetchone() == (2,)
