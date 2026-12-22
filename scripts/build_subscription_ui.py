#!/usr/bin/env python3
"""生成类似 modeldial.com/subscriptions 的本地界面 subscription_ui.html。
层级：套餐（产品） -> 订阅档次 -> 来源（可切换） -> 模型 -> 五小时 / 每周 / 月额度 + API 等值 + 倍率。
只用 plan_quota.db 里已有的数据；推算值标明公式；算不出的留空。"""
import sqlite3, json, os, re, collections

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
con = sqlite3.connect(os.path.join(BASE, 'db', 'plan_quota.db')); con.row_factory = sqlite3.Row

USD_CNY = {'codingplan': 6.8, 'modeldial': round(134.168 / 20, 4), 'mozhenzhen': 6.7084}
# 新来源没有登记汇率时不换算，保持原来源币种显示（不借用别站汇率）
class _Rates(dict):
    def __missing__(self, k): return None
USD_CNY = _Rates(USD_CNY)
SRC_NAME = {'codingplan': 'codingplan.fyi', 'modeldial': 'modeldial', 'mozhenzhen': '模真真'}

# ---------- 产品（套餐）分组 ----------
FAM = {
 'chatgpt': 'ChatGPT / Codex', 'claude': 'Claude', 'google-ai': 'Google AI / Antigravity', 'glm': 'GLM（智谱 / Z.ai）',
 'kimi': 'Kimi', 'kimi-legacy': 'Kimi 老套餐', 'minimax-mplan': 'MiniMax M Plan', 'minimax-tp-legacy': 'MiniMax 旧 Token Plan',
 'mimo': '小米 MiMo', 'tencent-token': '腾讯云 Token Plan', 'tencent-hy': '腾讯云 Hy Token Plan', 'trae': 'TRAE',
 'command-code': 'Command Code', 'qianfan-credits': '百度千帆 Token Plan（积分制）', 'qianfan-token': '百度千帆 Token Plan（Token 制）',
 'ctyun-credits': '天翼云 编程Token Plan（积分制）', 'volcengine-agent': '火山方舟 Agent Plan', 'volcengine-coding': '火山方舟 Coding Plan',
 'bailian-token': '阿里云百炼 Token Plan', 'bailian-coding': '阿里云百炼 Coding Plan', 'huawei-token': '华为云 Token Plan',
 'jdcloud-token': '京东云 Token Plan', 'qoder': 'Qoder 国内版', 'workbuddy': 'WorkBuddy 国内版', 'stepfun': '阶跃星辰 Step Plan',
 'stepfun-flash': '阶跃星辰 Flash（modeldial）', 'github-copilot': 'GitHub Copilot', 'opencode': 'OpenCode Go', 'ollama': 'Ollama Cloud',
 'cmcc-coding': '移动云 Coding Plan', 'youyun': '优云智算 Coding Plan',
}
CP_PREFIX = [  # codingplan slug 前缀 -> 产品
 ('cursor', 'Cursor'), ('deepseek-official', 'DeepSeek 按量 API'), ('github', 'GitHub Copilot'), ('minimax-coding-legacy', 'MiniMax Coding Plan（已下架）'),
 ('minimax', 'MiniMax'), ('ollama', 'Ollama Cloud'), ('opencode', 'OpenCode Go'), ('qoder-intl', 'Qoder 国际版'), ('trae-intl', 'TRAE 国际版'),
 ('taotoken-token', '淘Token Token Plan'), ('taotoken', 'TaoToken'), ('workbuddy', 'WorkBuddy 国内版'), ('jd-cloud-token', '京东云 Token Plan'),
 ('jd-cloud', '京东云 Coding Plan（已下架）'), ('gongji', '共绩算力'), ('sensetime', '商汤·日日新'), ('ctyun-glm', '天翼云 旧 GLM 套餐'),
 ('ctyun-token', '天翼云 旧 Token 套餐'), ('moorethreads', '摩尔线程'), ('infrafun', '无问芯穹'), ('zhipu-intl', 'GLM 国际版（已下架）'),
 ('zhipu-coding-legacy', 'GLM（智谱 / Z.ai）'), ('baidu-qianfan-coding-legacy', '百度千帆 Coding Plan（已下架）'), ('unicom-cloud', '联通云 Token Plan'),
 ('chaosuan-token', '超算 Token Plan'), ('chaosuan', '超算'), ('iflytek-token', '讯飞星辰 Token Plan'), ('iflytek', '讯飞星辰 Coding Plan'),
 ('tencent-cloud-coding-legacy', '腾讯云 Coding Plan（已下架）'),
]
MZZ_PROV = {'ChatGPT 官网': 'ChatGPT / Codex', 'Claude 官网': 'Claude', 'Grok 官网': 'Grok', 'MiniMax M Plan（国际）': 'MiniMax M Plan',
            'MiniMax M Plan（中国）': 'MiniMax M Plan', '小米 MiMo Token Plan': '小米 MiMo', 'Gemini 官网（含反重力）': 'Google AI / Antigravity'}
