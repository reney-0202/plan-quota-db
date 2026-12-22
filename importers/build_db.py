#!/usr/bin/env python3
"""Build the merged plan-quota SQLite database from raw snapshots in ./raw.

Sources
- codingplan.fyi : https://codingplan.fyi/plans.json (+ platforms.json), public JSON, MIT
- modeldial.com  : subscription records bundled in the public page JS of https://modeldial.com/subscriptions
                   plus the server-rendered overview table (for rows not present in the bundle)
- mozhenzhen.com : official public data repo https://github.com/mozhenzhen/ai-pricing-and-free-quota
                   (data/coding-plans.md, CC-BY-4.0) = plan-level, main-model only
                   + 4 plan .md companion pages fetched individually = model-level sample
"""
import json, os, re, sqlite3, sys, datetime
from collections import defaultdict

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = PROJECT
RAW = os.path.join(PROJECT, 'raw')
DB = os.path.join(PROJECT, 'db', 'plan_quota.db')
FETCHED = '2026-12-21'

def num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None

def txt(v):
    if v is None: return None
    if isinstance(v, (dict, list)): return json.dumps(v, ensure_ascii=False)
    return str(v)

# ---------------- model-name normalisation ----------------
MODEL_ALIAS = {
    'k3256k': 'kimik3.256k',
}
def norm_model(name):
    if not name: return None
    s = name.lower().strip()
    s = s.replace('·', ' ').replace('_', '-')
    s = re.sub(r'\s*\(.*?\)\s*', '', s)
    # codingplan slugs write version dots as hyphens: gpt-6-3-astra -> gpt-6.3-astra
    prev = None
    while prev != s:
        prev = s
        s = re.sub(r'(\d)-(\d)', r'\1.\2', s)
    s = re.sub(r'[\s\-]+', '', s)
    if re.match(r'^(opus|sonnet|haiku|fable)\d', s):
        s = 'claude' + s
    if re.match(r'^k\d', s):
        s = 'kimi' + s
    return MODEL_ALIAS.get(s, s)

# ---------------- canonical plan keys ----------------
CP_PREFIX = [  # codingplan slug prefix -> canonical family
    ('volcengine-agent-', 'volcengine-agent:cn:'),
    ('volcengine-coding-', 'volcengine-coding:cn:'),
    ('zhipu-token-', 'glm:cn:'),
    ('zai-new-', 'glm:intl:'),
    ('minimax-mplan-', 'minimax-mplan:cn:'),
    ('kimi-', 'kimi:cn:'),
    ('aliyun-token-personal-', 'bailian-token:cn:'),
    ('mimo-', 'mimo:cn:'),
    ('codex-', 'chatgpt:intl:'),
    ('claude-', 'claude:intl:'),
    ('google-ai-', 'google-ai:intl:'),
]
def cp_canonical(slug, status):
    legacy = status == 'delisted' and False
    table = {
        'codex-pro5': 'chatgpt:intl:pro100', 'codex-pro20': 'chatgpt:intl:pro200', 'codex-pro500': 'chatgpt:intl:pro500',
        'claude-max5': 'claude:intl:max', 'claude-max20': 'claude:intl:ultra',
        'kimi-go-2026': 'kimi:cn:go', 'kimi-plus-2026': 'kimi:cn:plus', 'kimi-pro-2026': 'kimi:cn:pro',
        'kimi-max-2026': 'kimi:cn:max', 'kimi-ultra-2026': 'kimi:cn:ultra',
    }
    if slug in table: return table[slug]
    for pre, fam in CP_PREFIX:
        if slug.startswith(pre):
            tier = slug[len(pre):]
            tier = tier.replace('-', '')
            return fam + tier
    return 'cp:' + slug

