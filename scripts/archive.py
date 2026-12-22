#!/usr/bin/env python3
"""把旧数据从当前表移到归档表（archive_plans / archive_quota_model），并写归档批次 archive_batches。

规则（只看状态字段，不凭名字猜）：
- plans.status 为 delisted（codingplan 已下架/老套餐）、archive、historical（modeldial）的套餐：整档归档，连同它的全部模型额度行
- 其余套餐里 record_status 为 historical / archive / delisted 的模型额度行：只归档这些行
- modeldial 标“旧订阅”但状态为 unspecified、且页面仍在展示的记录，不当作归档
归档保留来源、日期和当时整行数值（plan_json / quota_json）。重复执行不会重复归档。

用法：
  python3 scripts/archive.py                 # 按规则归档
  python3 scripts/archive.py --dry-run       # 只看会归档什么
  python3 scripts/archive.py --plan <plan_id> --reason "..."   # 手工归档某个套餐（及其模型行）
  python3 scripts/archive.py --list          # 列出归档批次
"""
import argparse, json, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pq_common import *

OLD_PLAN_STATUS = ('delisted', 'archive', 'historical')
OLD_ROW_STATUS = ('historical', 'archive', 'delisted')

def archive_set(con, plan_ids, row_ids, reason, dry=False):
    plan_ids = sorted(set(plan_ids)); row_ids = sorted(set(row_ids))
    plans = [dict(r) for pid in plan_ids for r in con.execute('SELECT * FROM plans WHERE plan_id=?', (pid,))]
    rows = [dict(r) for rid in row_ids for r in con.execute('SELECT * FROM quota_model WHERE id=?', (rid,))]
    srcs = sorted(set([p['source'] for p in plans] + [r['source'] for r in rows]))
    if dry or not (plans or rows):
        return len(plans), len(rows), srcs, None
    ts = now()
    cur = con.execute('INSERT INTO archive_batches(archived_at, reason, source, plans_count, quota_count) VALUES (?,?,?,?,?)',
                      (ts, reason, ','.join(srcs), len(plans), len(rows)))
    bid = cur.lastrowid
    for p in plans:
        con.execute('''INSERT INTO archive_plans(archive_batch_id, archived_at, archive_reason, orig_plan_id, source, source_plan_key,
            canonical_plan, variant, provider, plan_name, monthly_price, currency, price_cny, status, source_url, source_updated, fetched_date, plan_json)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', (bid, ts, reason, p['plan_id'], p['source'], p['source_plan_key'], p['canonical_plan'],
            p.get('variant'), p['provider'], p['plan_name'], p['monthly_price'], p['currency'], p['price_cny'], p['status'], p['source_url'],
            p.get('source_updated'), p['fetched_date'], json.dumps(p, ensure_ascii=False)))
    for r in rows:
        con.execute('''INSERT INTO archive_quota_model(archive_batch_id, archived_at, archive_reason, orig_quota_id, source, plan_id, canonical_plan,
            model_name, scope, five_hour_tokens, weekly_tokens, monthly_tokens, monthly_yi, api_equiv_usd_month, equiv_api_value_cny, value_multiple,
            basis_raw, basis_class, record_status, source_date, source_url, fetched_date, quota_json)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', (bid, ts, reason, r['id'], r['source'], r['plan_id'], r['canonical_plan'],
            r['model_name'], r['scope'], r['five_hour_tokens'], r['weekly_tokens'], r['monthly_tokens'], r['monthly_yi'], r['api_equiv_usd_month'],
            r['equiv_api_value_cny'], r['value_multiple'], r['basis_raw'], r['basis_class'], r['record_status'], r['source_date'], r['source_url'],
            r['fetched_date'], json.dumps(r, ensure_ascii=False)))
    for rid in row_ids: con.execute('DELETE FROM quota_model WHERE id=?', (rid,))
    for pid in plan_ids:
        con.execute('DELETE FROM quota_model WHERE plan_id=?', (pid,))
        con.execute('DELETE FROM plans WHERE plan_id=?', (pid,))
    return len(plans), len(rows), srcs, bid

def auto_archive(con, dry=False):
    ensure_maint_tables(con)
    out = []
    for st in OLD_PLAN_STATUS:
        pids = [r[0] for r in con.execute('SELECT plan_id FROM plans WHERE status=?', (st,))]
        rids = [r[0] for pid in pids for r in con.execute('SELECT id FROM quota_model WHERE plan_id=?', (pid,))]
        reason = {'delisted': '来源标记已下架/老套餐（status=delisted）', 'archive': '来源标记归档（status=archive）',
                  'historical': '来源标记历史记录（status=historical）'}[st]
        out.append((reason,) + archive_set(con, pids, rids, reason, dry))
    rids = [r[0] for r in con.execute(f"""SELECT q.id FROM quota_model q JOIN plans p USING(plan_id)
        WHERE q.record_status IN ({','.join('?'*len(OLD_ROW_STATUS))}) AND COALESCE(p.status,'') NOT IN ({','.join('?'*len(OLD_PLAN_STATUS))})""",
        OLD_ROW_STATUS + OLD_PLAN_STATUS)]
    out.append(('所在套餐仍在当前，但该模型行被来源标为 historical/archive/delisted',) +
               archive_set(con, [], rids, '所在套餐仍在当前，但该模型行被来源标为 historical/archive/delisted', dry))
    if not dry:
        log(con, 'archive', None, json.dumps([{'reason': o[0], 'plans': o[1], 'rows': o[2], 'batch': o[4]} for o in out], ensure_ascii=False))
        con.commit()
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--plan')
    ap.add_argument('--reason', default='手工归档')
    ap.add_argument('--list', action='store_true')
    a = ap.parse_args()
    con = connect(); ensure_maint_tables(con)
    if a.list:
        for r in con.execute('SELECT * FROM archive_batches ORDER BY archive_batch_id'): print(dict(r))
        return
    if a.plan:
        if not con.execute('SELECT 1 FROM plans WHERE plan_id=?', (a.plan,)).fetchone(): sys.exit('当前表里没有这个 plan_id：' + a.plan)
        rids = [r[0] for r in con.execute('SELECT id FROM quota_model WHERE plan_id=?', (a.plan,))]
        res = archive_set(con, [a.plan], rids, a.reason, a.dry_run)
        if not a.dry_run: log(con, 'archive-plan', None, f'{a.plan}: {a.reason}'); con.commit()
        print('归档套餐', res[0], '模型行', res[1], '批次', res[3]); return
    for o in auto_archive(con, a.dry_run):
        print(f'{o[0]}: 套餐 {o[1]}，模型行 {o[2]}，来源 {o[3]}，批次 {o[4]}')
    if a.dry_run: print('(dry-run，未写入)')

if __name__ == '__main__':
    main()
