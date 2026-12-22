"""Shared helpers for the plan-quota project."""
import datetime, json, os, sqlite3

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(PROJECT, 'db', 'plan_quota.db')
SCHEMA_ARCHIVE = os.path.join(PROJECT, 'db', 'schema_archive.sql')
MAINT_TABLES = ['archive_batches', 'archive_plans', 'archive_quota_model', 'manual_plans', 'manual_quota_model', 'manual_sources', 'update_log']

def now():
    return datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')

def connect(path=DB):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    return con

def ensure_maint_tables(con):
    con.executescript(open(SCHEMA_ARCHIVE, encoding='utf-8').read())

def log(con, action, source=None, detail=None):
    con.execute('INSERT INTO update_log(run_at, action, source, detail) VALUES (?,?,?,?)', (now(), action, source, detail))

def table_exists(con, name):
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None

def columns(con, table):
    return [r[1] for r in con.execute(f'PRAGMA table_info({table})')]

def norm_model(name):
    import re
    if not name: return None
    s = name.lower().strip().replace('·', ' ').replace('_', '-')
    s = re.sub(r'\s*\(.*?\)\s*', '', s)
    prev = None
    while prev != s:
        prev = s
        s = re.sub(r'(\d)-(\d)', r'\1.\2', s)
    return re.sub(r'[\s\-]+', '', s)
