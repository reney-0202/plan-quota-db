#!/usr/bin/env python3
"""自动更新：采集 → 规则筛选/熔断 → 语义 diff → 消失套餐归档保护 → 替换 raw/ 快照 → rebuild → verify。

仅用 Python 3 标准库。数据库 db/plan_quota.db 仍是唯一数据源；本脚本只替换 raw/ 快照，
页面一律由 scripts/rebuild.py 从数据库重新生成，不直接改 HTML。

来源（--sources，逗号分隔，或 all）：
  codingplan         https://codingplan.fyi/plans.json、platforms.json、config.json（公开 JSON，MIT）
  mozhenzhen_github  模真真官方公开数据仓
                     https://raw.githubusercontent.com/mozhenzhen/ai-pricing-and-free-quota/main/data/coding-plans.md（CC-BY-4.0）。
                     只监测这一个 GitHub 文件；绝不访问 mozhenzhen.com 的详情页。
                     38 个主流套餐有新增/变更/消失时，只在报告里标记 mozhenzhen_mainstream_needs_mcp，提示按需用模真真 MCP 单条复核。
  modeldial          https://modeldial.com/subscriptions 页面引用的 JS 数据包（订阅记录）+ 服务端渲染的总览表

用法：
  python3 scripts/auto_update.py --sources all --dry-run
  python3 scripts/auto_update.py --sources codingplan,mozhenzhen_github
  python3 scripts/auto_update.py --sources all --skip-fetch          # 用上次下载到 automation/staging/ 的内容
  python3 scripts/auto_update.py --sources all --webhook-url "$MAKE_CALLBACK_WEBHOOK_URL"

退出码：0 正常（含无变化、dry-run）；1 有来源被拒绝/抓取失败，或 rebuild/verify 失败（此时已回滚，不发布）。
"""
import argparse, datetime, hashlib, json, os, re, shutil, sqlite3, subprocess, sys, time
import urllib.request, urllib.error
from html.parser import HTMLParser
from urllib.parse import urlparse, parse_qs

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(PROJECT, 'raw')
DB = os.path.join(PROJECT, 'db', 'plan_quota.db')
AUTO = os.path.join(PROJECT, 'automation')
STAGING = os.path.join(AUTO, 'staging')
BACKUP_ROOT = os.path.join(PROJECT, 'legacy', 'backups')

UA = 'Mozilla/5.0 (compatible; plan-quota-db-auto-update/1.0)'
TIMEOUT = 40
RETRIES = 3
DROP_LIMIT = 0.40          # 新快照套餐数比旧快照少超过 40% 就熔断，拒绝覆盖
OLD_STATUS = ('delisted', 'archive', 'historical')

SOURCES = {
    'codingplan': {
        'files': {
            'codingplan_plans.json': 'https://codingplan.fyi/plans.json',
            'codingplan_platforms.json': 'https://codingplan.fyi/platforms.json',
            'codingplan_config.json': 'https://codingplan.fyi/config.json',
        },
    },
    'mozhenzhen_github': {
        'files': {
            'mozhenzhen_github_coding-plans.md': 'https://raw.githubusercontent.com/mozhenzhen/ai-pricing-and-free-quota/main/data/coding-plans.md',
        },
        'commits_api': 'https://api.github.com/repos/mozhenzhen/ai-pricing-and-free-quota/commits?path=data/coding-plans.md&per_page=1',
    },
    'modeldial': {
        'page': 'https://modeldial.com/subscriptions',
        'files': {
            'modeldial_subscription_records.json': None,
            'modeldial_overview_cells.json': None,
        },
    },
}
ALL_SOURCES = ['codingplan', 'mozhenzhen_github', 'modeldial']


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc)

def sha256(b):
    return hashlib.sha256(b).hexdigest()

