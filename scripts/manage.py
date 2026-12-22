#!/usr/bin/env python3
"""维护命令：添加数据来源、添加套餐、录入/导入模型额度、查看维护记录。

手工添加的内容写进 manual_* 表，再同步到当前表，所以 scripts/rebuild.py 从 raw/ 重建后仍会保留。
数值只写来源给出的；没给的留空，脚本不会替你编数。

  python3 scripts/manage.py add-source --source mysite --site "https://example.com" [--data-url URL] [--license 说明] [--notes 说明]
  python3 scripts/manage.py add-plan --source mysite --provider "某厂商" --plan-name "Pro" [--monthly-price 20 --currency USD]
        [--price-cny 136] [--canonical-plan 对齐键] [--status manual] [--region 国内|国际] [--source-url URL] [--source-date YYYY-MM-DD] [--note 说明]
  python3 scripts/manage.py add-quota --plan-id <plan_id> --model "某模型" [--five-hour N] [--weekly N] [--monthly N]
        [--api-usd-month N] [--basis-class official|measured|calculated] [--source-url URL] [--source-date YYYY-MM-DD] [--note 说明]
  python3 scripts/manage.py import-csv 文件.csv      # 列名见 docs/manual_quota_template.csv
  python3 scripts/manage.py list                    # 列出手工来源、套餐、模型行和更新日志
Token 数按“个”填（1 亿 = 100000000）。
"""
import argparse, csv, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pq_common import *
import rebuild

def num(v):
    if v is None: return None
    v = str(v).strip().replace(',', '')
    return None if v == '' else float(v)

def sync():
    con = connect(); ensure_maint_tables(con)
    r = rebuild.apply_manual(con); con.commit()
    drop_replaced_current(con)
    # 手工套餐如果状态本身就是旧状态（例如来源说已下架），也按归档规则移入归档
    import archive
    archive.auto_archive(con)
    con.close()
    return r

def add_source(a):
    con = connect(); ensure_maint_tables(con)
    con.execute('INSERT OR REPLACE INTO manual_sources(source, site, data_url, license, fetched_date, source_data_date, notes, added_at) VALUES (?,?,?,?,?,?,?,?)',
                (a.source, a.site, a.data_url, a.license, a.fetched_date or now()[:10], a.source_data_date, a.notes, now()))
    log(con, 'add-source', a.source, a.site); con.commit(); con.close(); sync()
    print('已添加来源', a.source)

def plan_id_for(source, plan_key):
    return f'{source}:{plan_key}'

def add_plan_row(con, d):
    key = d.get('source_plan_key') or d['plan_name']
    pid = d.get('plan_id') or plan_id_for(d['source'], key)
    con.execute('''INSERT OR REPLACE INTO manual_plans(plan_id, source, source_plan_key, canonical_plan, provider, plan_name, monthly_price, currency,
        price_cny, status, region, audience, limit_text, conditions, official_url, source_url, source_date, added_at, added_by, note)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
        (pid, d['source'], key, d.get('canonical_plan'), d.get('provider'), d['plan_name'], num(d.get('monthly_price')), d.get('currency'),
         num(d.get('price_cny')), d.get('status') or 'manual', d.get('region'), d.get('audience'), d.get('limit_text'), d.get('conditions'),
         d.get('official_url'), d.get('source_url'), d.get('source_date'), now(), d.get('added_by'), d.get('note')))
    return pid

def add_quota_row(con, d):
    pid = d['plan_id']
    src = d.get('source') or con.execute('SELECT source FROM plans WHERE plan_id=? UNION SELECT source FROM manual_plans WHERE plan_id=? UNION SELECT source FROM archive_plans WHERE orig_plan_id=?', (pid, pid, pid)).fetchone()
    if not src: raise SystemExit('找不到套餐 ' + pid + '，先 add-plan')
    src = src if isinstance(src, str) else src[0]
    if d.get('source') and d['source'] != src: raise SystemExit(f"来源不一致：套餐 {pid} 属于 {src}，填写的是 {d['source']}")
    # 同一来源同一套餐同一模型同一档位只保留最新一条手工记录
    con.execute('''DELETE FROM manual_quota_model WHERE plan_id=? AND model_name=? AND COALESCE(time_tier,'')=COALESCE(?,'')
                   AND COALESCE(context_tier,'')=COALESCE(?,'') AND COALESCE(service_tier,'')=COALESCE(?,'') AND COALESCE(scope,'model')=COALESCE(?,'model')''',
                (pid, d['model_name'], d.get('time_tier'), d.get('context_tier'), d.get('service_tier'), d.get('scope')))
    con.execute('''INSERT INTO manual_quota_model(plan_id, source, canonical_plan, model_name, scope, time_tier, context_tier, service_tier,
        five_hour_tokens, weekly_tokens, monthly_tokens, api_equiv_usd_month, api_equiv_usd_week, api_equiv_usd_5h, equiv_api_value_cny,
        basis_raw, basis_class, source_url, source_date, added_at, note) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
        (pid, src, d.get('canonical_plan'), d['model_name'], d.get('scope') or 'model', d.get('time_tier'), d.get('context_tier'), d.get('service_tier'),
         num(d.get('five_hour_tokens')), num(d.get('weekly_tokens')), num(d.get('monthly_tokens')), num(d.get('api_equiv_usd_month')),
         num(d.get('api_equiv_usd_week')), num(d.get('api_equiv_usd_5h')), num(d.get('equiv_api_value_cny')), d.get('basis_raw'),
         d.get('basis_class'), d.get('source_url'), d.get('source_date'), now(), d.get('note')))

