from datetime import date

import pytest

from src.run_pipeline import read_batch
from src.validation import validate


def test_generated_dirty_records_and_clean_batches(batches):
    expected = [5, 4, 0, 0, 0]
    for day, count in enumerate(expected, 6):
        batch_date = date(2025, 1, day)
        records, _ = read_batch(batches, batch_date)
        findings = validate(records, batch_date)
        assert len(findings) == count
        if day == 6:
            assert [f[0] for f in findings['orders', 3]] == ['duplicate_key']
            assert [f[0] for f in findings['orders', 4]] == ['duplicate_key']
        if day == 7:
            codes = {code for rules in findings.values() for code, _ in rules}
            assert {'invalid_timestamp', 'future_timestamp', 'missing_customer_id', 'missing_product_id'} <= codes


def test_checksum_mismatch_fails_before_processing(batches):
    file = batches / '2025-01-06' / 'orders.csv'
    file.write_bytes(file.read_bytes() + b'\n')
    with pytest.raises(ValueError, match='checksum'):
        read_batch(batches, date(2025, 1, 6))
