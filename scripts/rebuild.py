#!/usr/bin/env python3
"""从 raw/ 重建数据库，然后恢复归档与手工数据，重新应用归档规则，最后生成页面。可重复执行。

步骤：
 1. 保存 db/plan_quota.db 里的维护表（归档、手工套餐、手工模型、手工来源、更新日志）
 2. importers/build_db.py -> importers/enrich_mzz_plans.py -> importers/load_mainstream_models.py
 3. 恢复维护表；把手工来源、手工套餐、手工模型写回当前表
 4. scripts/archive.py 的规则归档（重建后重新导入的旧数据会再次移入归档；已归档过且内容相同的不重复记录）
 5. scripts/build_pages.py 从数据库生成 web/subscription_ui.html、web/archive.html、web/plan_quota.html
 6. scripts/verify.py 校验当前与归档没有混在一起

用法：python3 scripts/rebuild.py [--no-pages]
"""
import json, os, shutil, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pq_common import *
import archive

def run(script):
    print('==>', script)
    subprocess.run([sys.executable, os.path.join(PROJECT, script)], check=True, cwd=PROJECT)

def save_maint():
    if not os.path.exists(DB): return None
    con = connect()
    have = [t for t in MAINT_TABLES if table_exists(con, t)]
    if not have: con.close(); return None
    fd, tmp = tempfile.mkstemp(suffix='.sqlite', dir=os.path.join(PROJECT, 'db')); os.close(fd)
    con.execute('ATTACH ? AS keep', (tmp,))
    for t in have:
        con.execute(f'CREATE TABLE keep.{t} AS SELECT * FROM main.{t}')
    con.commit(); con.execute('DETACH keep'); con.close()
    return tmp

def restore_maint(tmp):
    con = connect(); ensure_maint_tables(con)
    if tmp:
        con.execute('ATTACH ? AS keep', (tmp,))
        for t in MAINT_TABLES:
            if con.execute("SELECT 1 FROM keep.sqlite_master WHERE type='table' AND name=?", (t,)).fetchone():
                cols = columns(con, t)
                con.execute(f"INSERT INTO main.{t}({','.join(cols)}) SELECT {','.join(cols)} FROM keep.{t}")
        con.commit(); con.execute('DETACH keep')
    con.close()
    if tmp: os.remove(tmp)

