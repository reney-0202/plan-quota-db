#!/usr/bin/env python3
"""Fill plan-level fields for mozhenzhen plans from MCP compare_subscription_plans results
(raw/mozhenzhen_mcp_items.json), the official GitHub table notes, saved .md pages and the
saved /plans list-page snapshot. Run after build_db.py."""
import json, os, re, sqlite3, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = PROJECT
RAW = os.path.join(PROJECT, 'raw')
DB = os.path.join(PROJECT, 'db', 'plan_quota.db')
FETCHED = '2026-12-21'

# alignment for mozhenzhen plans that were not in the DB before (names only)
NEW_ALIGN = {
    'cursor-x-plus-cursor': 'cp:cursor-x-plus',
    'cursor-x-premium-cursor': 'cp:cursor-x-premium',
    'cursor-x-super-cursor': 'cp:cursor-x-super',
    'qoder-pro': 'cp:qoder-intl-pro',
    'qoder-pro-plus': 'cp:qoder-intl-pro-plus',
    'qoder-ultra': 'cp:qoder-intl-ultra',
    'subscription-glm-web-lite': 'glm:intl:lite',
    'subscription-glm-web-pro': 'glm:intl:pro',
    'subscription-glm-web-max': 'glm:intl:max',
    'subscription-chatgpt-web-chatgpt-go': 'chatgpt:intl:go',
    'subscription-gemini-web-google-ai-plus': 'google-ai:intl:plus',
    'cucloud-token-plan-personal-lite': 'cp:unicom-cloud-token-plan-lite',
    'cucloud-token-plan-personal-pro': 'cp:unicom-cloud-token-plan-pro',
    'cucloud-token-plan-personal-max': 'cp:unicom-cloud-token-plan-max',
    'cucloud-token-plan-team-lite': 'cp:unicom-cloud-token-plan-lite-2',
    'cucloud-token-plan-team-pro': 'cp:unicom-cloud-token-plan-pro-2',
    'cucloud-token-plan-team-max': 'cp:unicom-cloud-token-plan-max-2',
    'xfyun-token-plan': 'cp:iflytek-token-standard',
    'xfyun-token-plan-cny-600': 'cp:iflytek-token-advanced',
    'xfyun-token-plan-cny-2000': 'cp:iflytek-token-premium',
    'xfyun-coding-plan': 'cp:iflytek-coding-plan-plan-79',
    'xfyun-coding-plan-cny-999': 'cp:iflytek-coding-plan-plan-80',
    'opencode-go-go-teams': 'cp:opencode-go-teams',
    'ecloud-coding-plan-lite': 'cmcc-coding:cn:lite',
    'ecloud-coding-plan-pro-cny-200': 'cmcc-coding:cn:pro',
}

NEW_COLS = [
    ('channel_id', 'TEXT'), ('region', 'TEXT'), ('audience', 'TEXT'),
    ('billing_period', 'TEXT'), ('paused', 'INTEGER'), ('purchase_status', 'TEXT'),
    ('quota_summary', 'TEXT'), ('quota_source', 'TEXT'),
    ('nocache', 'INTEGER'), ('night_discount', 'INTEGER'),
    ('promo_text', 'TEXT'), ('night_rule', 'TEXT'),
    ('supported_models', 'TEXT'), ('model_count', 'INTEGER'),
    ('score', 'REAL'), ('github_listed', 'INTEGER'),
    ('plan_data_origin', 'TEXT'), ('plan_observed_date', 'TEXT'),
    ('missing_plan_fields', 'TEXT'),
]

def github_rows():
    out = {}
    section = None
    for line in open(os.path.join(RAW, 'mozhenzhen_github_coding-plans.md'), encoding='utf-8'):
        if line.startswith('## 1.'): section = 'cn'
        if line.startswith('## 2.'): section = 'intl'
        if not line.startswith('| **'): continue
        cols = [x.strip() for x in line.strip().strip('|').split('|')]
        m = re.search(r'plans/([^)\s]+)\.md', cols[8])
        out[m.group(1)] = {'source': cols[6], 'notes': None if cols[7] == '—' else cols[7], 'section': section}
    return out

def md_pages():
    out = {}
    d = os.path.join(RAW, 'mozhenzhen_plan_md')
    for fn in os.listdir(d):
        slug = fn[len('mzz_plan_'):-3]
        t = open(os.path.join(d, fn), encoding='utf-8').read()
        g = lambda p: (re.search(p, t).group(1).strip() if re.search(p, t) else None)
        out[slug] = {'status': g(r'购买状态：(.*)'), 'official': g(r'官方套餐页：(\S+)'),
                     'models': g(r'支持模型数：(\d+)'), 'audience': g(r'适用形态：(.*)')}
    return out

