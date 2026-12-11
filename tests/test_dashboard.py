from decimal import Decimal
from pathlib import Path

from streamlit.testing.v1 import AppTest
import psycopg


def test_dashboard_renders_sample_read_only_results(monkeypatch):
    class Result:
        def __init__(self, rows):
            self.rows = rows

        def fetchall(self):
            return self.rows

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, statement):
            if 'FROM staging.etl_run_logs r JOIN' in statement:
                return Result([{'run_id': 1, 'status': 'succeeded'}])
            if 'GROUP BY rule_code' in statement:
                return Result([{'rule_code': 'invalid_timestamp', 'findings': 2}])
            if 'GROUP BY b.batch_date' in statement:
                return Result([{'batch_date': '2025-01-06', 'findings': 2}])
            if 'coalesce(sum(line_total)' in statement:
                return Result([{'order_lines': 1, 'sales': Decimal('20.00'), 'units': 2}])
            return Result([{'full_date': '2025-01-06', 'order_lines': 1, 'sales': Decimal('20.00')}])

    def connect(**kwargs):
        assert kwargs['options'] == '-c default_transaction_read_only=on'
        return Connection()

    monkeypatch.setattr(psycopg, 'connect', connect)
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / 'dashboard/app.py', default_timeout=60).run()
    assert not app.exception
    assert [metric.value for metric in app.metric] == ['SUCCEEDED', '1', '$20.00', '2']