MD_PREFIX = {'qwen-faq': '阿里云百炼 Token Plan', 'qwen': 'Alibaba Cloud Token Plan（国际）', 'anthropic-team': 'Claude 团队版',
             'google': 'Google（旧）', 'xai': 'Grok', 'kimi-intl-legacy': 'Kimi 国际老套餐'}
MZZ_CHANNEL = {'alibaba-token-plan': 'Alibaba Cloud Token Plan（国际）'}

def product_of(p):
    canon = p['canonical_plan'] or ''
    src = p['source']; key = p['source_plan_key'] or ''
    if canon.startswith('cp:'):
        slug = canon[3:]
        if src == 'mozhenzhen' and p['channel_id']:
            ch = p['channel_id']
            names = {'cursor': 'Cursor', 'opencode-go': 'OpenCode Go', 'qoder': 'Qoder 国际版', 'cucloud-token-plan': '联通云 Token Plan',
                     'xfyun-coding-plan': '讯飞星辰 Coding Plan', 'xfyun-token-plan': '讯飞星辰 Token Plan'}
            return names.get(ch, p['provider'])
        for pre, name in CP_PREFIX:
            if slug.startswith(pre): return name
        return p['provider']
    if canon.startswith('mzz:'):
        ch = p['channel_id'] or ''
        if ch in MZZ_CHANNEL: return MZZ_CHANNEL[ch]
        return MZZ_PROV.get(p['provider'], p['provider'])
    if canon.startswith('md:'):
        pre = canon[3:].split(':')[0]
        return MD_PREFIX.get(pre, p['provider'])
    if canon.startswith('manual:'):
        return p['provider'] or p['plan_name']
    fam = canon.split(':')[0]
    return FAM.get(fam, fam)

REGION = {'cn': '国内', 'intl': '国际'}
def region_of(canon):
    parts = (canon or '').split(':')
    if len(parts) >= 3 and parts[1] in REGION and not canon.startswith(('cp:', 'mzz:', 'md:')):
        return REGION[parts[1]]
    return None

plans = [dict(r) for r in con.execute('SELECT * FROM plans')]  # 当前表；旧数据已移到 archive_* 表
quotas = collections.defaultdict(list)
for r in con.execute('SELECT * FROM quota_model'):
    quotas[r['plan_id']].append(dict(r))

cp_native = {}
try:
    for p in json.load(open(os.path.join(BASE, 'raw', 'codingplan_plans.json')))['plans']:
        cp_native[p['slug']] = p.get('quota') or {}
except Exception:
    pass

def f(x):
    return None if x is None else float(x)

def price_usd(p):
    if p['monthly_price'] is None: return None
    if p['currency'] == 'USD': return p['monthly_price']
    if p['currency'] == 'CNY' and USD_CNY[p['source']]: return p['monthly_price'] / USD_CNY[p['source']]
    return None

def price_cny(p):
    if p['price_cny'] is not None: return p['price_cny']
    return None