def canon_json(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'))

def semantic_hash(obj):
    return sha256(canon_json(obj).encode('utf-8'))

# ------------------------------------------------------------------ HTTP
def http_get(url, timeout=TIMEOUT, retries=RETRIES, log=None):
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': '*/*'})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:
            last = e
            if log is not None: log.append(f'GET {url} 第 {i+1} 次失败：{e}')
            if i < retries - 1: time.sleep(2 * (i + 1))
    raise RuntimeError(f'GET {url} 失败（重试 {retries} 次）：{last}')

def http_post_json(url, obj, timeout=30):
    data = json.dumps(obj, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(url, data=data, method='POST', headers={'Content-Type': 'application/json', 'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status

# ------------------------------------------------------------------ HTML 解析（modeldial 总览表）
VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'track', 'wbr', 'path', 'circle', 'line'}
INLINE = {'small', 'span', 'a', 'b', 'strong', 'em', 'i', 'code', 'sup', 'sub', 'svg', 'abbr', 'label', 'time'}

class _N:
    def __init__(self, tag, attrs, parent=None):
        self.tag = tag; self.attrs = dict(attrs); self.parent = parent; self.kids = []
    def cls(self): return self.attrs.get('class', '') or ''
    def text(self):
        out = []
        def w(n):
            for k in n.kids:
                if isinstance(k, str): out.append(k)
                else:
                    if k.tag not in INLINE: out.append(' ')
                    if k.tag != 'svg': w(k)
                    if k.tag not in INLINE: out.append(' ')
        w(self)
        return re.sub(r'\s+', ' ', ''.join(out)).strip()
    def find(self, pred, out=None):
        out = [] if out is None else out
        for k in self.kids:
            if isinstance(k, _N):
                if pred(k): out.append(k)
                k.find(pred, out)
        return out

class _P(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True); self.root = _N('#root', []); self.cur = self.root
    def handle_starttag(self, tag, attrs):
        n = _N(tag, attrs, self.cur); self.cur.kids.append(n)
        if tag not in VOID: self.cur = n
    def handle_startendtag(self, tag, attrs):
        self.cur.kids.append(_N(tag, attrs, self.cur))
    def handle_endtag(self, tag):
        n = self.cur
        while n is not self.root and n.tag != tag: n = n.parent
        if n is not self.root: self.cur = n.parent
    def handle_data(self, d): self.cur.kids.append(d)

def parse_html(html):
    p = _P(); p.feed(html); return p.root

def modeldial_overview_cells(html):
    """从 /subscriptions 服务端渲染的分组矩阵表提取总览单元格，字段与 raw/modeldial_overview_cells.json 一致。"""
    root = parse_html(html)
    out, ti = [], 0
    for sec in root.find(lambda n: n.tag == 'section' and '__providerSection' in n.cls()):
        tabs = sec.find(lambda n: n.tag == 'table' and '__matrix' in n.cls())
        if not tabs: continue
        t = tabs[0]
        hdr = sec.find(lambda n: n.tag == 'header' and '__providerHeading' in n.cls())
        group = None
        if hdr:
            hs = [k for k in hdr[0].kids if isinstance(k, _N)]
            group = hs[0].text() if hs else hdr[0].text()
        theads = t.find(lambda n: n.tag == 'thead')
        heads = [th.text() for th in theads[0].find(lambda n: n.tag == 'th')][1:] if theads else []
        tbodies = t.find(lambda n: n.tag == 'tbody')
        for tr in (tbodies[0].find(lambda n: n.tag == 'tr') if tbodies else []):
            row = [k for k in tr.kids if isinstance(k, _N) and k.tag in ('th', 'td')]
            if not row: continue
            model = row[0].text()
            for j, td in enumerate(row[1:]):
                d = {'table': ti, 'group': group, 'plan_head': heads[j] if j < len(heads) else None, 'model': model, 'text': td.text()}
                a = td.find(lambda n: n.tag == 'a' and 'calc_row=' in (n.attrs.get('href') or ''))
                if a:
                    q = parse_qs(urlparse(a[0].attrs['href']).query)
                    if q.get('calc_row'): d['calc_row'] = q['calc_row'][0]
                    if a[0].attrs.get('title'): d['title'] = a[0].attrs['title']
                pill = td.find(lambda n: 'changePill' in n.cls())
                if pill:
                    d['change_kind'] = pill[0].attrs.get('data-kind'); d['change_text'] = pill[0].text()
                    if pill[0].attrs.get('title'): d['change_title'] = pill[0].attrs['title']
                out.append(d)
        ti += 1
    return out

def _js_string(s, pos):
    """读取 s[pos] 处开始的 JS 字符串字面量，返回 (解码后的内容, 结束位置)。"""
    q = s[pos]; i = pos + 1; out = []
    simple = {'n': '\n', 't': '\t', 'r': '\r', 'b': '\b', 'f': '\f', 'v': '\v', '0': '\0'}
    while i < len(s):
        c = s[i]
        if c == '\\':
            n = s[i + 1]
            if n == 'u' and s[i + 2] != '{':
                out.append(chr(int(s[i + 2:i + 6], 16))); i += 6; continue
            if n == 'u':
                j = s.index('}', i); out.append(chr(int(s[i + 3:j], 16))); i = j + 1; continue
            if n == 'x':
                out.append(chr(int(s[i + 2:i + 4], 16))); i += 4; continue
            if n == '\n': i += 2; continue
            out.append(simple.get(n, n)); i += 2; continue
        if c == q: return ''.join(out), i + 1
        out.append(c); i += 1
    raise ValueError('JS 字符串未结束')

def modeldial_records_from_js(js):
    """在页面 JS 数据包里找 JSON.parse('[...]')，返回订阅记录列表（含 monthly_api_equivalent_usd 字段的那个数组）。"""
    for m in re.finditer(r'JSON\.parse\(', js):
        p = m.end()
        if p >= len(js) or js[p] not in "'\"`": continue
        try:
            txt, _ = _js_string(js, p)
            d = json.loads(txt)
        except Exception:
            continue
        if isinstance(d, list) and d and isinstance(d[0], dict) and 'monthly_api_equivalent_usd' in d[0] and 'provider' in d[0]:
            return d
    return None

# ------------------------------------------------------------------ 抓取
def stage_path(name):
    return os.path.join(STAGING, name)

def fetch_source(src, log):
    """下载一个来源，把结果（与 raw/ 同名）写到 automation/staging/。返回附加信息 dict。"""
    os.makedirs(STAGING, exist_ok=True)
    extra = {}
    if src in ('codingplan', 'mozhenzhen_github'):
        for name, url in SOURCES[src]['files'].items():
            b = http_get(url, log=log)
            with open(stage_path(name), 'wb') as f: f.write(b)
        if src == 'mozhenzhen_github':
            try:
                commits = json.loads(http_get(SOURCES[src]['commits_api'], retries=2, log=log))
                if commits:
                    extra['github_commit_sha'] = commits[0]['sha']
                    extra['github_commit_date'] = commits[0]['commit']['committer']['date']
            except Exception as e:
                log.append(f'读取模真真 GitHub commit SHA 失败（不影响更新）：{e}')
    elif src == 'modeldial':
        page_url = SOURCES[src]['page']
        html = http_get(page_url, log=log).decode('utf-8', 'replace')
        cells = modeldial_overview_cells(html)
        records, chunk_used, srcs = None, None, []
        for m in re.finditer(r'(?:src|href)="(/_next/static/chunks/[^"?]+\.js)', html):
            if m.group(1) not in srcs: srcs.append(m.group(1))
        u = urlparse(page_url); base = u.scheme + '://' + u.netloc
        for c in srcs:
            try:
                js = http_get(base + c, retries=2, log=log).decode('utf-8', 'replace')
            except Exception:
                continue
            if 'monthly_api_equivalent_usd' not in js: continue
            records = modeldial_records_from_js(js)
            if records: chunk_used = c; break
        if records is None:
            records = modeldial_records_from_js(html)
        if records is None:
            raise RuntimeError('modeldial 页面 JS 数据包里找不到订阅记录（页面结构可能已改版）')
        extra['records_chunk'] = chunk_used
        with open(stage_path('modeldial_subscription_records.json'), 'w', encoding='utf-8') as f:
            json.dump(records, f, ensure_ascii=False, indent=1)
        with open(stage_path('modeldial_overview_cells.json'), 'w', encoding='utf-8') as f:
            json.dump(cells, f, ensure_ascii=False, indent=1)
        with open(stage_path('modeldial_subscriptions.html'), 'w', encoding='utf-8') as f:
            f.write(html)
    return extra

# ------------------------------------------------------------------ 解析成“套餐视图”（只用于校验和 diff，不写库）
def load_raw(dirpath, name):
    with open(os.path.join(dirpath, name), 'rb') as f: return f.read()

def md_norm_ws(s):
    return re.sub(r'\s+', '', s or '')

def view_codingplan(dirpath, warn):
    plans_doc = json.loads(load_raw(dirpath, 'codingplan_plans.json'))
    plats_doc = json.loads(load_raw(dirpath, 'codingplan_platforms.json'))
    cfg = json.loads(load_raw(dirpath, 'codingplan_config.json'))
    if not isinstance(plans_doc, dict) or not isinstance(plans_doc.get('plans'), list):
        raise ValueError('codingplan_plans.json 缺少 plans 数组')
    if not isinstance(plats_doc, dict) or not isinstance(plats_doc.get('platforms'), list):
        raise ValueError('codingplan_platforms.json 缺少 platforms 数组')
    if not isinstance(cfg, dict):
        raise ValueError('codingplan_config.json 不是对象')
    plats = {p.get('slug'): p for p in plats_doc['platforms'] if isinstance(p, dict)}
    view, invalid, seen = {}, 0, set()
    for p in plans_doc['plans']:
        if not isinstance(p, dict) or not p.get('slug') or not p.get('name') or not p.get('platformSlug') or not p.get('planStatus'):
            invalid += 1; continue
        if p['slug'] in seen:
            invalid += 1; warn.append(f"codingplan 重复 slug：{p['slug']}"); continue
        seen.add(p['slug'])
        models = {}
        for m in p.get('planModels') or []:
            u = m.get('usage') or {}
            k = '|'.join(str(m.get(x) or '') for x in ('modelSlug', 'timeTier', 'contextTier', 'serviceTier'))
            models[k] = [u.get('fiveHourTokenInM'), u.get('weeklyTokenInM'), u.get('monthlyTokenInM')]
        view['codingplan:' + p['slug']] = {
            'provider': (plats.get(p['platformSlug']) or {}).get('name') or p['platformSlug'],
            'plan_name': p['name'], 'price': p.get('monthlyPrice'), 'currency': p.get('currency'),
            'status': p.get('planStatus'), 'models': models, 'raw': p,
        }
    if invalid: warn.append(f'codingplan 过滤掉无效/重复套餐 {invalid} 条')
    sem = {'plans': sorted([p for p in plans_doc['plans'] if isinstance(p, dict)], key=lambda x: str(x.get('slug'))),
           'platforms': sorted([p for p in plats_doc['platforms'] if isinstance(p, dict)], key=lambda x: str(x.get('slug'))),
           'usdToCnyRate': cfg.get('usdToCnyRate'), 'workload': plans_doc.get('workload')}
    return view, sem, invalid

def parse_mzz_md(text):
    rows = {}
    for line in text.splitlines():
        if not line.startswith('| **'): continue
        cols = [x.strip() for x in line.strip().strip('|').split('|')]
        if len(cols) < 9: continue
        m = re.search(r'plans/([^)\s]+)\.md', cols[8])
        if not m: continue
        prov, _, tier = cols[0].replace('**', '').partition(' · ')
        rows[m.group(1)] = {'provider': prov.strip(), 'plan_name': tier.strip(), 'fee': cols[1], 'cols': cols, 'line': line.strip()}
    upd = re.search(r'更新时间\*\*:\s*`([^`]+)`', text)
    return rows, (upd.group(1) if upd else None)

def view_mozhenzhen(dirpath, warn):
    text = load_raw(dirpath, 'mozhenzhen_github_coding-plans.md').decode('utf-8')
    rows, upd = parse_mzz_md(text)
    view = {}
    for slug, r in rows.items():
        view['mozhenzhen:' + slug] = {'provider': r['provider'], 'plan_name': r['plan_name'], 'price': r['fee'], 'currency': None,
                                      'status': 'listed', 'models': {'main': r['cols'][2:6]}, 'raw': r['line']}
    bad = sum(1 for l in text.splitlines() if l.startswith('| **')) - len(rows)
    if bad > 0: warn.append(f'模真真 GitHub 表有 {bad} 行无法解析出套餐 slug，已忽略')
    return view, {'rows': {k: v['line'] for k, v in rows.items()}}, bad, {'source_updated': upd}

GROUP_PROV = {'OpenAI': 'openai', 'Claude': 'anthropic', 'Grok': 'xai', 'GLM': 'glm-cn', 'Kimi': 'kimi-cn-new',
              'MiMo': 'mimo-cn', 'Step': 'stepfun-cn', 'MiniMax': 'minimax-cn'}

def md_overview_only_key(c):
    """与 importers/build_db.py 中总览表补行的 provider|plan 规则一致。"""
    head = c.get('plan_head') or ''
    plan_label = re.sub(r'\s*\$[\d\.]+.*$', '', head).replace('推荐', '').strip()
    grp = c.get('group')
    if grp == 'Google':
        prov = 'google-antigravity'
    else:
        prov = GROUP_PROV.get(grp, (grp or '').lower())
        if plan_label.startswith('国际'):
            prov = {'GLM': 'zai', 'MiniMax': 'minimax', 'MiMo': 'mimo', 'Kimi': 'kimi-intl-new'}.get(grp, prov)
    return prov + '|' + plan_label

def view_modeldial(dirpath, warn):
    recs = json.loads(load_raw(dirpath, 'modeldial_subscription_records.json'))
    cells = json.loads(load_raw(dirpath, 'modeldial_overview_cells.json'))
    if not isinstance(recs, list) or not isinstance(cells, list):
        raise ValueError('modeldial 快照不是数组')
    view, invalid, ids = {}, 0, set()
    id2key = {}
    for r in recs:
        if not isinstance(r, dict) or not r.get('id') or not r.get('provider') or not r.get('plan'):
            invalid += 1; continue
        ids.add(r['id'])
        key = r['provider'] + '|' + r['plan']
        id2key[r['id']] = key
        pid = 'modeldial:' + key
        status = 'archive' if r.get('archive') else (r.get('record_status') or 'unspecified')
        v = view.setdefault(pid, {'provider': r.get('group') or r['provider'], 'plan_name': r.get('plan_label_zh') or r['plan'],
                                  'price': r.get('monthly_price'), 'currency': r.get('currency'), 'status': status, 'models': {}})
        v['models'][str(r.get('model_zh')) + '|' + r['id']] = [r.get('five_hour_tokens'), r.get('weekly_tokens'), r.get('tokens'),
                                                               r.get('monthly_api_equivalent_usd'), status]
    for c in cells:
        if not isinstance(c, dict) or not c.get('plan_head'):
            invalid += 1; continue
        cr = c.get('calc_row')
        if cr and cr in ids:
            pid = 'modeldial:' + id2key[cr]
        else:
            pid = 'modeldial:' + md_overview_only_key(c)
            view.setdefault(pid, {'provider': c.get('group'), 'plan_name': c.get('plan_head'), 'price': None, 'currency': 'USD',
                                  'status': 'displayed', 'models': {}})
        if pid in view:
            view[pid]['models']['overview|' + str(c.get('model'))] = [md_norm_ws(c.get('text'))]
    if invalid: warn.append(f'modeldial 过滤掉无效记录 {invalid} 条')
    sem = {'records': sorted([r for r in recs if isinstance(r, dict)], key=lambda x: str(x.get('id'))),
           'cells': sorted([{k: (md_norm_ws(v) if k in ('text', 'plan_head', 'model') else v) for k, v in c.items()}
                            for c in cells if isinstance(c, dict)], key=canon_json)}
    return view, sem, invalid

def load_view(src, dirpath, warn):
    if src == 'codingplan':
        v, sem, bad = view_codingplan(dirpath, warn); return v, sem, bad, {}
    if src == 'mozhenzhen_github':
        return view_mozhenzhen(dirpath, warn)
    v, sem, bad = view_modeldial(dirpath, warn); return v, sem, bad, {}

# ------------------------------------------------------------------ diff
def is_old(status):
    return (status or '') in OLD_STATUS

def diff_views(old, new):
    added = sorted(k for k in new if k not in old)
    removed = sorted(k for k in old if k not in new)
    price, quota, status = [], [], []
    for k in sorted(set(old) & set(new)):
        o, n = old[k], new[k]
        if (o['price'], o['currency']) != (n['price'], n['currency']):
            price.append({'plan_id': k, 'plan_name': n['plan_name'], 'old': o['price'], 'new': n['price'],
                          'old_currency': o['currency'], 'new_currency': n['currency']})
        if o['status'] != n['status']:
            status.append({'plan_id': k, 'plan_name': n['plan_name'], 'old': o['status'], 'new': n['status']})
        om, nm = o['models'], n['models']
        ma = sorted(set(nm) - set(om)); mr = sorted(set(om) - set(nm))
        mc = sorted(m for m in set(om) & set(nm) if om[m] != nm[m])
        if ma or mr or mc:
            quota.append({'plan_id': k, 'plan_name': n['plan_name'], 'models_added': ma[:50], 'models_removed': mr[:50],
                          'models_changed': [{'model': m, 'old': om[m], 'new': nm[m]} for m in mc[:50]],
                          'counts': {'added': len(ma), 'removed': len(mr), 'changed': len(mc)}})
    return {'added': [{'plan_id': k, 'plan_name': new[k]['plan_name'], 'status': new[k]['status']} for k in added],
            'removed': [{'plan_id': k, 'plan_name': old[k]['plan_name'], 'status': old[k]['status']} for k in removed],
            'price_changes': price, 'quota_changes': quota, 'status_changes': status}

def mainstream_slugs():
    sys.path.insert(0, os.path.join(PROJECT, 'importers'))
    import mainstream
    return [s for ss in mainstream.MAIN.values() for s in ss]

def mainstream_review(old_view, new_view):
    out = []
    for slug in mainstream_slugs():
        k = 'mozhenzhen:' + slug
        o, n = old_view.get(k), new_view.get(k)
        if o is None and n is None: continue
        if o is None: out.append({'slug': slug, 'change': 'added', 'new': n['raw']}); continue
        if n is None: out.append({'slug': slug, 'change': 'removed', 'old': o['raw']}); continue
        if o['raw'] != n['raw']:
            out.append({'slug': slug, 'change': 'changed', 'old': o['raw'], 'new': n['raw']})
    return out

# ------------------------------------------------------------------ 数据库辅助
def db_current_plans():
    con = sqlite3.connect(DB)
    rows = con.execute('SELECT plan_id, source, status FROM plans').fetchall()
    con.close()
    return {r[0]: (r[1], r[2]) for r in rows}

def db_counts():
    con = sqlite3.connect(DB)
    q = lambda s: con.execute(s).fetchone()[0]
    out = {'plans': q('SELECT COUNT(*) FROM plans'), 'quota_model': q('SELECT COUNT(*) FROM quota_model'),
           'archive_plans': q('SELECT COUNT(*) FROM archive_plans'), 'archive_quota_model': q('SELECT COUNT(*) FROM archive_quota_model')}
    con.close()
    return out

def run_script(args, label):
    p = subprocess.run([sys.executable] + args, cwd=PROJECT, capture_output=True, text=True)
    return {'step': label, 'command': 'python3 ' + ' '.join(args), 'returncode': p.returncode, 'stdout_tail': p.stdout[-3000:], 'stderr_tail': p.stderr[-3000:]}

def disappeared_current(old_view, new_view, current):
    """旧快照里有、新快照里没有、且目前仍在当前表（没有标旧状态）的 plan_id。
    只比较该来源自己的新旧快照：模真真另有 MCP 补充的套餐不在 GitHub 表里，不会被误判为消失。"""
    return [k for k in sorted(set(old_view) - set(new_view)) if k in current and not is_old(current[k][1])]

def snapshot_project(dst):
    for sub in ('raw', 'db', 'web'):
        shutil.copytree(os.path.join(PROJECT, sub), os.path.join(dst, sub))

def restore_project(src):
    for sub in ('raw', 'db', 'web'):
        shutil.rmtree(os.path.join(PROJECT, sub))
        shutil.copytree(os.path.join(src, sub), os.path.join(PROJECT, sub))

# ------------------------------------------------------------------ 主流程
def main():
    ap = argparse.ArgumentParser(description='自动采集、筛选、归档保护并更新套餐额度库')
    ap.add_argument('--sources', default='all', help='逗号分隔：codingplan,mozhenzhen_github,modeldial 或 all')
    ap.add_argument('--dry-run', action='store_true', help='只拉取、校验、算 diff、写报告，不改 raw/ 和数据库')
    ap.add_argument('--skip-fetch', action='store_true', help='不联网，使用 automation/staging/ 里上次下载的内容')
    ap.add_argument('--report-json', default=os.path.join('automation', 'last_run_report.json'))
    ap.add_argument('--webhook-url', default=None, help='可选：运行结束后把报告 POST 到这个地址（Make Webhook）')
    ap.add_argument('--trigger', default=os.environ.get('AUTO_UPDATE_TRIGGER', 'local'), help='触发来源标记，写进报告')
    a = ap.parse_args()

    srcs = ALL_SOURCES if a.sources.strip() in ('', 'all') else [s.strip() for s in a.sources.split(',') if s.strip()]
    bad = [s for s in srcs if s not in SOURCES]
    if bad: sys.exit('未知来源：' + ','.join(bad))

    started = utc_now()
    report = {
        'started_at_utc': started.strftime('%Y-%m-%dT%H:%M:%SZ'), 'trigger': a.trigger, 'sources': srcs,
        'dry_run': a.dry_run, 'skip_fetch': a.skip_fetch, 'ok': True, 'changed': False, 'applied': False,
        'verify_passed': None, 'rolled_back': False, 'backup_dir': None,
        'per_source': {}, 'summary': {'added': [], 'removed': [], 'delisted': [], 'price_changes': [], 'quota_changes': [],
                                      'status_changes': [], 'disappeared_current_plans': [], 'archived_disappeared': [],
                                      'archived_count': 0},
        'mozhenzhen_mainstream_needs_mcp': False, 'mozhenzhen_mainstream_review': [],
        'db_before': db_counts(), 'db_after': None, 'steps': [], 'warnings': [], 'errors': [],
    }
    warn, errs = report['warnings'], report['errors']
    staged_ok, views = [], {}

    for src in srcs:
        info = {'fetched': False, 'accepted': False, 'changed': False, 'semantic_changed': False}
        report['per_source'][src] = info
        files = list(SOURCES[src]['files'])
        try:
            if a.skip_fetch:
                miss = [f for f in files if not os.path.exists(stage_path(f))]
                if miss: raise RuntimeError('--skip-fetch 但 automation/staging/ 缺少：' + ','.join(miss))
            else:
                info.update(fetch_source(src, warn))
            info['fetched'] = True
            for f in files:
                if os.path.getsize(stage_path(f)) == 0: raise ValueError(f'{f} 为空')
            new_view, new_sem, invalid, extra = load_view(src, STAGING, warn)
            old_view, old_sem, _, old_extra = load_view(src, RAW, [])
            info.update(extra)
            if src == 'mozhenzhen_github': info['old_source_updated'] = old_extra.get('source_updated')
        except Exception as e:
            info['error'] = str(e); errs.append(f'{src}: {e}'); report['ok'] = False
            continue
        info['files'] = {}
        raw_changed = False
        for f in files:
            new_b = load_raw(STAGING, f); old_b = load_raw(RAW, f) if os.path.exists(os.path.join(RAW, f)) else b''
            same = sha256(new_b) == sha256(old_b)
            raw_changed |= not same
            info['files'][f] = {'old_sha256': sha256(old_b), 'new_sha256': sha256(new_b), 'sha256_changed': not same,
                                'old_bytes': len(old_b), 'new_bytes': len(new_b)}
        info['sha256_changed'] = raw_changed
        info['old_semantic_sha256'] = semantic_hash(old_sem)
        info['new_semantic_sha256'] = semantic_hash(new_sem)
        info['semantic_changed'] = info['old_semantic_sha256'] != info['new_semantic_sha256']
        info['old_plan_count'] = len(old_view); info['new_plan_count'] = len(new_view)
        info['invalid_rows_filtered'] = invalid
        if not new_view:
            info['rejected'] = '新数据里没有解析出任何套餐'; errs.append(f'{src}: 新数据为空，拒绝覆盖'); report['ok'] = False; continue
        if old_view and (len(old_view) - len(new_view)) / len(old_view) > DROP_LIMIT:
            info['rejected'] = f'套餐数从 {len(old_view)} 骤降到 {len(new_view)}，超过 {int(DROP_LIMIT * 100)}%，疑似目标站改版或报错，拒绝覆盖'
            errs.append(f"{src}: {info['rejected']}"); report['ok'] = False; continue
        miss_fields = [k for k, v in new_view.items() if not v.get('provider') or not v.get('plan_name') or v.get('status') in (None, '')]
        if len(miss_fields) > max(3, 0.1 * len(new_view)):
            info['rejected'] = f'{len(miss_fields)} 个套餐缺 provider/plan_name/status'; errs.append(f"{src}: {info['rejected']}"); report['ok'] = False; continue
        if miss_fields: warn.append(f'{src}: {len(miss_fields)} 个套餐缺 provider/plan_name/status：{miss_fields[:10]}')
        info['accepted'] = True
        info['diff'] = diff_views(old_view, new_view)
        views[src] = (old_view, new_view)
        if raw_changed and not info['semantic_changed']:
            info['note'] = '文件有变化，但套餐/价格/额度/状态没有语义变化（时间戳、排序或格式噪音），不更新'
        # 语义有变化才更新；文件字节变化但语义相同视为噪音
        if info['semantic_changed']:
            info['changed'] = True
            staged_ok.append(src)
            if src == 'mozhenzhen_github':
                rv = mainstream_review(old_view, new_view)
                report['mozhenzhen_mainstream_review'] = rv
                report['mozhenzhen_mainstream_needs_mcp'] = bool(rv)

    S = report['summary']
    current = db_current_plans()
    for src in staged_ok:
        d = report['per_source'][src]['diff']
        S['added'] += [dict(x, source=src) for x in d['added']]
        S['removed'] += [dict(x, source=src) for x in d['removed']]
        S['price_changes'] += [dict(x, source=src) for x in d['price_changes']]
        S['quota_changes'] += [dict(x, source=src) for x in d['quota_changes']]
        S['status_changes'] += [dict(x, source=src) for x in d['status_changes']]
        S['delisted'] += [x['plan_id'] for x in d['status_changes'] if is_old(x['new']) and not is_old(x['old'])]
        old_view, new_view = views[src]
        S['disappeared_current_plans'] += [{'plan_id': k, 'source': src} for k in disappeared_current(old_view, new_view, current)]
    report['changed'] = bool(staged_ok)

    if staged_ok and not a.dry_run:
        ts = started.strftime('%Y%m%dT%H%M%SZ')
        bdir = os.path.join(BACKUP_ROOT, ts)
        n = 1
        while os.path.exists(bdir):
            bdir = os.path.join(BACKUP_ROOT, f'{ts}_{n}'); n += 1
        os.makedirs(bdir)
        report['backup_dir'] = os.path.relpath(bdir, PROJECT)
        snap = os.path.join(bdir, 'project_snapshot')
        snapshot_project(snap)
        ok = True
        for g in S['disappeared_current_plans']:
            r = run_script(['scripts/archive.py', '--plan', g['plan_id'], '--reason', '自动更新：新快照中不再出现'], 'archive ' + g['plan_id'])
            report['steps'].append(r)
            if r['returncode'] != 0:
                ok = False; errs.append(f"归档消失套餐失败：{g['plan_id']}"); break
            S['archived_disappeared'].append(g['plan_id'])
        if ok:
            for src in staged_ok:
                for f in SOURCES[src]['files']:
                    shutil.copy2(stage_path(f), os.path.join(RAW, f))
                if src == 'mozhenzhen_github' and os.path.exists(os.path.join(RAW, 'mozhenzhen_github_coding-plans_latest.md')):
                    shutil.copy2(stage_path('mozhenzhen_github_coding-plans.md'), os.path.join(RAW, 'mozhenzhen_github_coding-plans_latest.md'))
        if ok:
            r = run_script(['scripts/rebuild.py'], 'rebuild'); report['steps'].append(r)
            if r['returncode'] != 0: ok = False; errs.append('scripts/rebuild.py 失败')
        r = run_script(['scripts/verify.py'], 'verify'); report['steps'].append(r)
        verify_ok = ok and r['returncode'] == 0
        report['verify_passed'] = verify_ok
        if not verify_ok:
            restore_project(snap)
            report['rolled_back'] = True; report['ok'] = False
            S['archived_disappeared'] = []
            errs.append('更新后 rebuild/verify 未通过，已回滚到更新前的 raw/、db/、web/')
        else:
            report['applied'] = True
    elif staged_ok and a.dry_run:
        report['note'] = 'dry-run：检测到有效变化，但未修改 raw/ 和数据库'
        for g in S['disappeared_current_plans']:
            r = run_script(['scripts/archive.py', '--plan', g['plan_id'], '--dry-run'], 'archive dry-run ' + g['plan_id'])
            report['steps'].append(r)

    if report['verify_passed'] is None:
        r = run_script(['scripts/verify.py'], 'verify（未改动数据）'); report['steps'].append(r)
        report['verify_passed'] = r['returncode'] == 0
        if not report['verify_passed']: report['ok'] = False; errs.append('verify.py 未通过')
    report['db_after'] = db_counts()
    S['archived_count'] = report['db_after']['archive_plans'] - report['db_before']['archive_plans']
    S['counts'] = {k: len(v) for k, v in S.items() if isinstance(v, list)}
    report['finished_at_utc'] = utc_now().strftime('%Y-%m-%dT%H:%M:%SZ')
    report['exit_code'] = 0 if report['ok'] else 1

    rp = a.report_json if os.path.isabs(a.report_json) else os.path.join(PROJECT, a.report_json)
    os.makedirs(os.path.dirname(rp) or '.', exist_ok=True)
    with open(rp, 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print(f"触发：{a.trigger}  来源：{','.join(srcs)}  dry-run：{a.dry_run}")
    for src in srcs:
        i = report['per_source'][src]
        st = ('错误：' + i['error']) if i.get('error') else ('拒绝：' + i['rejected']) if i.get('rejected') else \
             ('有变化' if i.get('changed') else ('仅非语义变化' if i.get('sha256_changed') else '无变化'))
        print(f"  {src}: {st}  套餐 {i.get('old_plan_count')} -> {i.get('new_plan_count')}")
    print(f"新增 {len(S['added'])}，消失 {len(S['removed'])}，新标下架 {len(S['delisted'])}，价格变化 {len(S['price_changes'])}，"
          f"额度变化 {len(S['quota_changes'])}，需先归档的消失在售套餐 {len(S['disappeared_current_plans'])}")
    if report['mozhenzhen_mainstream_needs_mcp']:
        print('模真真主流套餐有变化：mozhenzhen_mainstream_needs_mcp = true，请按需用模真真 MCP 单条复核')
    for w in warn: print('WARN', w)
    for e in errs: print('ERROR', e)
    print(f"applied={report['applied']} verify_passed={report['verify_passed']} rolled_back={report['rolled_back']} "
          f"报告：{os.path.relpath(rp, PROJECT)}")

    if a.webhook_url:
        try:
            print('回调 webhook：HTTP', http_post_json(a.webhook_url, report))
        except Exception as e:
            print('WARN 回调 webhook 失败：', e)
    sys.exit(report['exit_code'])

if __name__ == '__main__':
    main()
