-- 归档与维护记录。当前数据在 plans / quota_model；旧数据只放在 archive_* 表。
CREATE TABLE IF NOT EXISTS archive_batches (
  archive_batch_id INTEGER PRIMARY KEY AUTOINCREMENT,
  archived_at TEXT NOT NULL,          -- 归档时间（本地时间）
  reason TEXT NOT NULL,               -- 归档原因
  source TEXT,                        -- 涉及来源，多个用逗号
  plans_count INTEGER,
  quota_count INTEGER,
  note TEXT
);
CREATE TABLE IF NOT EXISTS archive_plans (
  archive_row_id INTEGER PRIMARY KEY AUTOINCREMENT,
  archive_batch_id INTEGER NOT NULL REFERENCES archive_batches(archive_batch_id),
  archived_at TEXT NOT NULL,
  archive_reason TEXT NOT NULL,
  orig_plan_id TEXT NOT NULL,
  source TEXT, source_plan_key TEXT, canonical_plan TEXT, variant TEXT, provider TEXT, plan_name TEXT,
  monthly_price REAL, currency TEXT, price_cny REAL, status TEXT, source_url TEXT, source_updated TEXT, fetched_date TEXT,
  plan_json TEXT NOT NULL             -- 归档当时 plans 整行
);
CREATE TABLE IF NOT EXISTS archive_quota_model (
  archive_row_id INTEGER PRIMARY KEY AUTOINCREMENT,
  archive_batch_id INTEGER NOT NULL REFERENCES archive_batches(archive_batch_id),
  archived_at TEXT NOT NULL,
  archive_reason TEXT NOT NULL,
  orig_quota_id INTEGER,
  source TEXT, plan_id TEXT, canonical_plan TEXT, model_name TEXT, scope TEXT,
  five_hour_tokens REAL, weekly_tokens REAL, monthly_tokens REAL, monthly_yi REAL,
  api_equiv_usd_month REAL, equiv_api_value_cny REAL, value_multiple REAL,
  basis_raw TEXT, basis_class TEXT, record_status TEXT, source_date TEXT, source_url TEXT, fetched_date TEXT,
  quota_json TEXT NOT NULL            -- 归档当时 quota_model 整行（含当时数值）
);
CREATE TABLE IF NOT EXISTS manual_plans (
  plan_id TEXT PRIMARY KEY,           -- 手工添加的套餐；重建数据库后会重新写入 plans
  source TEXT NOT NULL,
  source_plan_key TEXT NOT NULL,
  canonical_plan TEXT,
  provider TEXT,
  plan_name TEXT NOT NULL,
  monthly_price REAL, currency TEXT, price_cny REAL,
  status TEXT, region TEXT, audience TEXT, limit_text TEXT, conditions TEXT,
  official_url TEXT, source_url TEXT, source_date TEXT,
  added_at TEXT NOT NULL, added_by TEXT, note TEXT
);
CREATE TABLE IF NOT EXISTS manual_quota_model (
  manual_id INTEGER PRIMARY KEY AUTOINCREMENT,
  plan_id TEXT NOT NULL,
  source TEXT NOT NULL,
  canonical_plan TEXT,
  model_name TEXT NOT NULL,
  model_norm TEXT,
  scope TEXT DEFAULT 'model',
  time_tier TEXT, context_tier TEXT, service_tier TEXT,
  five_hour_tokens REAL, weekly_tokens REAL, monthly_tokens REAL,
  api_equiv_usd_month REAL, api_equiv_usd_week REAL, api_equiv_usd_5h REAL,
  equiv_api_value_cny REAL,
  basis_raw TEXT, basis_class TEXT,
  source_url TEXT, source_date TEXT,
  added_at TEXT NOT NULL, note TEXT
);
CREATE TABLE IF NOT EXISTS manual_sources (
  source TEXT PRIMARY KEY,
  site TEXT, data_url TEXT, license TEXT, fetched_date TEXT, source_data_date TEXT, notes TEXT,
  added_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS update_log (
  log_id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_at TEXT NOT NULL,
  action TEXT NOT NULL,               -- rebuild / archive / add-plan / add-source / import-csv ...
  source TEXT,
  detail TEXT
);
