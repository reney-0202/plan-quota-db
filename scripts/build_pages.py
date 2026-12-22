#!/usr/bin/env python3
"""从 db/plan_quota.db 生成页面。数据库是唯一数据源；页面里内嵌的数据只是数据库的导出，方便直接用浏览器打开。
  web/subscription_ui.html  当前数据：套餐 → 订阅档次 → 来源切换 → 模型 → 五小时/每周/月 + API 等值 + 倍率
  web/archive.html          归档数据：archive_batches / archive_plans / archive_quota_model
  web/plan_quota.html       表格版总览（当前数据 + 套餐级信息）
"""
import json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pq_common import *

def main():
    subprocess.run([sys.executable, os.path.join(PROJECT, 'scripts', 'build_subscription_ui.py')], check=True, cwd=PROJECT)
    subprocess.run([sys.executable, os.path.join(PROJECT, 'scripts', 'make_table_html.py')], check=True, cwd=PROJECT)
    con = connect(); ensure_maint_tables(con)
    batches = [dict(r) for r in con.execute('SELECT * FROM archive_batches ORDER BY archive_batch_id')]
    plans = []
    for r in con.execute('SELECT * FROM archive_plans ORDER BY archive_batch_id, source, provider, plan_name'):
        plans.append(dict(r))
    quota = []
    for r in con.execute('SELECT a.*, p.provider, p.plan_name FROM archive_quota_model a LEFT JOIN archive_plans p ON p.orig_plan_id=a.plan_id AND p.archive_batch_id=a.archive_batch_id ORDER BY a.archive_batch_id, a.source, a.plan_id'):
        d = dict(r)
        j = json.loads(d['quota_json'])
        d['h'], d['w'], d['m'] = j.get('five_hour_tokens'), j.get('weekly_tokens'), j.get('monthly_tokens')
        d['myi'] = j.get('monthly_yi')
        d['api'] = j.get('api_equiv_usd_month') if j.get('api_equiv_usd_month') is not None else j.get('equiv_api_value_cny')
        if d.get('plan_name') is None:
            # 只归档了模型行、套餐仍在当前表
            x = con.execute('SELECT provider, plan_name FROM plans WHERE plan_id=?', (d['plan_id'],)).fetchone()
            if x: d['provider'], d['plan_name'] = x[0], x[1]
        d.pop('quota_json', None)
        quota.append(d)
    for p in plans: p.pop('plan_json', None)
    data = json.dumps({'batches': batches, 'plans': plans, 'quota': quota}, ensure_ascii=False).replace('</', '<\\/')
    fontctl = open(os.path.join(PROJECT, 'web', 'assets', 'fontctl.js'), encoding='utf-8').read()
    for name in ['subscription_ui.html', 'plan_quota.html']:
        fp = os.path.join(PROJECT, 'web', name)
        s_ = open(fp, encoding='utf-8').read()
        if '<!--FONTCTL-->' in s_:
            open(fp, 'w', encoding='utf-8').write(s_.replace('<!--FONTCTL-->', '<script>' + fontctl + '</script>'))
    tpl = open(os.path.join(PROJECT, 'web', 'templates', 'archive.html'), encoding='utf-8').read().replace('<!--FONTCTL-->', '<script>' + fontctl + '</script>')
    open(os.path.join(PROJECT, 'web', 'archive.html'), 'w', encoding='utf-8').write(tpl.replace('__DATA__', data))
    print(f'wrote web/archive.html（批次 {len(batches)}，归档套餐 {len(plans)}，归档模型行 {len(quota)}）')

if __name__ == '__main__':
    main()