MZZ_MAP = {
    'subscription-glm-web-glm-lite': 'glm:cn:lite', 'subscription-glm-web-glm-pro': 'glm:cn:pro', 'subscription-glm-web-glm-max': 'glm:cn:max',
    'kimi-code-plus': 'kimi:cn:plus', 'kimi-code-pro': 'kimi:cn:pro', 'kimi-code-max': 'kimi:cn:max', 'kimi-code-ultra': 'kimi:cn:ultra',
    'minimax-token-plan-cn-go': 'minimax-mplan:cn:go', 'minimax-token-plan-cn-explore': 'minimax-mplan:cn:explore',
    'minimax-token-plan-cn-build': 'minimax-mplan:cn:build', 'minimax-token-plan-cn-scale': 'minimax-mplan:cn:scale',
    'minimax-token-plan-go': 'minimax-mplan:intl:go', 'minimax-token-plan-explore': 'minimax-mplan:intl:explore', 'minimax-token-plan-build': 'minimax-mplan:intl:build',
    'subscription-chatgpt-web-chatgpt-plus': 'chatgpt:intl:plus', 'subscription-chatgpt-web-chatgpt-pro-100': 'chatgpt:intl:pro100',
    'subscription-chatgpt-web-chatgpt-pro-200': 'chatgpt:intl:pro200', 'subscription-chatgpt-web-chatgpt-pro-500': 'chatgpt:intl:pro500',
    'subscription-claude-web-claude-pro': 'claude:intl:pro', 'subscription-claude-web-claude-max': 'claude:intl:max', 'subscription-claude-web-claude-ultra': 'claude:intl:ultra',
    'subscription-gemini-web-google-ai-pro': 'google-ai:intl:pro', 'subscription-gemini-web-google-ai-ultra-5x': 'google-ai:intl:ultra5x',
    'subscription-gemini-web-google-ai-ultra-20x': 'google-ai:intl:ultra20x',
    'aliyun-bailian-lite': 'bailian-token:cn:lite', 'aliyun-bailian-essential': 'bailian-token:cn:essential',
    'aliyun-bailian-standard': 'bailian-token:cn:standard', 'aliyun-bailian-pro': 'bailian-token:cn:pro',
    'volcengine-agent-plan-small': 'volcengine-agent:cn:small', 'volcengine-agent-plan-medium': 'volcengine-agent:cn:medium',
    'volcengine-agent-plan-large': 'volcengine-agent:cn:large', 'volcengine-agent-plan-max': 'volcengine-agent:cn:max',
    'volcengine-coding-plan-lite': 'volcengine-coding:cn:lite', 'volcengine-coding-plan-pro': 'volcengine-coding:cn:pro',
    'xiaomi-mimo-token-plan-lite': 'mimo:cn:lite', 'xiaomi-mimo-token-plan-standard': 'mimo:cn:standard',
    'xiaomi-mimo-token-plan-pro': 'mimo:cn:pro', 'xiaomi-mimo-token-plan-max': 'mimo:cn:max',
    'stepfun-step-plan-plus': 'stepfun:cn:plus', 'stepfun-step-plan-pro': 'stepfun:cn:pro', 'stepfun-step-plan-max': 'stepfun:cn:max',
}
def mzz_canonical(slug, provider, tier):
    if slug in MZZ_MAP: return MZZ_MAP[slug]
    return 'mzz:' + slug

def md_canonical(provider, plan, label):
    p = plan or ''
    lab = label or ''
    hist = None
    def tier_of(words):
        for w in words:
            if re.search(r'\b' + re.escape(w) + r'\b', p, re.I) or w in lab:
                return w.lower().replace(' ', '')
        return None
    if provider == 'openai':
        t = tier_of(['Pro 100', 'Pro 200', 'Pro 500', 'Plus'])
        base = 'chatgpt:intl:' + (t or p.lower())
    elif provider == 'anthropic':
        t = {'Pro': 'pro', 'Max 5x': 'max', 'Max 20x': 'ultra'}.get(p.split(' · ')[0])
        base = 'claude:intl:' + (t or p.lower())
    elif provider == 'glm-cn':
        t = tier_of(['Lite', 'Pro', 'Max']); base = 'glm:cn:' + (t or p.lower())
    elif provider == 'zai':
        t = tier_of(['Lite', 'Pro', 'Max']); base = 'glm:intl:' + (t or p.lower())
    elif provider == 'glm':
        t = tier_of(['Lite', 'Pro', 'Max']); base = 'glm:cn:' + (t or p.lower()) + ':2026-10'
    elif provider == 'google-antigravity':
        t = tier_of(['AI Ultra 20×', 'AI Ultra 5×', 'AI Pro']); base = 'google-ai:intl:' + (t or p.lower()).replace('ai', '')
    elif provider == 'kimi-cn-new':
        t = tier_of(['Plus', 'Pro', 'Max', 'Ultra', 'Go']); base = 'kimi:cn:' + (t or p.lower())
    elif provider == 'kimi-intl-new':
        t = tier_of(['Plus', 'Pro', 'Max', 'Ultra']); base = 'kimi:intl:' + (t or p.lower())
    elif provider in ('kimi', 'kimi-intl-legacy'):
        base = 'md:' + provider + ':' + p.lower()
    elif provider == 'minimax-cn':
        t = tier_of(['Explore', 'Build', 'Scale', 'Go', 'Plus', 'Max', 'Ultra']); base = 'minimax-mplan:cn:' + (t or p.lower())
    elif provider == 'minimax':
        t = tier_of(['Explore', 'Build', 'Go', 'Plus', 'Max', 'Ultra']); base = 'minimax-mplan:intl:' + (t or p.lower())
    elif provider == 'mimo-cn':
        t = tier_of(['Lite', 'Standard', 'Pro', 'Max']); base = 'mimo:cn:' + (t or p.lower())
    elif provider == 'mimo':
        t = tier_of(['Lite', 'Standard', 'Pro', 'Max']); base = 'mimo:intl:' + (t or p.lower())
    elif provider == 'stepfun-cn':
        t = tier_of(['Plus', 'Pro', 'Max']); base = 'stepfun:cn:' + (t or p.lower())
    else:
        base = 'md:' + provider + ':' + p.lower()
    base = base.replace('×', 'x').replace(' ', '')
    # mark older variants so they don't merge with the current plan silently
    variant = None
    if ' · ' in p:
        variant = p.split(' · ', 1)[1]
    if lab and ('旧' in lab or '历史' in lab or '社区样本' in lab):
        variant = variant or lab
    return base, variant