CP_METHOD = {'calculated': '按官方规则计算', 'calculatedRequests': '按官方规则计算（按请求）', 'measured': '实测',
             'multiplied': '按倍率推算', 'officialQuota': '官方公布额度', 'unknown': '无数据'}

def md_status(rows):
    st = collections.Counter(r['record_status'] for r in rows)
    return st

def tokens_of(q, src):
    h, w, m = f(q['five_hour_tokens']), f(q['weekly_tokens']), f(q['monthly_tokens'])
    if m is None and q['monthly_yi'] is not None: m = q['monthly_yi'] * 1e8
    return h, w, m

stats = collections.Counter()

def build_model_row(q, p):
    src = p['source']
    h, w, m = tokens_of(q, src)
    row = {'model': q['model_name'], 'norm': q['model_norm'], 'src': src, 'scope': q['scope'],
           'time': q['time_tier'], 'ctx': q['context_tier'], 'svc': q['service_tier'],
           'h': h, 'w': w, 'm': m, 'm_derived': None, 'h_derived': None, 'w_derived': None,
           'api_m': None, 'api_w': None, 'api_h': None, 'api_cur': None, 'api_derived': None,
           'basis': q['basis_raw'], 'basis_class': q['basis_class'], 'note': q['method_note'],
           'status': q['record_status'], 'url': q['source_url'], 'date': q['source_date'],
           'lo': q['monthly_yi_low'], 'hi': q['monthly_yi_high'],
           'cache': [q['yi_cache0'], q['yi_cache50'], q['yi_cache95'], q['yi_cache99']] if q['yi_cache0'] is not None else None}
    pusd, pcny = price_usd(p), price_cny(p)
    if src == 'modeldial':
        row['api_m'], row['api_w'], row['api_h'] = f(q['api_equiv_usd_month']), f(q['api_equiv_usd_week']), f(q['api_equiv_usd_5h'])
        row['api_cur'] = 'USD'
        raw = q['basis_raw'] or ''
        tb = re.search(r'token_basis=([^;]*)', raw); db = re.search(r'dollar_basis=([^;]*)', raw)
        row['basis'] = 'modeldial' + (f"：Token {tb.group(1).strip()}" if tb else '') + (f"，美元 {db.group(1).strip()}" if db else '')
        # 月缺失但有周：按 modeldial 口径 平均月 = 周 × 52 ÷ 12
        if m is None and w is not None:
            row['m'] = w * 52 / 12; row['m_derived'] = '推算：平均月 = 周额度 × 52 ÷ 12（modeldial 口径）'; stats['md_month_from_week'] += 1
        if row['api_m'] is None and row['api_w'] is not None and row['m'] is not None:
            row['api_m'] = row['api_w'] * 52 / 12; row['api_derived'] = '推算：月 API 等值 = 周 API 等值 × 52 ÷ 12（modeldial 口径）'; stats['md_api_month_from_week'] += 1
    elif src == 'codingplan':
        row['basis'] = CP_METHOD.get(q['basis_raw'], q['basis_raw'])
        # codingplan 的“综合单价”是 月费 ÷ 月 Token（订阅自身单价），不是 API 按量价，所以不能用来算 API 等值；API 等值留空
        row['api_missing'] = 'codingplan 只给订阅综合单价（月费÷Token），没有 API 按量价'
        # codingplan 月口径按套餐不同（周×4、×2、原生月池等），且缺失的月额度原站标为“未知/未量化”，不补
        if m is None and w is not None: stats['cp_month_missing_left_blank'] += 1
    elif src == 'mozhenzhen':
        row['api_cur'] = 'CNY'
        if q['scope'] == 'plan_main_model':
            row['api_m'] = f(q['equiv_api_value_cny'])
        else:
            up = f(q['unit_price_cny_per_m'])
            if q['method_note'] and q['method_note'].startswith('模真真 MCP'):
                if up is not None and m is not None:
                    row['api_m'] = m / 1e8 * up
                    row['api_derived'] = '推算：API 等值(¥) = 月额度(亿) × 模真真等效按量单价(¥/亿 Token)'; stats['mzz_api'] += 1
            elif up is not None and m is not None:
                # .md 页“等效按量单价（元/百万 Token）”入库时 ×100，即 ¥/亿
                row['api_m'] = m / 1e8 * up
                row['api_derived'] = '推算：API 等值(¥) = 月额度(亿) × 模真真等效按量单价(¥/亿 Token)'; stats['mzz_api'] += 1
        if q['scope'] == 'plan_main_model':
            row['note'] = (row['note'] or '') + '；套餐级：模真真 GitHub 表每档只列主力模型'
    # 倍率与每单位货币 Token
    am = row['api_m']
    row['mult'] = None; row['mult_src'] = None
    if am is not None:
        if row['api_cur'] == 'USD' and pusd: row['mult'] = am / pusd
        elif row['api_cur'] == 'CNY' and pcny: row['mult'] = am / pcny
    if src == 'mozhenzhen' and q['scope'] == 'plan_main_model' and q['value_multiple'] is not None:
        row['mult_src'] = q['value_multiple']
    mm = row['m']
    row['per_usd'] = mm / pusd if (mm is not None and pusd) else None
    row['per_cny'] = mm / pcny if (mm is not None and pcny) else None
    return row

