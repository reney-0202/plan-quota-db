#!/usr/bin/env python3
"""校验：当前数据和归档数据没有混在一起，页面确实由数据库生成。失败时退出码为 1。"""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pq_common import *

OLD_PLAN = ('delisted', 'archive', 'historical')
OLD_ROW = ('historical', 'archive', 'delisted')
fails = []
def check(ok, msg):
    print(('PASS ' if ok else 'FAIL ') + msg)
    if not ok: fails.append(msg)

def embedded(path):
    s = open(path, encoding='utf-8').read()
    m = re.search(r'const D = (__DATA__|\{.*?\}|\[.*?\]);\n', s, re.S)
    return s, m

def main():
    con = connect(); ensure_maint_tables(con)
    q = lambda sql, *a: con.execute(sql, a).fetchone()[0]
    oldp = q(f"SELECT COUNT(*) FROM plans WHERE status IN ({','.join('?'*3)})", *OLD_PLAN)
    oldr = q(f"SELECT COUNT(*) FROM quota_model WHERE record_status IN ({','.join('?'*3)})", *OLD_ROW)
    check(oldp == 0, f'当前表 plans 中旧状态套餐数 = {oldp}')
    check(oldr == 0, f'当前表 quota_model 中旧状态模型行数 = {oldr}')
    orphan = q('SELECT COUNT(*) FROM quota_model q LEFT JOIN plans p USING(plan_id) WHERE p.plan_id IS NULL')
    check(orphan == 0, f'当前模型行里找不到套餐的行数 = {orphan}')
    ap, aq = q('SELECT COUNT(*) FROM archive_plans'), q('SELECT COUNT(*) FROM archive_quota_model')
    check(ap > 0 and aq > 0, f'归档表有记录：归档套餐 {ap}，归档模型行 {aq}')
    miss = q("SELECT COUNT(*) FROM archive_plans WHERE source IS NULL OR archived_at IS NULL OR plan_json IS NULL") + \
           q("SELECT COUNT(*) FROM archive_quota_model WHERE source IS NULL OR archived_at IS NULL OR quota_json IS NULL")
    check(miss == 0, f'归档记录缺来源/归档时间/当时整行的条数 = {miss}')
    nodate = q("SELECT COUNT(*) FROM archive_quota_model WHERE source_date IS NULL AND fetched_date IS NULL")
    print(f'INFO 归档模型行中来源日期和抓取日期都为空的条数 = {nodate}')
    both = q('SELECT COUNT(*) FROM archive_plans a JOIN plans p ON p.plan_id=a.orig_plan_id')
    check(both == 0, f'同一套餐同时出现在当前表和归档表的数量 = {both}')
    dup = q('SELECT COUNT(*) FROM (SELECT orig_plan_id, plan_json FROM archive_plans GROUP BY 1,2 HAVING COUNT(*)>1)') + \
          q('SELECT COUNT(*) FROM (SELECT source, plan_id, quota_json FROM archive_quota_model GROUP BY 1,2,3 HAVING COUNT(*)>1)')
    check(dup == 0, f'归档表中重复的记录组数 = {dup}')
    # 归档当时的数值与整行 JSON 一致
    bad = 0
    for r in con.execute('SELECT monthly_tokens, weekly_tokens, five_hour_tokens, quota_json FROM archive_quota_model'):
        j = json.loads(r[3])
        if (j.get('monthly_tokens'), j.get('weekly_tokens'), j.get('five_hour_tokens')) != (r[0], r[1], r[2]): bad += 1
    check(bad == 0, f'归档模型行数值与归档当时整行不一致的条数 = {bad}')

    web = os.path.join(PROJECT, 'web')
    ui = open(os.path.join(web, 'subscription_ui.html'), encoding='utf-8').read()
    data = json.load(open(os.path.join(web, 'data', 'subscription_ui_data.json'), encoding='utf-8'))
    check(json.dumps(data, ensure_ascii=False).replace('</', '<\\/') in ui, 'subscription_ui.html 内嵌数据 = web/data/subscription_ui_data.json（由数据库导出）')
    srcs = [s for p in data['products'] for t in p['tiers'] for s in t['sources']]
    hist = [s for s in srcs if s.get('historical') or s.get('status') in OLD_PLAN]
    check(len(hist) == 0, f'当前页面里的历史/归档来源数 = {len(hist)}（来源共 {len(srcs)}）')
    cur_ids = set(r[0] for r in con.execute('SELECT plan_id FROM plans'))
    arch_ids = set(r[0] for r in con.execute('SELECT orig_plan_id FROM archive_plans'))
    page_ids = set(s.get('plan_id') for s in srcs if s.get('plan_id'))
    if page_ids:
        check(page_ids <= cur_ids, f'当前页面引用的 plan_id 都在当前表：{len(page_ids)} 个，不在当前表的 {len(page_ids - cur_ids)} 个')
        check(not (page_ids & arch_ids), f'当前页面引用了归档套餐的数量 = {len(page_ids & arch_ids)}')
    else:
        print('INFO 页面来源对象没有 plan_id 字段，改用状态检查')
    tbl = open(os.path.join(web, 'plan_quota.html'), encoding='utf-8').read()
    m = re.search(r'"rows":\s*(\[.*?\])\s*,\s*"gaps"', tbl, re.S)
    if m:
        rows = json.loads(m.group(1))
        old = [r for r in rows if r.get('record_status') in OLD_ROW or r.get('plan_status') in OLD_PLAN]
        check(len(rows) == q('SELECT COUNT(*) FROM quota_model') and not old, f'plan_quota.html 行数 {len(rows)} = 当前模型行 {q("SELECT COUNT(*) FROM quota_model")}，其中旧状态 {len(old)}')
    ar = open(os.path.join(web, 'archive.html'), encoding='utf-8').read()
    m = re.search(r'const D = (\{.*?\});\n', ar, re.S)
    ad = json.loads(m.group(1))
    check(len(ad['plans']) == ap and len(ad['quota']) == aq, f'archive.html 归档套餐 {len(ad["plans"])} / 模型行 {len(ad["quota"])} 与归档表一致')
    print('\n结果：' + ('全部通过' if not fails else f'{len(fails)} 项失败'))
    sys.exit(1 if fails else 0)

if __name__ == '__main__':
    main()
