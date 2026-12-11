"""Local synthetic pipeline monitoring and batch controls."""
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd
import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row
import streamlit as st

load_dotenv()
st.set_page_config(page_title='Retail ETL | Pipeline health', layout='wide')
st.title('Retail ETL | Pipeline health')
st.caption('Synthetic data · Local demonstration · Refresh the page to update')
ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / 'data' / 'incoming'


def query(conn, statement):
    return conn.execute(statement).fetchall()


try:
    with psycopg.connect(
        host=os.getenv('POSTGRES_HOST', '127.0.0.1'),
        port=os.getenv('POSTGRES_PORT', '5432'),
        dbname=os.getenv('POSTGRES_DB', 'retail_etl'),
        user=os.getenv('POSTGRES_USER', 'retail_etl'),
        password=os.getenv('POSTGRES_PASSWORD', 'local_development_only'),
        row_factory=dict_row,
        options='-c default_transaction_read_only=on',
    ) as conn:
        runs = query(conn, """SELECT r.run_id, b.batch_date, r.status, r.started_at,
                    r.finished_at, r.rows_read, r.rows_staged, r.rows_loaded,
                    r.rows_quarantined, r.error_summary
                    FROM staging.etl_run_logs r JOIN staging.batches b USING(batch_id)
                    ORDER BY r.run_id DESC LIMIT 50""")
        reasons = query(conn, """SELECT rule_code, count(*) AS findings
                    FROM audit.quarantine_errors GROUP BY rule_code
                    ORDER BY findings DESC, rule_code""")
        trends = query(conn, """SELECT b.batch_date, count(*) AS findings
                    FROM audit.quarantine_errors q
                    JOIN staging.etl_run_logs r USING(run_id)
                    JOIN staging.batches b USING(batch_id)
                    GROUP BY b.batch_date ORDER BY b.batch_date""")
        totals = query(conn, """SELECT count(*) AS order_lines,
                    coalesce(sum(line_total), 0) AS sales,
                    coalesce(sum(quantity), 0) AS units
                    FROM warehouse.fact_order_lines""")[0]
        by_day = query(conn, """SELECT d.full_date, count(*) AS order_lines,
                    sum(f.line_total) AS sales
                    FROM warehouse.fact_order_lines f JOIN warehouse.dim_date d USING(date_key)
                    GROUP BY d.full_date ORDER BY d.full_date""")
except (psycopg.Error, OSError) as exc:
    st.error('Could not read the database. Start the PostgreSQL container and check your .env settings.')
    st.caption(f'Database error: {exc.__class__.__name__}')
    st.stop()

with st.sidebar:
    st.header('Local pipeline controls')
    st.caption('Runs local commands against the configured database. Use only with trusted users and synthetic data; this interface has no authentication.')
    batches = sorted(p.name for p in INPUT.iterdir() if p.is_dir()) if INPUT.exists() else []
    if st.button('Generate synthetic batches', disabled=bool(batches), help='Available only when no batch directories exist.'):
        result = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'generate_data.py')], cwd=ROOT, capture_output=True, text=True, timeout=120)
        if result.returncode:
            st.error('Generation failed. ' + result.stderr)
        else:
            st.success('Synthetic batches generated.')
            st.rerun()
    successful = [str(r['batch_date']) for r in runs if r.get('status') == 'succeeded' and r.get('batch_date')]
    last_batch = max(successful) if successful else None
    available = [day for day in batches if last_batch is None or day > last_batch][:1]
    if last_batch and last_batch in batches:
        available.insert(0, last_batch)
    if available:
        chosen = st.selectbox('Batch date', available, index=0, help='Choose the latest successful batch to replay or a later batch to process.')
        if st.button('Run selected batch'):
            try:
                result = subprocess.run([sys.executable, '-m', 'src.run_pipeline', '--batch-date', chosen], cwd=ROOT, capture_output=True, text=True, timeout=120)
                if result.returncode:
                    st.error('Pipeline failed. ' + result.stderr)
                else:
                    st.session_state['pipeline_result'] = result.stdout.strip()
                    st.rerun()
            except subprocess.TimeoutExpired:
                st.error('The command exceeded 120 seconds. Check the run log before retrying.')
    else:
        st.info('Generate batches to enable processing.')
    if st.session_state.get('pipeline_result'):
        st.success(st.session_state['pipeline_result'])

latest = runs[0] if runs else None
cards = st.columns(4)
cards[0].metric('Latest run', latest['status'].upper() if latest else 'No runs')
cards[1].metric('Order lines', f"{totals['order_lines']:,}")
cards[2].metric('Sales', f"${totals['sales']:,.2f}")
cards[3].metric('Units', f"{totals['units']:,}")

st.subheader('Recent pipeline runs')
st.caption('Loaded = newly inserted order lines. Quarantined = distinct source records, not rule findings.')
if runs:
    st.dataframe(runs, use_container_width=True, hide_index=True)
else:
    st.info('No runs yet. Generate data and run the pipeline to populate this view.')

left, right = st.columns(2)
with left:
    st.subheader('Quarantine by rule')
    st.caption('Each failed rule counts once per record per run; reruns are included.')
    if reasons:
        st.bar_chart(pd.DataFrame(reasons).set_index('rule_code'))
        st.dataframe(reasons, use_container_width=True, hide_index=True)
    else:
        st.info('No quarantine findings.')
with right:
    st.subheader('Quarantine by batch date')
    st.caption('Finding counts include repeated executions of the same batch.')
    if trends:
        st.dataframe(trends, use_container_width=True, hide_index=True)
    else:
        st.info('No quarantine findings.')

st.subheader('Warehouse sales by order date')
st.caption('Line totals from loaded facts; synthetic data only.')
if by_day:
    st.dataframe(by_day, use_container_width=True, hide_index=True)
else:
    st.info('No order lines loaded yet.')