def drop_replaced_current(con):
    """手工模型行覆盖同一来源、套餐、模型、档位的原当前行，避免同一来源出现两行。"""
    n = 0
    for m in con.execute('SELECT * FROM manual_quota_model').fetchall():
        cur = con.execute('''DELETE FROM quota_model WHERE plan_id=? AND model_name=? AND COALESCE(record_status,'')<>'manual'
            AND COALESCE(time_tier,'')=COALESCE(?,'') AND COALESCE(context_tier,'')=COALESCE(?,'') AND COALESCE(service_tier,'')=COALESCE(?,'')
            AND COALESCE(scope,'model')=COALESCE(?,'model')''', (m['plan_id'], m['model_name'], m['time_tier'], m['context_tier'], m['service_tier'], m['scope']))
        n += cur.rowcount
    con.commit(); return n

def add_plan(a):
    con = connect(); ensure_maint_tables(con)
    pid = add_plan_row(con, vars(a)); log(con, 'add-plan', a.source, pid); con.commit(); con.close(); sync()
    print('已添加套餐', pid, '。接着可以用 add-quota --plan-id', pid, '录入模型额度')

def add_quota(a):
    con = connect(); ensure_maint_tables(con)
    add_quota_row(con, vars(a)); log(con, 'add-quota', None, f'{a.plan_id} {a.model_name}'); con.commit(); con.close(); sync()
    print('已录入手工模型行', a.plan_id, a.model_name)

def import_csv(a):
    con = connect(); ensure_maint_tables(con)
    np_ = nq = 0
    with open(a.file, encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            row = {k.strip(): (v.strip() if isinstance(v, str) else v) for k, v in row.items() if k}
            kind = row.get('kind') or ('plan' if not row.get('model_name') else 'quota')
            if kind == 'plan':
                add_plan_row(con, row); np_ += 1
            elif kind == 'quota':
                if not row.get('plan_id'):
                    row['plan_id'] = plan_id_for(row['source'], row.get('source_plan_key') or row.get('plan_name', ''))
                add_quota_row(con, row); nq += 1
            else:
                raise SystemExit('kind 只能是 plan 或 quota：' + kind)
    log(con, 'import-csv', None, f'{a.file}: 套餐 {np_}，模型行 {nq}'); con.commit(); con.close(); sync()
    print(f'导入套餐 {np_}，模型行 {nq}')

def list_all(a):
    con = connect(); ensure_maint_tables(con)
    for t in ['manual_sources', 'manual_plans', 'manual_quota_model']:
        rs = con.execute(f'SELECT * FROM {t}').fetchall(); print(f'== {t}: {len(rs)}')
        for r in rs: print('  ', dict(r))
    print('== update_log（最近 20 条）')
    for r in con.execute('SELECT * FROM update_log ORDER BY log_id DESC LIMIT 20'): print('  ', dict(r))

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest='cmd', required=True)
    s = sp.add_parser('add-source'); s.add_argument('--source', required=True); s.add_argument('--site', required=True)
    for x in ['--data-url', '--license', '--fetched-date', '--source-data-date', '--notes']: s.add_argument(x)
    p = sp.add_parser('add-plan'); p.add_argument('--source', required=True); p.add_argument('--plan-name', required=True)
    for x in ['--provider', '--source-plan-key', '--plan-id', '--canonical-plan', '--monthly-price', '--currency', '--price-cny', '--status',
              '--region', '--audience', '--limit-text', '--conditions', '--official-url', '--source-url', '--source-date', '--added-by', '--note']: p.add_argument(x)
    q = sp.add_parser('add-quota'); q.add_argument('--plan-id', required=True); q.add_argument('--model', dest='model_name', required=True)
    for x in ['--source', '--canonical-plan', '--scope', '--time-tier', '--context-tier', '--service-tier', '--five-hour-tokens', '--weekly-tokens',
              '--monthly-tokens', '--api-equiv-usd-month', '--api-equiv-usd-week', '--api-equiv-usd-5h', '--equiv-api-value-cny', '--basis-raw',
              '--basis-class', '--source-url', '--source-date', '--note']: q.add_argument(x)
    c = sp.add_parser('import-csv'); c.add_argument('file')
    sp.add_parser('list')
    a = ap.parse_args()
    {'add-source': add_source, 'add-plan': add_plan, 'add-quota': add_quota, 'import-csv': import_csv, 'list': list_all}[a.cmd](a)

if __name__ == '__main__':
    main()