def list_snapshot():
    out = {}
    for p in json.load(open(os.path.join(RAW, 'mozhenzhen_plans_list_embedded.json'), encoding='utf-8')):
        if p.get('slug'):
            out[p['slug']] = p
    return out

def main():
    import build_db
    items = json.load(open(os.path.join(RAW, 'mozhenzhen_mcp_items.json'), encoding='utf-8'))
    gh = github_rows(); md = md_pages(); snap = list_snapshot()
    con = sqlite3.connect(DB); cur = con.cursor()
    have = {r[1] for r in cur.execute('PRAGMA table_info(plans)')}
    for c, t in NEW_COLS:
        if c not in have:
            cur.execute(f'ALTER TABLE plans ADD COLUMN {c} {t}')

    existing = {r[0] for r in cur.execute("SELECT source_plan_key FROM plans WHERE source='mozhenzhen'")}
    inserted = 0
    for slug, x in items.items():
        pid = 'mozhenzhen:' + slug
        if slug not in existing:
            canon = NEW_ALIGN.get(slug) or build_db.mzz_canonical(slug, x['channel'], x['tier'])
            cur.execute('''INSERT INTO plans(plan_id, source, source_plan_key, canonical_plan, provider, plan_name,
                monthly_price, currency, price_cny, billing_mode, status, source_url, source_updated, fetched_date)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', (
                pid, 'mozhenzhen', slug, canon, x['channel'], x['tier'], x['monthly_price'], x['currency'],
                x['monthly_price_cny'], 'subscription', 'listed', x['url'], '2026-12-21', FETCHED))
            inserted += 1
        # fix earlier alignment: codingplan 移动云 Lite/Pro (¥40/¥200, 按次数) match 模真真 移动云 Lite/Pro, not 轻享版/专业版
        if slug == 'ecloud-coding-plan':
            cur.execute("UPDATE plans SET canonical_plan='mzz:ecloud-coding-plan' WHERE plan_id=?", (pid,))
        if slug == 'ecloud-coding-plan-pro':
            cur.execute("UPDATE plans SET canonical_plan='mzz:ecloud-coding-plan-pro' WHERE plan_id=?", (pid,))

        mm = x.get('matched_model') or {}
        g = gh.get(slug); m = md.get(slug); s = snap.get(slug)
        promo = None
        if mm.get('promo'):
            p = mm['promo']; promo = f"限时{p.get('zhe')}折" + (f"，至 {p['until']}" if p.get('until') else '')
        if g and g['notes'] and 'Promo' in g['notes']:
            promo = (promo + '；' if promo else '') + 'GitHub 表备注：限时价'
        night_rule = None
        if mm.get('night'):
            n = mm['night']; night_rule = f"{n.get('zhe')}折，{n.get('from')}点–{n.get('to')}点"
        official = (m or {}).get('official') or (s or {}).get('url')
        purchase = (m or {}).get('status')
        status = purchase or ('MCP 标记暂停' if x['paused'] else 'listed（MCP paused=false，未给具体购买状态）')
        missing = []
        if not official: missing.append('官方套餐页链接')
        if not purchase: missing.append('具体购买状态（仅有 MCP paused 标记）')
        missing.append('季付/年付/首月价（来源只给月费）')
        conds = x.get('conditions') or []
        origin = 'MCP compare_subscription_plans（官网套餐比价页同一套数据）'
        if g: origin += '；GitHub 公开数据仓 coding-plans.md'
        if m: origin += '；套餐 .md 伴生页'
        if s: origin += '；/plans 列表页快照'
        cur.execute('''UPDATE plans SET
            provider=?, plan_name=?, monthly_price=?, currency=?, price_cny=?,
            domestic=?, team=?, channel_id=?, region=?, audience=?, billing_period=?, billing_mode=?,
            paused=?, purchase_status=?, status=?, quota_summary=?, quota_source=?, limit_text=?,
            conditions=?, nocache=?, night_discount=?, promo_text=?, night_rule=?,
            supported_models=?, model_count=?, score=?, official_url=COALESCE(?, official_url),
            github_listed=?, plan_data_origin=?, plan_observed_date=?, missing_plan_fields=?,
            notes=COALESCE(?, notes), source_url=?, raw_json=?
            WHERE plan_id=?''', (
            x['channel'], x['tier'], x['monthly_price'], x['currency'], x['monthly_price_cny'],
            1 if x['domestic'] else 0, 1 if x['team'] else 0, x['channel_id'],
            '国内直购' if x['domestic'] else '海外渠道',
            '团队/企业席位' if x['team'] else '个人版',
            '月付（来源按“月费/月”标价）', 'subscription',
            1 if x['paused'] else 0, purchase, status,
            x.get('quota_summary'), x.get('quota_source'), x.get('limit_summary'),
            '\n'.join(conds) if conds else None,
            1 if x['nocache'] else 0, 1 if x['night_discount'] else 0, promo, night_rule,
            '、'.join(x.get('models') or []), len(x.get('models') or []), x.get('score'), official,
            1 if g else 0, origin, '2026-12-21', '；'.join(missing),
            g['notes'] if g else None, x['url'], json.dumps(x, ensure_ascii=False), pid))

    # keep quota_model canonical keys in sync with plans
    cur.execute('''UPDATE quota_model SET canonical_plan=(SELECT canonical_plan FROM plans WHERE plans.plan_id=quota_model.plan_id)
                   WHERE source='mozhenzhen' ''')

    cur.execute("DELETE FROM gaps WHERE source='mozhenzhen' AND item LIKE '套餐级%'")
    n_all = cur.execute("SELECT COUNT(*) FROM plans WHERE source='mozhenzhen'").fetchone()[0]
    n_off = cur.execute("SELECT COUNT(*) FROM plans WHERE source='mozhenzhen' AND official_url IS NOT NULL").fetchone()[0]
    n_status = cur.execute("SELECT COUNT(*) FROM plans WHERE source='mozhenzhen' AND purchase_status IS NOT NULL").fetchone()[0]
    n_cond = cur.execute("SELECT COUNT(*) FROM plans WHERE source='mozhenzhen' AND conditions IS NULL").fetchone()[0]
    cur.executemany('INSERT INTO gaps VALUES (?,?,?)', [
        ('mozhenzhen', '套餐级字段来源',
         f'套餐级字段来自 MCP compare_subscription_plans（按渠道关键词分批查询，观察日期 2026-12-21），共 {n_all} 个套餐，与站点地图 plans-wool.xml 的 207 个套餐链接一致。未批量抓取详情页。'),
        ('mozhenzhen', '套餐级仍缺字段',
         f'官方套餐页链接只有 {n_off} 个套餐有（来自已保存的 4 个 .md 页和 /plans 列表页快照中未裁剪的记录）；具体购买状态只有 {n_status} 个套餐有（.md 页“购买状态”），其余只有 MCP 的 paused 标记（全部为 false）；'
         f'季付/年付/首月价：来源只给月费；{n_cond} 个套餐 MCP 未列买前须知（conditions 为空），按来源原样留空。'),
    ])
    cur.execute("UPDATE sources SET data_url=data_url || ' ; MCP user-mozhenzhen compare_subscription_plans（套餐级）' WHERE source='mozhenzhen'")

    cur.executescript('''
    DROP VIEW IF EXISTS v_mozhenzhen_plans;
    CREATE VIEW v_mozhenzhen_plans AS
      SELECT source_plan_key AS slug, provider AS channel, plan_name AS tier, canonical_plan,
             monthly_price, currency, price_cny, billing_period, region, audience, status, paused,
             quota_summary, quota_source, limit_text AS quota_limit, conditions,
             nocache, night_discount, night_rule, promo_text, notes AS github_notes,
             model_count, supported_models, score, github_listed, official_url, source_url,
             plan_observed_date, fetched_date, missing_plan_fields
      FROM plans WHERE source='mozhenzhen'
      ORDER BY team, domestic DESC, provider, monthly_price;
    DROP VIEW IF EXISTS v_plans_all;
    CREATE VIEW v_plans_all AS
      SELECT source, source_plan_key, canonical_plan, provider, plan_name, monthly_price, currency, price_cny,
             billing_period, status, region, audience, team, quota_summary, limit_text, conditions,
             official_url, source_url, source_updated, fetched_date
      FROM plans ORDER BY canonical_plan, source;
    ''')
    con.commit()
    print('inserted new mozhenzhen plans', inserted)
    for r in cur.execute("SELECT COUNT(*), SUM(team), SUM(domestic), SUM(github_listed) FROM plans WHERE source='mozhenzhen'"):
        print('mozhenzhen plans, team, domestic, github_listed', r)
    con.close()

if __name__ == '__main__':
    main()