def apply_manual(con):
    n_src = n_plan = n_row = 0
    for s in con.execute('SELECT * FROM manual_sources').fetchall():
        con.execute('INSERT OR REPLACE INTO sources(source, site, data_url, license, fetched_date, source_data_date, notes) VALUES (?,?,?,?,?,?,?)',
                    (s['source'], s['site'], s['data_url'], s['license'], s['fetched_date'], s['source_data_date'], s['notes']))
        n_src += 1
    pcols = set(columns(con, 'plans'))
    for m in con.execute('SELECT * FROM manual_plans').fetchall():
        vals = {'plan_id': m['plan_id'], 'source': m['source'], 'source_plan_key': m['source_plan_key'],
                'canonical_plan': m['canonical_plan'] or ('manual:' + m['plan_id']), 'provider': m['provider'], 'plan_name': m['plan_name'],
                'monthly_price': m['monthly_price'], 'currency': m['currency'], 'price_cny': m['price_cny'], 'status': m['status'] or 'manual',
                'region': m['region'], 'audience': m['audience'], 'limit_text': m['limit_text'], 'conditions': m['conditions'],
                'official_url': m['official_url'], 'source_url': m['source_url'], 'source_updated': m['source_date'],
                'fetched_date': m['added_at'][:10], 'notes': m['note']}
        vals = {k: v for k, v in vals.items() if k in pcols}
        con.execute(f"INSERT OR REPLACE INTO plans({','.join(vals)}) VALUES ({','.join('?'*len(vals))})", list(vals.values()))
        n_plan += 1
    # 先清掉当前表里已有的手工行，重复执行不会写出重复行
    con.execute("DELETE FROM quota_model WHERE record_status='manual'")
    for m in con.execute('SELECT * FROM manual_quota_model').fetchall():
        if not con.execute('SELECT 1 FROM plans WHERE plan_id=?', (m['plan_id'],)).fetchone():
            print('!! 手工模型行的套餐不存在，跳过：', m['plan_id'], m['model_name']); continue
        canon = m['canonical_plan'] or con.execute('SELECT canonical_plan FROM plans WHERE plan_id=?', (m['plan_id'],)).fetchone()[0]
        mt = m['monthly_tokens']
        con.execute('''INSERT INTO quota_model(source, plan_id, canonical_plan, model_name, model_norm, scope, time_tier, context_tier, service_tier,
            five_hour_tokens, weekly_tokens, monthly_tokens, monthly_yi, api_equiv_usd_month, api_equiv_usd_week, api_equiv_usd_5h, equiv_api_value_cny,
            basis_raw, basis_class, method_note, record_status, displayed, source_date, source_url, fetched_date)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (m['source'], m['plan_id'], canon, m['model_name'], m['model_norm'] or norm_model(m['model_name']), m['scope'] or 'model',
             m['time_tier'], m['context_tier'], m['service_tier'], m['five_hour_tokens'], m['weekly_tokens'], mt,
             mt / 1e8 if mt is not None else None, m['api_equiv_usd_month'], m['api_equiv_usd_week'], m['api_equiv_usd_5h'], m['equiv_api_value_cny'],
             m['basis_raw'], m['basis_class'], ('手工录入' + ('：' + m['note'] if m['note'] else '')), 'manual', 1, m['source_date'], m['source_url'], m['added_at'][:10]))
        n_row += 1
    return n_src, n_plan, n_row

def dedupe_archive(con):
    """重建后旧数据会再次被导入并归档；如果归档表里已有同一套餐/同一行且内容相同，删掉这次重复写入的归档副本。"""
    removed = 0
    # 套餐：按 orig_plan_id + plan_json 去重，保留最早一条
    seen = {}
    for r in con.execute('SELECT archive_row_id, orig_plan_id, plan_json FROM archive_plans ORDER BY archive_row_id').fetchall():
        k = (r['orig_plan_id'], r['plan_json'])
        if k in seen:
            con.execute('DELETE FROM archive_plans WHERE archive_row_id=?', (r['archive_row_id'],)); removed += 1
        else: seen[k] = r['archive_row_id']
    seen = {}
    for r in con.execute('SELECT archive_row_id, source, plan_id, quota_json FROM archive_quota_model ORDER BY archive_row_id').fetchall():
        k = (r['source'], r['plan_id'], r['quota_json'])
        if k in seen:
            con.execute('DELETE FROM archive_quota_model WHERE archive_row_id=?', (r['archive_row_id'],)); removed += 1
        else: seen[k] = r['archive_row_id']
    # 没有任何归档行的批次（全部重复）删掉
    con.execute('''DELETE FROM archive_batches WHERE archive_batch_id NOT IN (SELECT archive_batch_id FROM archive_plans)
                   AND archive_batch_id NOT IN (SELECT archive_batch_id FROM archive_quota_model)''')
    con.execute('''UPDATE archive_batches SET plans_count=(SELECT COUNT(*) FROM archive_plans p WHERE p.archive_batch_id=archive_batches.archive_batch_id),
                   quota_count=(SELECT COUNT(*) FROM archive_quota_model q WHERE q.archive_batch_id=archive_batches.archive_batch_id)''')
    return removed

def main():
    tmp = save_maint()
    for s in ['importers/build_db.py', 'importers/enrich_mzz_plans.py', 'importers/load_mainstream_models.py']:
        run(s)
    restore_maint(tmp)
    con = connect(); ensure_maint_tables(con)
    print('手工数据写回：来源 %d，套餐 %d，模型行 %d' % apply_manual(con))
    import manage
    print('手工模型行替换掉的原来源行', manage.drop_replaced_current(con))
    con.commit()
    for o in archive.auto_archive(con):
        print(f'归档 · {o[0]}: 套餐 {o[1]}，模型行 {o[2]}，批次 {o[4]}')
    print('去掉重复归档副本', dedupe_archive(con))
    log(con, 'rebuild', None, 'raw/ -> db，恢复维护表，应用归档规则'); con.commit(); con.close()
    if '--no-pages' not in sys.argv:
        run('scripts/build_pages.py')
        run('scripts/verify.py')

if __name__ == '__main__':
    main()