products = collections.OrderedDict()
tier_map = {}
for p in plans:
    prod = product_of(p)
    canon = p['canonical_plan']
    tkey = canon
    if tkey not in tier_map:
        tier_map[tkey] = {'key': tkey, 'product': prod, 'names': {}, 'region': region_of(canon), 'sources': [], 'price_sort': None}
        products.setdefault(prod, []).append(tier_map[tkey])
    tier_map[tkey]['names'].setdefault(p['source'], p['plan_name'])

for p in plans:
    t = tier_map[p['canonical_plan']]
    rows = quotas.get(p['plan_id'], [])
    src = p['source']
    model_rows = [q for q in rows if q['scope'] in ('model', 'mixed_models')]
    main_rows = [q for q in rows if q['scope'] == 'plan_main_model']
    if src == 'mozhenzhen' and model_rows:
        use = model_rows
    else:
        use = model_rows + main_rows
    # modeldial：按记录状态拆成“当前”和“历史/归档”等来源视图
    groups = collections.OrderedDict()
    if src == 'modeldial':
        cur = [q for q in use if q['record_status'] in ('current', 'displayed', 'unspecified', 'no_sample')]
        old = [q for q in use if q['record_status'] in ('historical', 'archive')]
        label_var = (' · ' + p['variant']) if p['variant'] else ''
        if cur: groups['modeldial' + label_var] = (cur, False)
        if old: groups['modeldial' + label_var + '（历史/归档记录）'] = (old, True)
        if not cur and not old: groups['modeldial' + label_var] = ([], False)
    else:
        groups[SRC_NAME.get(src, src)] = (use, False)
    for label, (rs, hist) in groups.items():
        measured = any(q['basis_class'] == 'measured' for q in rs)
        sv = {'source': src, 'label': label, 'plan_id': p['plan_id'], 'plan_name': p['plan_name'], 'variant': p['variant'],
              'price': p['monthly_price'], 'currency': p['currency'], 'price_cny': price_cny(p), 'price_usd': price_usd(p),
              'status': p['status'], 'historical': hist, 'measured': measured, 'provider': p['provider'],
              'limit': p['limit_text'], 'conditions': p['conditions'], 'quota_summary': p.get('quota_summary'),
              'quota_native': p.get('quota_native'), 'url': p['source_url'], 'official_url': p.get('official_url'),
              'audience': p.get('audience'), 'region': p.get('region'), 'rate': USD_CNY[src],
              'rows': [build_model_row(q, p) for q in rs]}
        if src == 'codingplan':
            nq = cp_native.get(p['source_plan_key'])
            if nq: sv['quota_native'] = json.dumps(nq, ensure_ascii=False)
        t['sources'].append(sv)
        pc = price_cny(p)
        if pc is not None and (t['price_sort'] is None or pc < t['price_sort']): t['price_sort'] = pc

