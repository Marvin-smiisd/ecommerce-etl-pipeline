import os
import subprocess
import sys
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def batches(tmp_path):
    target = tmp_path / 'incoming'
    subprocess.run([sys.executable, str(ROOT / 'scripts/generate_data.py'), '--output-dir', str(target)], check=True, capture_output=True)
    return target


@pytest.fixture
def db():
    dsn = os.environ.get('TEST_DATABASE_URL')
    if not dsn:
        pytest.skip('Set TEST_DATABASE_URL to a disposable PostgreSQL test server; database creation is required.')
    name = 'retail_test_' + uuid.uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
        try:
            with psycopg.connect(make_conninfo(dsn, dbname=name), autocommit=True) as conn:
                for path in sorted((ROOT / 'sql').glob('0[1-4]_*.sql')):
                    conn.execute(path.read_text(encoding='utf-8'))
                yield conn
        finally:
            admin.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(name)))
