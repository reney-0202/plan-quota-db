# 只为主流套餐补模真真模型级额度。数据来自模真真 MCP compare_subscription_plans 按套餐/模型逐个查询的已保存结果
# （raw/mozhenzhen_mcp/），以及之前单独保存的 MiniMax Explore 详情页内嵌数据。不抓详情页。
# 已有 .md 伴生页的模型行不重复写入；MCP 与 .md 数字不一致时写进 method_note。
import sqlite3, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mainstream import MAIN, SLUG2FAM
from cov_mainstream import load_cov
from build_db import norm_model

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(PROJECT, 'db', 'plan_quota.db')
BASIS = {'official': 'official_formula', 'measured': 'measured', 'third': 'third_party', 'limit_note': 'unknown', None: 'unknown'}
DETAIL = os.path.join(PROJECT, 'raw', 'extra', 'mzz_detail_minimax.flight.txt.plans.json')
MCP_TAG = '模真真 MCP compare_subscription_plans 按模型查询'

def main():
    con = sqlite3.connect(DB); cur = con.cursor()
    cur.execute("DELETE FROM quota_model WHERE source='mozhenzhen' AND method_note LIKE ?", (MCP_TAG + '%',))
    cur.execute("DELETE FROM quota_model WHERE source='mozhenzhen' AND method_note LIKE '来自已保存的模真真详情页内嵌数据%'")
    cur.execute("DELETE FROM gaps WHERE item LIKE '主流套餐模型额度%'")
    if 'mainstream_family' not in [r[1] for r in cur.execute('PRAGMA table_info(plans)')]:
        cur.execute('ALTER TABLE plans ADD COLUMN mainstream_family TEXT')
    cur.execute("UPDATE plans SET mainstream_family=NULL WHERE source='mozhenzhen'")
    for s, f in SLUG2FAM.items():
        cur.execute("UPDATE plans SET mainstream_family=? WHERE plan_id=?", (f, 'mozhenzhen:' + s))
    cov, _ = load_cov()
    added = skipped = 0
    per_plan = {}
    for slug, fam in SLUG2FAM.items():
        pid = 'mozhenzhen:' + slug
        row = cur.execute('SELECT canonical_plan FROM plans WHERE plan_id=?', (pid,)).fetchone()
        canon = row[0]
        existing = {}
        for name, yi in cur.execute("SELECT model_name, monthly_yi FROM quota_model WHERE plan_id=? AND scope='model'", (pid,)):
            existing[norm_model(name)] = yi
        n_add = 0
        for code, m in sorted(cov.get(slug, {}).items()):
            nm = norm_model(m['name'])
            if nm in existing:
                skipped += 1
                if existing[nm] != m['monthly_yi'] and not (existing[nm] is None and m['monthly_yi'] is None):
                    cur.execute("UPDATE quota_model SET method_note=method_note || ? WHERE plan_id=? AND scope='model' AND model_norm=?",
                                (f'；MCP 同模型值为 {m["monthly_yi"]}', pid, nm))
                continue
            yi = m['monthly_yi']
            note = MCP_TAG + f'（model={m["name"]}）'
            if m.get('how'): note += '；推算说明：' + m['how']
            if m.get('night'): note += '；夜间规则：' + json.dumps(m['night'], ensure_ascii=False)
            if m.get('promo'): note += '；活动：' + json.dumps(m['promo'], ensure_ascii=False)
            if yi is None: note += '；该模型无公开额度数字'
            note += '；MCP 不返回区间值和缓存比例分档'
            up = m.get('unit_price_per_yi_cny')
            cur.execute('''INSERT INTO quota_model(source,plan_id,canonical_plan,model_name,model_key,model_norm,scope,monthly_yi,monthly_tokens,
                unit_price_cny_per_m,basis_raw,basis_class,method_note,record_status,displayed,source_date,source_url,fetched_date,raw_json)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', (
                'mozhenzhen', pid, canon, m['name'], code, nm, 'model', yi, yi * 1e8 if yi is not None else None,
                up, m.get('source_label'), BASIS.get(m.get('source'), 'unknown'), note, 'listed', 1, '2026-12-21',
                'https://mozhenzhen.com/plans/' + slug, '2026-12-21', json.dumps(m, ensure_ascii=False)))
            added += 1; n_add += 1
        per_plan[slug] = n_add
    # saved MiniMax Explore detail embedded data: add range and cache-tier values as extra detail on existing rows
    if os.path.exists(DETAIL):
        d = json.load(open(DETAIL))[0]
        for m in d['models']:
            yis = m.get('yis') or [None] * 4
            cur.execute('''UPDATE quota_model SET monthly_yi_low=?, monthly_yi_high=?, yi_cache0=?, yi_cache50=?, yi_cache95=?, yi_cache99=?,
                method_note=method_note || ? WHERE plan_id=? AND scope='model' AND model_norm=?''',
                (m.get('lo'), m.get('hi'), yis[0], yis[1], yis[2], yis[3],
                 '；区间与缓存 0/50/95/99% 分档来自已保存的详情页内嵌数据' + (f'（{m["derived"]}）' if m.get('derived') else ''),
                 'mozhenzhen:' + d['slug'], norm_model(m['name'])))
    # gaps
    cur.execute("INSERT INTO gaps VALUES (?,?,?)", ('mozhenzhen', '主流套餐模型额度',
        '只为主流套餐补了模型级额度，来源是 MCP 按模型逐个查询；其他套餐仍只有主力模型一行。MCP 只给单值，不给区间和缓存分档。'))
    con.commit()
    print('added', added, 'skipped existing md rows', skipped)
    for s, n in per_plan.items(): print(s, n)

if __name__ == '__main__':
    main()