# ---------------- schema ----------------
SCHEMA = '''
CREATE TABLE sources(
  source TEXT PRIMARY KEY, site TEXT, data_url TEXT, license TEXT, fetched_date TEXT,
  source_data_date TEXT, notes TEXT);
CREATE TABLE plans(
  plan_id TEXT PRIMARY KEY,          -- source:source_plan_key
  source TEXT NOT NULL,
  source_plan_key TEXT NOT NULL,
  canonical_plan TEXT,               -- alignment key across sites (names only; numbers are never merged)
  variant TEXT,                      -- older/legacy/probe variant label, if the source marks one
  provider TEXT, plan_name TEXT,
  monthly_price REAL, currency TEXT, price_cny REAL,
  first_month_price REAL, quarterly_price REAL, yearly_price REAL,
  billing_mode TEXT, status TEXT,
  domestic INTEGER, team INTEGER,
  quota_native TEXT,                 -- plan-level native quota (credits/points/requests) as JSON
  limit_text TEXT, notes TEXT, conditions TEXT,
  official_url TEXT, source_url TEXT,
  source_updated TEXT,
  fetched_date TEXT,
  raw_json TEXT);
CREATE TABLE quota_model(
  id INTEGER PRIMARY KEY,
  source TEXT NOT NULL,
  plan_id TEXT NOT NULL REFERENCES plans(plan_id),
  canonical_plan TEXT,
  model_name TEXT, model_key TEXT, model_norm TEXT,
  time_tier TEXT, context_tier TEXT, service_tier TEXT,
  scope TEXT,                        -- model | mixed_models | plan_main_model
  five_hour_tokens REAL, weekly_tokens REAL, monthly_tokens REAL,
  monthly_yi REAL,                   -- 亿 Token / 月 (normalised)
  monthly_yi_low REAL, monthly_yi_high REAL,
  monthly_tokens_high REAL,
  five_hour_m REAL, weekly_m REAL, monthly_m REAL,   -- codingplan native unit: million tokens
  unit_price_cny_per_m REAL,
  api_equiv_usd_month REAL, api_equiv_usd_week REAL, api_equiv_usd_5h REAL,
  equiv_api_value_cny REAL, value_multiple REAL,
  yi_cache0 REAL, yi_cache50 REAL, yi_cache95 REAL, yi_cache99 REAL,  -- 模真真：0%/50%/95%/99% 缓存下的月可用亿 Token
  basis_raw TEXT,                    -- method/src as the source labels it
  basis_class TEXT,                  -- official_quota | official_formula | measured | estimated | third_party | unknown
  confidence TEXT,
  third_party_site TEXT,
  method_note TEXT,
  record_status TEXT,                -- current | historical | archive | displayed ...
  displayed INTEGER,
  source_date TEXT,
  source_url TEXT,
  fetched_date TEXT,
  raw_json TEXT);
CREATE INDEX ix_qm_plan ON quota_model(canonical_plan);
CREATE INDEX ix_qm_model ON quota_model(model_norm);
CREATE INDEX ix_qm_src ON quota_model(source);
CREATE TABLE gaps(source TEXT, item TEXT, detail TEXT);
'''