# 排序：产品内按价格；来源顺序 modeldial 当前 -> codingplan -> 模真真 -> 历史
SRC_ORDER = collections.defaultdict(lambda: 9, {'modeldial': 0, 'codingplan': 1, 'mozhenzhen': 2})
out_products = []
for prod, tiers in products.items():
    tiers.sort(key=lambda t: (t['price_sort'] is None, t['price_sort'] or 0, t['key']))
    for t in tiers:
        t['sources'].sort(key=lambda s: (s['historical'], SRC_ORDER[s['source']], s['label']))
        cur_measured = [s for s in t['sources'] if s['measured'] and not s['historical']]
        t['multi_measured'] = len(set(s['source'] for s in cur_measured)) > 1
        # 默认显示的来源：优先实测
        pref = [s for s in t['sources'] if not s['historical']]
        meas = [s for s in pref if s['measured']]
        t['default'] = t['sources'].index((meas or pref or t['sources'])[0])
        names = t['names']
        t['name'] = names.get('mozhenzhen') or names.get('codingplan') or names.get('modeldial')
        if not t['region']:
            regs = set(s['region'] for s in t['sources'] if s['region'])
            if len(regs) == 1: t['region'] = regs.pop().replace('海外渠道', '国际').replace('国内直购', '国内')
        if t['region'] and not (t['name'] or '').startswith(t['region']): t['name'] = t['region'] + ' · ' + t['name']
    out_products.append({'name': prod, 'tiers': tiers,
                         'sources': sorted(set(s['source'] for t in tiers for s in t['sources'])),
                         'min_price': min([t['price_sort'] for t in tiers if t['price_sort'] is not None] or [9e9])})
PREF = ['ChatGPT / Codex', 'Claude', 'Google AI / Antigravity', 'Grok', 'Cursor', 'Kimi', 'GLM（智谱 / Z.ai）', 'MiniMax M Plan', '阿里云百炼 Token Plan', '阿里云百炼 Coding Plan', 'GitHub Copilot']
out_products.sort(key=lambda x: (PREF.index(x['name']) if x['name'] in PREF else 99, x['name'].lower()))

nice = {}
for t in tier_map.values():
    for sv in t['sources']:
        for r in sv['rows']:
            n = r['norm']
            if not n: continue
            score = {'mozhenzhen': 0, 'modeldial': 1, 'codingplan': 2}.get(r['src'], 3)
            if n not in nice or score < nice[n][0]: nice[n] = (score, r['model'])
for t in tier_map.values():
    for sv in t['sources']:
        for r in sv['rows']:
            if r['norm'] in nice: r['disp'] = nice[r['norm']][1]

summary = {
 'products': len(out_products), 'tiers': len(tier_map),
 'multi_source_tiers': sum(1 for t in tier_map.values() if len(set(s['source'] for s in t['sources'])) > 1),
 'multi_measured_tiers': sum(1 for t in tier_map.values() if t['multi_measured']),
 'rows': sum(len(s['rows']) for t in tier_map.values() for s in t['sources']),
}
summary.update(stats)
data = {'products': out_products, 'summary': summary, 'usd_cny': USD_CNY}
os.makedirs(os.path.join(BASE, 'web', 'data'), exist_ok=True)
json.dump(data, open(os.path.join(BASE, 'web', 'data', 'subscription_ui_data.json'), 'w'), ensure_ascii=False)
tpl = open(os.path.join(BASE, 'web', 'templates', 'subscription_ui.html'), encoding='utf-8').read()
open(os.path.join(BASE, 'web', 'subscription_ui.html'), 'w', encoding='utf-8').write(
    tpl.replace('__DATA__', json.dumps(data, ensure_ascii=False).replace('</', '<\\/')))
print('wrote web/subscription_ui.html')
print(json.dumps(summary, ensure_ascii=False))
for pr in out_products:
    print(pr['name'], len(pr['tiers']), pr['sources'], '|', ', '.join(t['name'] or t['key'] for t in pr['tiers'])[:150])
