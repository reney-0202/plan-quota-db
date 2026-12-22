#!/usr/bin/env python3
"""Export the SQLite DB to a single local HTML page (no server needed)."""
import json, os, sqlite3
PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
con = sqlite3.connect(os.path.join(PROJECT, 'db', 'plan_quota.db'))
con.row_factory = sqlite3.Row
rows = [dict(r) for r in con.execute('''
  SELECT q.id, q.source, p.provider, p.plan_name, p.monthly_price, p.currency, p.status AS plan_status,
         q.canonical_plan, p.variant, q.model_name, q.model_norm, q.time_tier, q.context_tier, q.service_tier, q.scope,
         q.monthly_yi, q.five_hour_tokens, q.weekly_tokens, q.basis_class, q.basis_raw, q.confidence,
         q.record_status, q.source_date, q.source_url, q.fetched_date, q.method_note
  FROM quota_model q JOIN plans p USING(plan_id)''')]
gaps = [dict(r) for r in con.execute('SELECT * FROM gaps')]
sources = [dict(r) for r in con.execute('SELECT * FROM sources')]
plans = [dict(r) for r in con.execute('''
  SELECT source, provider, plan_name, source_plan_key, canonical_plan, monthly_price, currency, price_cny, billing_period,
         region, audience, status, purchase_status, quota_summary, quota_source, limit_text, conditions, supported_models, model_count,
         official_url, source_url, github_listed, mainstream_family, missing_plan_fields, plan_observed_date, fetched_date
  FROM plans ORDER BY source, provider, price_cny''')]
data = json.dumps({'rows': rows, 'gaps': gaps, 'sources': sources, 'plans': plans}, ensure_ascii=False).replace('</', '<\\/')
html = open(os.path.join(PROJECT, 'web', 'templates', 'plan_quota.html'), encoding='utf-8').read()
html = html.replace('__DATA__', data)
open(os.path.join(PROJECT, 'web', 'plan_quota.html'), 'w', encoding='utf-8').write(html)
print('wrote plan_quota.html', len(rows))
