#!/usr/bin/env python3
"""Query the merged plan-quota database.

  python3 query.py plan <关键词>          按套餐名/渠道/对齐键查套餐，列出各站的模型级额度
  python3 query.py model <模型关键词>     按模型查所有套餐的额度
  python3 query.py compare <对齐键或关键词> 同一套餐在三个站的模型级数字并排（不合并数字）
  python3 query.py sql "<SELECT ...>"     直接执行只读 SQL
  python3 query.py stats                 统计
  python3 query.py mzz [关键词]           模真真套餐级信息（207 档：价格、计费、地区、额度说明、限制、状态、缺失字段）
  python3 query.py mainstream            主流套餐的模型级额度覆盖情况
  python3 query.py gaps                  数据缺口说明
加 --all 显示历史/归档记录（默认 modeldial 只显示 current/displayed/unspecified）。
加 --csv 输出 CSV。
"""
import csv, os, sqlite3, sys

DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'db', 'plan_quota.db')

def out(cur, as_csv=False):
    cols = [d[0] for d in cur.description]
    rows = cur.fetchall()
    if as_csv:
        w = csv.writer(sys.stdout); w.writerow(cols); w.writerows(rows); return
    def f(v):
        if v is None: return ''
        if isinstance(v, float): return f'{v:.4g}'
        return str(v)
    widths = [max(len(c), *(len(f(r[i])) for r in rows)) if rows else len(c) for i, c in enumerate(cols)]
    widths = [min(w, 60) for w in widths]
    print(' | '.join(c.ljust(widths[i]) for i, c in enumerate(cols)))
    print('-+-'.join('-' * w for w in widths))
    for r in rows:
        print(' | '.join(f(v)[:60].ljust(widths[i]) for i, v in enumerate(r)))
    print(f'({len(rows)} rows)')

CUR = "(q.source <> 'modeldial' OR q.record_status IN ('current','displayed','unspecified','no_sample'))"

def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    flags = {a for a in sys.argv[1:] if a.startswith('--')}
    if not args:
        print(__doc__); return
    con = sqlite3.connect(DB)
    cmd = args[0]
    kw = ' '.join(args[1:])
    filt = '' if '--all' in flags else ' AND ' + CUR
    like = f'%{kw}%'
    if cmd == 'plan':
        cur = con.execute(f'''SELECT q.source, p.provider, p.plan_name, p.monthly_price, p.currency, q.canonical_plan,
            q.model_name, q.time_tier, q.context_tier, q.service_tier, q.scope, q.monthly_yi, q.five_hour_tokens, q.weekly_tokens,
            q.basis_class, q.basis_raw, q.record_status, q.source_date
            FROM quota_model q JOIN plans p USING(plan_id)
            WHERE (p.plan_name LIKE ? OR p.provider LIKE ? OR q.canonical_plan LIKE ? OR p.source_plan_key LIKE ?) {filt}
            ORDER BY q.canonical_plan, q.model_norm, q.source''', (like, like, like, like))
    elif cmd == 'model':
        cur = con.execute(f'''SELECT q.model_name, q.source, p.provider, p.plan_name, p.monthly_price, p.currency, q.canonical_plan,
            q.time_tier, q.context_tier, q.service_tier, q.monthly_yi, q.basis_class, q.record_status, q.scope
            FROM quota_model q JOIN plans p USING(plan_id)
            WHERE (q.model_name LIKE ? OR q.model_norm LIKE ?) {filt}
            ORDER BY q.model_norm, q.canonical_plan, q.source''', (like, like, ))
    elif cmd == 'compare':
        cur = con.execute(f'''SELECT q.canonical_plan, q.model_norm, q.source, p.provider, p.plan_name, q.model_name,
            q.time_tier, q.service_tier, q.monthly_yi, q.basis_class, q.basis_raw, q.record_status, q.scope
            FROM quota_model q JOIN plans p USING(plan_id)
            WHERE (q.canonical_plan LIKE ? OR p.plan_name LIKE ? OR p.provider LIKE ?) {filt}
            ORDER BY q.canonical_plan, q.model_norm, q.source''', (like, like, like))
    elif cmd == 'mzz':
        cur = con.execute("""SELECT source_plan_key AS slug, provider, plan_name, monthly_price, currency, price_cny, billing_period,
            region, audience, purchase_status, quota_summary, quota_source, limit_text, conditions, supported_models,
            canonical_plan, github_listed, mainstream_family, missing_plan_fields, source_url
            FROM plans WHERE source='mozhenzhen' AND (source_plan_key LIKE ? OR provider LIKE ? OR plan_name LIKE ? OR canonical_plan LIKE ?)
            ORDER BY provider, price_cny""", (like, like, like, like))
    elif cmd == 'mainstream':
        cur = con.execute("""SELECT p.mainstream_family AS family, p.source_plan_key AS slug, p.plan_name, p.monthly_price, p.currency,
            p.model_count AS listed_models,
            SUM(CASE WHEN q.scope='model' THEN 1 ELSE 0 END) AS model_rows,
            SUM(CASE WHEN q.scope='model' AND q.monthly_yi IS NOT NULL THEN 1 ELSE 0 END) AS rows_with_number
            FROM plans p LEFT JOIN quota_model q ON q.plan_id=p.plan_id
            WHERE p.source='mozhenzhen' AND p.mainstream_family IS NOT NULL
            GROUP BY p.plan_id ORDER BY p.mainstream_family, p.price_cny""")
    elif cmd == 'sql':
        if not kw.strip().lower().startswith(('select', 'with')):
            sys.exit('只允许 SELECT / WITH 查询')
        cur = con.execute(kw)
    elif cmd == 'stats':
        cur = con.execute('''SELECT q.source, q.scope, COUNT(*) AS rows_, COUNT(q.monthly_yi) AS with_monthly,
            COUNT(DISTINCT q.plan_id) AS plans FROM quota_model q GROUP BY q.source, q.scope''')
    elif cmd == 'gaps':
        cur = con.execute('SELECT * FROM gaps')
    else:
        print(__doc__); return
    out(cur, '--csv' in flags)

if __name__ == '__main__':
    main()