def main():
    if os.path.exists(DB): os.remove(DB)
    con = sqlite3.connect(DB)
    con.executescript(SCHEMA)
    cur = con.cursor()

    # ================= codingplan.fyi =================
    cp = json.load(open(os.path.join(RAW, 'codingplan_plans.json')))
    plats = {p['slug']: p for p in json.load(open(os.path.join(RAW, 'codingplan_platforms.json')))['platforms']}
    cfg = json.load(open(os.path.join(RAW, 'codingplan_config.json')))
    fx_cp = cfg.get('usdToCnyRate')
    cur.execute('INSERT INTO sources VALUES (?,?,?,?,?,?,?)', (
        'codingplan', 'https://codingplan.fyi', 'https://codingplan.fyi/plans.json ; https://codingplan.fyi/platforms.json',
        'MIT (github.com/wmpeng/codingplan)', FETCHED, 'README 标注更新日期 2026.12.20',
        f'workload={json.dumps(cp.get("workload"))}; usdToCnyRate={fx_cp}; currency 缺省视为 CNY（缺省的都是国内平台）'))
    CP_BASIS = {'calculated': 'official_formula', 'calculatedRequests': 'official_formula', 'officialQuota': 'official_quota',
                'measured': 'measured', 'multiplied': 'estimated', 'unknown': 'unknown'}
    for p in cp['plans']:
        plat = plats.get(p['platformSlug'], {})
        curr = {'$': 'USD', '¥': 'CNY', '₹': 'INR', None: 'CNY'}.get(p.get('currency'), p.get('currency'))
        price = num(p.get('monthlyPrice'))
        price_cny = price if curr == 'CNY' else (price * fx_cp if curr == 'USD' and price is not None and fx_cp else None)
        canon = cp_canonical(p['slug'], p.get('planStatus'))
        variant = 'legacy/delisted' if p.get('planStatus') == 'delisted' else None
        pid = 'codingplan:' + p['slug']
        native = {k: p.get(k) for k in ('quota', 'requestQuota') if p.get(k) is not None}
        cur.execute('''INSERT INTO plans VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', (
            pid, 'codingplan', p['slug'], canon, variant, plat.get('name', p['platformSlug']), p['name'],
            price, curr, price_cny, num(p.get('firstMonthPrice')), num(p.get('quarterlyPrice')), num(p.get('yearlyPrice')),
            p.get('billingMode'), p.get('planStatus'),
            1 if plat.get('supportsDomestic') is True else (0 if plat.get('supportsDomestic') is False else None), None,
            json.dumps(native, ensure_ascii=False) if native else None, None, p.get('note'), txt(p.get('benefits')),
            None, 'https://codingplan.fyi/plans/?platform=' + p['platformSlug'], plat.get('updatedAt'), FETCHED,
            json.dumps(p, ensure_ascii=False)))
        for m in p['planModels']:
            u = m.get('usage') or {}
            mm = num(u.get('monthlyTokenInM'))
            cur.execute('''INSERT INTO quota_model(source,plan_id,canonical_plan,model_name,model_key,model_norm,time_tier,context_tier,service_tier,scope,
                five_hour_m,weekly_m,monthly_m,monthly_yi,five_hour_tokens,weekly_tokens,monthly_tokens,unit_price_cny_per_m,
                basis_raw,basis_class,method_note,record_status,displayed,source_date,source_url,fetched_date,raw_json)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', (
                'codingplan', pid, canon, m.get('modelSlug'), m.get('slug'), norm_model(m.get('modelSlug')),
                m.get('timeTier'), m.get('contextTier'), m.get('serviceTier'), 'model',
                num(u.get('fiveHourTokenInM')), num(u.get('weeklyTokenInM')), mm,
                mm / 100 if mm is not None else None,
                num(u.get('fiveHourTokenInM')) * 1e6 if num(u.get('fiveHourTokenInM')) is not None else None,
                num(u.get('weeklyTokenInM')) * 1e6 if num(u.get('weeklyTokenInM')) is not None else None,
                mm * 1e6 if mm is not None else None,
                num(u.get('unitPriceCnyPerM')),
                m.get('method'), CP_BASIS.get(m.get('method'), m.get('method')),
                ' | '.join(x for x in [m.get('note'), m.get('cacheAdjustmentNote'),
                                       ('非数值: ' + str(u.get('monthlyTokenInM'))) if mm is None and u.get('monthlyTokenInM') is not None else None,
                                       ('模型级原生额度: ' + json.dumps(m.get('quota'), ensure_ascii=False)) if m.get('quota') else None] if x),
                p.get('planStatus'), 1, plat.get('updatedAt'),
                'https://codingplan.fyi/plans/?platform=' + p['platformSlug'], FETCHED, json.dumps(m, ensure_ascii=False)))

    # ================= modeldial.com =================
    md = json.load(open(os.path.join(RAW, 'modeldial_subscription_records.json')))
    cells = json.load(open(os.path.join(RAW, 'modeldial_overview_cells.json')))
    displayed_ids = {c['calc_row']: c for c in cells if c.get('calc_row')}
    cur.execute('INSERT INTO sources VALUES (?,?,?,?,?,?,?)', (
        'modeldial', 'https://modeldial.com', 'https://modeldial.com/subscriptions (页面 JS 内嵌订阅记录 + 服务端渲染表格)',
        '页面声明公开雷达快照 CC BY 4.0；订阅额度数据未单独标注许可', FETCHED, '页面标注 数据更新 2026-12-19',
        'tokens=平均月 Token；weekly_tokens=每周；five_hour_tokens=5 小时；平均月=周额度×52÷12'))
    plan_seen = {}
    def md_basis(r):
        tb = (r.get('token_basis') or '') + ' ' + (r.get('dollar_basis') or '')
        note = (r.get('token_note_zh') or '') + (r.get('sample_note_zh') or '')
        if 'official_formula' in tb or 'official_scenario' in tb: return 'official_formula'
        if 'measured' in tb or 'meter_calibrated' in tb or '实测' in note: return 'measured'
        if 'sample' in tb or 'community' in tb: return 'measured'
        return 'estimated'
    for r in md:
        canon, variant = md_canonical(r['provider'], r['plan'], r.get('plan_label_zh'))
        key = r['provider'] + '|' + r['plan']
        pid = 'modeldial:' + key
        if pid not in plan_seen:
            plan_seen[pid] = True
            status = 'archive' if r.get('archive') else (r.get('record_status') or 'unspecified')
            cur.execute('''INSERT INTO plans VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', (
                pid, 'modeldial', key, canon, variant, r.get('group'), r.get('plan_label_zh') or r['plan'],
                num(r.get('monthly_price')), r.get('currency'),
                (num(r.get('monthly_price')) * 6.7084) if r.get('currency') == 'USD' and num(r.get('monthly_price')) is not None else num(r.get('monthly_price')),
                None, None, None, 'subscription', status, None, 1 if 'team' in r['provider'] else 0,
                None, None, None, None, r.get('source_url'), 'https://modeldial.com/subscriptions',
                r.get('source_date') or r.get('checked_on'), FETCHED, None))
        tok = num(r.get('tokens'))
        scope = 'mixed_models' if r.get('model_zh') == '混合模型' else 'model'
        status = r.get('record_status') or ('archive' if r.get('archive') else 'unspecified')
        cur.execute('''INSERT INTO quota_model(source,plan_id,canonical_plan,model_name,model_key,model_norm,scope,
            five_hour_tokens,weekly_tokens,monthly_tokens,monthly_yi,monthly_tokens_high,
            api_equiv_usd_month,api_equiv_usd_week,api_equiv_usd_5h,basis_raw,basis_class,method_note,record_status,displayed,
            source_date,source_url,fetched_date,raw_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', (
            'modeldial', pid, canon, r.get('model_zh'), r['id'], norm_model(r.get('model_zh')), scope,
            num(r.get('five_hour_tokens')), num(r.get('weekly_tokens')), tok, tok / 1e8 if tok is not None else None,
            num(r.get('tokens_high')),
            num(r.get('monthly_api_equivalent_usd')), num(r.get('weekly_api_equivalent_usd')), num(r.get('five_hour_api_equivalent_usd')),
            f"token_basis={r.get('token_basis')}; dollar_basis={r.get('dollar_basis')}; kind={r.get('kind')}", md_basis(r),
            ' | '.join(x for x in [r.get('token_note_zh'), r.get('dollar_note_zh'), r.get('sample_note_zh')] if x),
            status, 1 if r['id'] in displayed_ids else 0,
            r.get('source_date') or r.get('checked_on'), r.get('usage_source_url') or r.get('token_source_url'), FETCHED,
            json.dumps(r, ensure_ascii=False)))
    # rows displayed on the overview page but absent from the JS bundle ("included-..." rows and cells without a number)
    ids = {r['id'] for r in md}
    GROUP_PROV = {'OpenAI': 'openai', 'Claude': 'anthropic', 'Grok': 'xai', 'GLM': 'glm-cn', 'Kimi': 'kimi-cn-new',
                  'MiMo': 'mimo-cn', 'Step': 'stepfun-cn', 'MiniMax': 'minimax-cn'}
    for c in cells:
        cr = c.get('calc_row')
        if cr and cr in ids: continue
        m = re.search(r'≈\s*([\d,\.]+)\s*亿', c['text'] or '')
        yi = float(m.group(1).replace(',', '')) if m else None
        head = c.get('plan_head') or ''
        pm = re.search(r'\$([\d\.]+)', head)
        price = float(pm.group(1)) if pm else None
        plan_label = re.sub(r'\s*\$[\d\.]+.*$', '', head).replace('推荐', '').strip()
        grp = c.get('group')
        if grp == 'Google':
            prov = 'google-antigravity'
        else:
            prov = GROUP_PROV.get(grp, (grp or '').lower())
            if plan_label.startswith('国际'):
                prov = {'GLM': 'zai', 'MiniMax': 'minimax', 'MiMo': 'mimo', 'Kimi': 'kimi-intl-new'}.get(grp, prov)
        canon, variant = md_canonical(prov, plan_label, plan_label)
        key = prov + '|' + plan_label
        pid = 'modeldial:' + key
        if pid not in plan_seen:
            plan_seen[pid] = True
            cur.execute('INSERT INTO plans VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (
                pid, 'modeldial', key, canon, variant, grp, plan_label, price, 'USD', price * 6.7084 if price else None,
                None, None, None, 'subscription', 'displayed', None, 0, None, None, None, None, None,
                'https://modeldial.com/subscriptions', None, FETCHED, None))
        model = c['model'].replace(' 总览图默认', '')
        cur.execute('INSERT INTO quota_model(source,plan_id,canonical_plan,model_name,model_key,model_norm,scope,monthly_yi,monthly_tokens,'
            'basis_raw,basis_class,method_note,record_status,displayed,source_url,fetched_date,raw_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (
            'modeldial', pid, canon, model, cr, norm_model(model), 'model',
            yi, yi * 1e8 if yi is not None else None, 'overview_table', 'unknown',
            ('取自 /subscriptions 服务端渲染表格；该行不在页面 JS 数据包中' if yi is not None else '总览表显示：' + (c['text'] or '')),
            'displayed' if yi is not None else 'no_sample', 1, 'https://modeldial.com/subscriptions', FETCHED, json.dumps(c, ensure_ascii=False)))

    # ================= mozhenzhen.com =================
    cur.execute('INSERT INTO sources VALUES (?,?,?,?,?,?,?)', (
        'mozhenzhen', 'https://mozhenzhen.com',
        'https://github.com/mozhenzhen/ai-pricing-and-free-quota (data/coding-plans.md) ; https://mozhenzhen.com/plans/{slug}.md',
        'GitHub 数据 CC-BY-4.0（署名模真真）；网站声明禁止未经授权批量抓取', FETCHED, 'GitHub 表更新时间 2026-12-21 05:15 (UTC+8)；.md 页观察日期 2026-12-21',
        'GitHub 表只有每档套餐的主力模型一行（套餐级）；模型级只收录了单独读取的 4 个套餐 .md 页'))
    MZZ_BASIS = [('官方规则', 'official_formula'), ('实测', 'measured'), ('codingplan', 'third_party'), ('realapipricing', 'third_party')]
    for line in open(os.path.join(RAW, 'mozhenzhen_github_coding-plans.md'), encoding='utf-8'):
        if not line.startswith('| **'): continue
        cols = [x.strip() for x in line.strip().strip('|').split('|')]
        prov, _, tier = cols[0].replace('**', '').partition(' · ')
        m = re.search(r'plans/([^)\s]+)\.md', cols[8])
        slug = m.group(1)
        fee = cols[1]
        cny = re.search(r'¥([\d,\.]+)', fee)
        usd = re.search(r'\$([\d,\.]+)', fee)
        price_cny = float(cny.group(1).replace(',', '')) if cny else None
        price = float(usd.group(1).replace(',', '')) if usd else price_cny
        curr = 'USD' if usd else 'CNY'
        qm = re.search(r'([\d\.]+)亿', cols[3])
        yi = float(qm.group(1)) if qm else None
        mm = re.search(r'\((\d+(?:\.\d+)?)M\)', cols[3])
        val = re.search(r'¥([\d,\.]+)', cols[4])
        mult = re.search(r'([\d\.]+)x', cols[5])
        src = cols[6]
        basis = 'unknown'
        for k, v in MZZ_BASIS:
            if k in src: basis = v; break
        conf = re.search(r'·(高|中|低)', src)
        canon = mzz_canonical(slug, prov, tier)
        pid = 'mozhenzhen:' + slug
        cur.execute('''INSERT INTO plans VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', (
            pid, 'mozhenzhen', slug, canon, None, prov, tier, price, curr, price_cny, None, None, None,
            'subscription', 'listed', None, 0, None, None, None if cols[7] == '—' else cols[7], None,
            None, 'https://mozhenzhen.com/plans/' + slug, '2026-12-21', FETCHED, json.dumps(cols, ensure_ascii=False)))
        cur.execute('''INSERT INTO quota_model(source,plan_id,canonical_plan,model_name,model_norm,scope,monthly_yi,monthly_tokens,
            equiv_api_value_cny,value_multiple,basis_raw,basis_class,confidence,third_party_site,method_note,record_status,displayed,
            source_date,source_url,fetched_date,raw_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', (
            'mozhenzhen', pid, canon, cols[2], norm_model(cols[2]), 'plan_main_model', yi,
            float(mm.group(1)) * 1e6 if mm else (yi * 1e8 if yi is not None else None),
            float(val.group(1).replace(',', '')) if val else None, float(mult.group(1)) if mult else None,
            src, basis, conf.group(1) if conf else None,
            'codingplan.fyi' if 'codingplan' in src else ('realapipricing.com' if 'realapipricing' in src else None),
            '官方公开数据仓 coding-plans.md：每档只列主力模型', 'listed', 1, '2026-12-21',
            'https://github.com/mozhenzhen/ai-pricing-and-free-quota/blob/main/data/coding-plans.md', FETCHED,
            json.dumps(cols, ensure_ascii=False)))
    # model-level from the individual .md companion pages
    MDDIR = os.path.join(RAW, 'mozhenzhen_plan_md')
    MD_BASIS = {'实测推算': 'measured', '第三方参考': 'third_party', '官方规则': 'official_formula', '公开资料': 'unknown'}
    for fn in sorted(os.listdir(MDDIR)):
        slug = fn[len('mzz_plan_'):-3]
        t = open(os.path.join(MDDIR, fn), encoding='utf-8').read()
        title = re.search(r'^# (.+?) —', t, re.M).group(1)
        pid = 'mozhenzhen:' + slug
        exists = cur.execute('SELECT canonical_plan FROM plans WHERE plan_id=?', (pid,)).fetchone()
        obs = re.search(r'数据观察日期：([\d\-]+)', t)
        if not exists:
            canon = mzz_canonical(slug, '', '')
            cur.execute('''INSERT INTO plans VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', (
                pid, 'mozhenzhen', slug, canon, None, title, '', None, None, None, None, None, None, 'subscription', 'listed', None, 0,
                None, None, None, None, None, 'https://mozhenzhen.com/plans/' + slug, obs.group(1) if obs else None, FETCHED, None))
            canon_plan = canon
        else:
            canon_plan = exists[0]
        limit = re.search(r'限额规则：(.*)', t)
        if limit:
            cur.execute('UPDATE plans SET limit_text=? WHERE plan_id=?', (limit.group(1).strip(), pid))
        in_table = False
        for line in t.splitlines():
            if line.startswith('| 模型 |'): in_table = True; continue
            if in_table and line.startswith('| ---'): continue
            if in_table and not line.startswith('|'): break
            if in_table:
                cols = [x.strip() for x in line.strip().strip('|').split('|')]
                yi = num(float(cols[1])) if re.match(r'^[\d\.]+$', cols[1]) else None
                up = re.search(r'([\d\.]+)', cols[2])
                src = cols[3]
                cur.execute('''INSERT INTO quota_model(source,plan_id,canonical_plan,model_name,model_norm,scope,monthly_yi,monthly_tokens,
                    unit_price_cny_per_m,basis_raw,basis_class,method_note,record_status,displayed,source_date,source_url,fetched_date,raw_json)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', (
                    'mozhenzhen', pid, canon_plan, cols[0], norm_model(cols[0]), 'model', yi, yi * 1e8 if yi is not None else None,
                    float(up.group(1)) * 100 if up else None, src, MD_BASIS.get(src, 'unknown'),
                    '来自套餐 .md 伴生页；区间值和推算说明只在 HTML 详情页显示' if yi is not None else '该模型无公开额度数字',
                    'listed', 1, obs.group(1) if obs else None, 'https://mozhenzhen.com/plans/' + slug + '.md', FETCHED,
                    json.dumps(cols, ensure_ascii=False)))


    # ---------- cross-site plan alignment (names only) ----------
    ALIGN = {}
    def A(canon, **kw):
        for src, keys in kw.items():
            for k in (keys if isinstance(keys, list) else [keys]):
                ALIGN[(src, k)] = canon
    for t in ['go', 'goat', 'pro']:
        A(f'command-code:intl:{t}', codingplan=f'commandcode-{t}', mozhenzhen=f'command-code-{t}')
    A('command-code:intl:max10', codingplan='commandcode-max10', mozhenzhen='command-code-max-10')
    A('command-code:intl:max20', codingplan='commandcode-max20', mozhenzhen='command-code-max-20')
    for a, b in [('pro', 'pro'), ('pro-2', 'pro-plus'), ('max', 'copilot-max')]:
        pass
    A('github-copilot:intl:pro', codingplan='github-token-plan-pro', mozhenzhen='github-copilot-pro')
    A('github-copilot:intl:pro+', codingplan='github-token-plan-pro-2', mozhenzhen='github-copilot-pro-plus')
    A('github-copilot:intl:max', codingplan='github-token-plan-max', mozhenzhen='github-copilot-copilot-max')
    for t in ['pro', 'max']:
        A(f'ollama:intl:{t}', codingplan=f'ollama-coding-plan-{t}', mozhenzhen=f'ollama-cloud-{t}')
    A('opencode:intl:go', codingplan='opencode-go', mozhenzhen='go')
    A('opencode:intl:goplus', codingplan='opencode-go-plus', mozhenzhen='opencode-go-go-plus')
    A('qoder:cn:pro', codingplan='qoder-cn-pro', mozhenzhen='qoder-cn-pro-pro')
    A('qoder:cn:pro+', codingplan='qoder-cn-pro-plus', mozhenzhen='qoder-cn-advanced-pro-plus')
    A('qoder:cn:ultra', codingplan='qoder-cn-ultra', mozhenzhen='qoder-cn-flagship-ultra')
    for t in ['lite', 'pro', 'pro-plus', 'ultra']:
        A(f'trae:cn:{t.replace("-", "")}', codingplan=f'trae-cn-{t}', mozhenzhen=f'trae-cn-member-{t}')
        A(f'trae:intl:{t.replace("-", "")}', codingplan=f'trae-intl-{t}-2026', mozhenzhen=f'trae-intl-{t}')
    for t in ['standard', 'advanced', 'flagship']:
        A(f'workbuddy:cn:{t}', codingplan=f'workbuddy-{t}', mozhenzhen=f'workbuddy-{t}')
    for a, b in [('lite', 'lite'), ('standard', 'standard'), ('pro', 'pro'), ('max', 'max')]:
        A(f'jdcloud-token:cn:{a}', codingplan=f'jd-cloud-token-{a}', mozhenzhen=f'jdcloud-token-plan-{b}')
    for a, b in [('mini', 'mini-mini'), ('lite', 'lite-lite'), ('basic', 'basic-basic'), ('pro', 'pro-plus'), ('max', 'max-advanced'), ('ultra', 'ultra-ultra')]:
        A(f'youyun:cn:{a}', codingplan=f'youyun-{a}', mozhenzhen=f'compshare-coding-plan-{b}')
    for t in ['lite', 'standard', 'pro', 'max']:
        A(f'huawei-token:cn:{t}', codingplan=f'huawei-cloud-token-plan-{t}', mozhenzhen=f'huawei-token-plan-{t}')
        A(f'tencent-hy:cn:{t}', codingplan=f'tencent-cloud-hy-{t}', mozhenzhen=f'tencent-hy-token-plan-{t}', modeldial=f'tencent-hy|Hy · {t.capitalize()}')
        A(f'tencent-token:cn:{t}', codingplan=f'tencent-cloud-token-plan-{t}', mozhenzhen=f'tencent-token-plan-personal-{t}', modeldial=f'tencent-general-cn|General · {t.capitalize()}')
        A(f'tencent-token:intl:{t}', modeldial=f'tencent-general-intl|General · {t.capitalize()}')
    for a, b in [('3000', '3-000'), ('10000', '10-000'), ('25000', '25-000'), ('50000', '50-000'), ('100000', '100-000')]:
        A(f'ctyun-credits:cn:{a}', codingplan=f'ctyun-token-{a}', mozhenzhen=f'ctyun-coding-token-plan-{b}-credits')
    for t in ['mini', 'lite', 'pro', 'max']:
        A(f'qianfan-token:cn:{t}', codingplan=f'baidu-qianfan-token-plan-{t}', mozhenzhen=f'baidu-qianfan-token-plan-{t}')
    for t in ['mini', 'lite', 'standard', 'pro', 'max']:
        A(f'qianfan-credits:cn:{t}', codingplan=f'baidu-qianfan-credits-plan-{t}', mozhenzhen=f'baidu-qianfan-token-plan-credits-{t}')
    A('cmcc-coding:cn:lite', codingplan='cmcc-cloud-coding-plan-lite', mozhenzhen='ecloud-coding-plan')
    A('cmcc-coding:cn:pro', codingplan='cmcc-cloud-coding-plan-pro', mozhenzhen='ecloud-coding-plan-pro')
    A('bailian-coding:cn:pro', codingplan='aliyun-coding-pro', mozhenzhen='alibaba-coding-plan-cn-pro-pro', modeldial='qwen-cn|Coding Plan Pro')
    A('bailian-coding:cn:lite', codingplan='aliyun-bailian-coding-plan-lite', modeldial='qwen-cn|Coding Plan Lite')
    A('bailian-coding:intl:pro', mozhenzhen='alibaba-coding-plan-pro')
    for t in ['plus', 'pro', 'max']:
        A(f'stepfun-flash:cn:{t}', codingplan=f'stepfun-coding-plan-flash-{t}', modeldial=f'stepfun|Flash {t.capitalize()}')
    A('stepfun-flash:cn:mini', codingplan='stepfun-coding-plan-flash-mini', modeldial='stepfun|Flash Mini')
    for t, n in [('moderato', 'Moderato'), ('allegretto', 'Allegretto'), ('allegro', 'Allegro')]:
        A(f'kimi-legacy:cn:{t}', codingplan=f'kimi-{t}', modeldial=[f'kimi|{n}'])
    A('kimi-legacy:cn:andante', codingplan='kimi-coding-plan-andante', modeldial='kimi|Andante')
    for t in ['plus', 'max', 'ultra']:
        A(f'minimax-tp-legacy:cn:{t}', codingplan=f'minimax-tp-{t}')
    A('google-ai:intl:plus', modeldial=['google|AI Plus', 'google-antigravity|Plus'])
    A('google-ai:intl:pro', modeldial='google|AI Pro')
    A('google-ai:intl:ultra5x', modeldial='google|AI Ultra 5x')
    A('google-ai:intl:ultra20x', modeldial='google|AI Ultra 20x')
    n_aligned = 0
    for (src, key), canon in ALIGN.items():
        c1 = cur.execute('UPDATE plans SET canonical_plan=? WHERE source=? AND source_plan_key=?', (canon, src, key)).rowcount
        cur.execute('UPDATE quota_model SET canonical_plan=? WHERE plan_id=?', (canon, f'{src}:{key}'))
        n_aligned += c1
    print('aligned rows updated', n_aligned, 'of', len(ALIGN), 'mapping entries')
    missing = [(s_, k_) for (s_, k_) in ALIGN if not cur.execute('SELECT 1 FROM plans WHERE source=? AND source_plan_key=?', (s_, k_)).fetchone()]
    if missing: print('mapping keys not found:', missing)

    gaps = [
        ('mozhenzhen', '模型级额度不完整',
         '模真真 robots.txt 与 https://mozhenzhen.com/anti-scraping 声明：未经书面授权，严禁用爬虫/脚本批量访问、抓取、复制、存储本站数据。'
         '因此没有批量抓取 207 个套餐详情页。模型级只收录了单独读取的 4 个套餐 .md 页（aliyun-bailian-standard、kimi-code-pro、minimax-token-plan-cn-explore、subscription-chatgpt-web-chatgpt-plus）。'
         '官方公开数据仓只给每档主力模型一行。/plans 列表页内嵌数据标记为 partial/rows_trimmed，模型列表被截断。'
         'MCP compare_subscription_plans 每次最多 20 条，且只返回匹配的那一个模型的额度。'),
        ('mozhenzhen', '详情页额外字段未入库',
         'HTML 详情页会显示区间（如 MiniMax Explore 的 DeepSeek V4.1 Flash 19–38.1 亿）、推算说明（如“按 Go 实测 3 倍推算”）和第三方可信度；.md 页只给单值和粗口径。'),
        ('modeldial', '套餐覆盖窄',
         'modeldial 订阅额度实测只覆盖 9 组平台（OpenAI/Codex、Claude、Grok、Google Antigravity、GLM、Kimi、MiMo、Step、MiniMax），数据包共 257 条记录（含历史/归档）。'),
        ('modeldial', '5 小时/每周数值',
         '已从 JS 数据包收录 five_hour_tokens 与 weekly_tokens；页面上“五小时/每周”切换是前端行为，未逐一切换核对。'),
        ('codingplan', '部分模型无数',
         'planModels 中 method=unknown 或 monthlyTokenInM 非数值的行已保留，monthly_yi 为空，原值写在 method_note。'),
    ]
    cur.executemany('INSERT INTO gaps VALUES (?,?,?)', gaps)

    con.executescript('''
    CREATE VIEW v_model_quota AS
      SELECT q.source, p.provider, p.plan_name, q.canonical_plan, q.model_name, q.model_norm, q.scope,
             p.monthly_price, p.currency, q.monthly_yi, q.monthly_yi_low, q.monthly_yi_high,
             q.five_hour_tokens, q.weekly_tokens, q.basis_class, q.basis_raw, q.confidence,
             q.record_status, q.displayed, q.source_date, q.source_url, q.fetched_date, q.method_note
      FROM quota_model q JOIN plans p ON p.plan_id=q.plan_id;
    CREATE VIEW v_cross_site AS
      SELECT canonical_plan, model_norm, source, provider, plan_name, model_name, monthly_yi, basis_class, basis_raw, record_status, scope
      FROM v_model_quota
      WHERE canonical_plan IN (SELECT canonical_plan FROM plans GROUP BY canonical_plan HAVING COUNT(DISTINCT source) > 1)
      ORDER BY canonical_plan, model_norm, source;
    ''')
    con.commit()
    for row in cur.execute('SELECT source, COUNT(*) FROM plans GROUP BY source'): print('plans', row)
    for row in cur.execute('SELECT source, scope, COUNT(*) FROM quota_model GROUP BY source, scope'): print('quota', row)
    con.close()

if __name__ == '__main__':
    main()
