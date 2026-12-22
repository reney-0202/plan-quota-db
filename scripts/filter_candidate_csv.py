#!/usr/bin/env python3
"""校验并清洗 Make 每日 AI 线索给出的候选数据（CSV 或 JSON），合法行写入待审文件，不直接入库。

候选格式与 docs/manual_quota_template.csv 一致。AI 解析结果可能有错，所以这里只做筛选：
  - 必填列：kind（plan / quota）、source；plan 行要 provider、plan_name；quota 行要 model_name，且要有 plan_id 或 source + source_plan_key/plan_name
  - Token（five_hour_tokens / weekly_tokens / monthly_tokens）必须是整数“个”：带“亿 / 万 / M / k”等单位、小数、非数字一律拒绝
  - 价格必须是数字；日期必须是 YYYY-MM-DD
  - 状态字段或备注里出现 delisted / historical / archive（含“下架 / 历史 / 归档”）的行不进当前待导入表，单独列出
  - 去重：同一 kind + 套餐 + 模型 + 档位只保留第一条
  - 可选 confidence 字段：低于 --min-confidence 的行放到待人工确认
合法行写入 --out（默认 automation/pending_candidates.csv），由用户审阅后再执行：
  python3 scripts/manage.py import-csv automation/pending_candidates.csv

用法：
  python3 scripts/filter_candidate_csv.py 候选.csv
  python3 scripts/filter_candidate_csv.py 候选.json [--out automation/pending_candidates.csv] [--min-confidence 0.8]
JSON 可以是对象数组，或 {"candidates": [...]}。退出码：0 正常（即使有被拒行）；2 输入文件无法读取或格式错误。
"""
import argparse, csv, io, json, os, re, sys

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(PROJECT, 'docs', 'manual_quota_template.csv')
TOKEN_COLS = ('five_hour_tokens', 'weekly_tokens', 'monthly_tokens')
NUM_COLS = ('monthly_price', 'price_cny', 'api_equiv_usd_month')
OLD_WORDS = re.compile(r'(delisted|historical|archive|下架|老套餐|历史|归档)', re.I)
STATUS_COLS = ('status', 'record_status', 'plan_status', 'state')

def template_cols():
    with open(TEMPLATE, encoding='utf-8-sig', newline='') as f:
        return next(csv.reader(f))

def read_input(path):
    with open(path, encoding='utf-8-sig') as f:
        text = f.read()
    if path.lower().endswith('.json') or text.lstrip().startswith(('[', '{')):
        d = json.loads(text)
        if isinstance(d, dict):
            for k in ('candidates', 'rows', 'items', 'data'):
                if isinstance(d.get(k), list): d = d[k]; break
        if not isinstance(d, list): raise ValueError('JSON 应为对象数组或 {"candidates": [...]}')
        rows = []
        for x in d:
            if isinstance(x, dict): rows.append({str(k).strip(): ('' if v is None else str(v).strip()) for k, v in x.items()})
        return rows
    return [{(k or '').strip(): (v or '').strip() for k, v in r.items() if k is not None}
            for r in csv.DictReader(io.StringIO(text))]

def is_int_tokens(v):
    s = v.replace(',', '').replace('_', '').strip()
    return bool(re.fullmatch(r'\d+', s))

def is_number(v):
    try:
        float(v.replace(',', '')); return True
    except ValueError:
        return False

def plan_key(row):
    return row.get('plan_id') or (str(row.get('source')) + ':' + (row.get('source_plan_key') or row.get('plan_name', '')))

def check(row, known_plans):
    reasons = []
    kind = row.get('kind') or ('plan' if not row.get('model_name') else 'quota')
    row['kind'] = kind
    if kind not in ('plan', 'quota'): reasons.append('kind 只能是 plan 或 quota')
    if not row.get('source'): reasons.append('缺 source')
    if kind == 'plan':
        if not row.get('provider'): reasons.append('plan 行缺 provider')
        if not row.get('plan_name'): reasons.append('plan 行缺 plan_name')
    if kind == 'quota':
        if not row.get('model_name'): reasons.append('quota 行缺 model_name')
        if not row.get('plan_id') and not (row.get('source') and (row.get('source_plan_key') or row.get('plan_name'))):
            reasons.append('quota 行要有 plan_id，或 source + source_plan_key/plan_name')
        pid = plan_key(row)
        if pid not in known_plans:
            row['_warning'] = '套餐 ' + pid + ' 目前不在数据库或本批 plan 行里，导入前请确认'
    for c in TOKEN_COLS:
        v = row.get(c, '')
        if v and not is_int_tokens(v):
            reasons.append(c + ' 必须是整数“个”（1 亿 = 100000000），现在是 “' + v + '”')
        elif v:
            row[c] = v.replace(',', '').replace('_', '').strip()
    for c in NUM_COLS:
        v = row.get(c, '')
        if v and not is_number(v):
            reasons.append(c + ' 不是数字：“' + v + '”')
    sd = row.get('source_date', '')
    if sd and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', sd):
        reasons.append('source_date 应为 YYYY-MM-DD：“' + sd + '”')
    if not row.get('source_url'):
        row['_warning'] = (row.get('_warning', '') + '；' if row.get('_warning') else '') + '缺 source_url，建议补上来源链接'
    old = [c for c in STATUS_COLS if row.get(c) and OLD_WORDS.search(row[c])]
    if not old and row.get('note') and OLD_WORDS.search(row['note']):
        old = ['note']
    return reasons, old

def dedupe_key(row):
    return (row.get('kind'), plan_key(row), row.get('model_name', ''), row.get('scope', ''))

def main():
    ap = argparse.ArgumentParser(description='筛选 Make/AI 给出的候选套餐数据，输出待审 CSV')
    ap.add_argument('input', help='候选 CSV 或 JSON')
    ap.add_argument('--out', default=os.path.join('automation', 'pending_candidates.csv'))
    ap.add_argument('--rejected-out', default=None, help='被拒/待确认行 JSON，默认与 --out 同目录的 *_rejected.json')
    ap.add_argument('--min-confidence', type=float, default=None)
    ap.add_argument('--append', action='store_true', help='追加到已有待审文件（仍会去重）')
    a = ap.parse_args()

    try:
        rows = read_input(a.input)
    except Exception as e:
        print('无法读取输入：', e); sys.exit(2)
    cols = template_cols()
    known = set()
    db = os.path.join(PROJECT, 'db', 'plan_quota.db')
    if os.path.exists(db):
        import sqlite3
        con = sqlite3.connect(db)
        known = {r[0] for r in con.execute('SELECT plan_id FROM plans')}
        con.close()
    for r in rows:
        if (r.get('kind') or ('plan' if not r.get('model_name') else 'quota')) == 'plan' and r.get('source'):
            known.add(plan_key(r))

    out_path = a.out if os.path.isabs(a.out) else os.path.join(PROJECT, a.out)
    accepted, rejected, held, seen = [], [], [], set()
    if a.append and os.path.exists(out_path):
        for r in read_input(out_path):
            seen.add(dedupe_key(r)); accepted.append(r)
    n_prev = len(accepted)
    empty = 0
    for i, r in enumerate(rows, 1):
        if not any(v for k, v in r.items() if not k.startswith('_')):
            empty += 1; continue
        reasons, old = check(r, known)
        if reasons:
            rejected.append({'line': i, 'reasons': reasons, 'row': r}); continue
        if old:
            held.append({'line': i, 'reasons': ['/'.join(old) + ' 含旧数据标记（delisted/historical/archive），不进当前待导入表'], 'row': r}); continue
        if a.min_confidence is not None and r.get('confidence'):
            try:
                if float(r['confidence']) < a.min_confidence:
                    held.append({'line': i, 'reasons': ['confidence ' + r['confidence'] + ' 低于 ' + str(a.min_confidence)], 'row': r}); continue
            except ValueError:
                held.append({'line': i, 'reasons': ['confidence 不是数字：' + r['confidence']], 'row': r}); continue
        k = dedupe_key(r)
        if k in seen:
            rejected.append({'line': i, 'reasons': ['重复行'], 'row': r}); continue
        seen.add(k); accepted.append(r)

    os.makedirs(os.path.dirname(out_path) or '.', exist_ok=True)
    with open(out_path, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction='ignore')
        w.writeheader()
        for r in accepted: w.writerow({c: r.get(c, '') for c in cols})
    rej_path = a.rejected_out or os.path.splitext(out_path)[0] + '_rejected.json'
    if not os.path.isabs(rej_path): rej_path = os.path.join(PROJECT, rej_path)
    with open(rej_path, 'w', encoding='utf-8') as f:
        json.dump({'input': a.input, 'accepted': len(accepted) - n_prev, 'rejected': rejected, 'held_for_review': held,
                   'warnings': [{'row': list(dedupe_key(r)), 'warning': r['_warning']} for r in accepted if r.get('_warning')]},
                  f, ensure_ascii=False, indent=2)
    print('输入', len(rows), '行（空行', empty, '）；通过', len(accepted) - n_prev, '，拒绝', len(rejected), '，待人工确认', len(held))
    for x in rejected: print('  拒绝 第', x['line'], '行：', '；'.join(x['reasons']))
    for x in held: print('  待确认 第', x['line'], '行：', '；'.join(x['reasons']))
    print('待审文件：', os.path.relpath(out_path, PROJECT), '；明细：', os.path.relpath(rej_path, PROJECT))
    print('审阅无误后再运行：python3 scripts/manage.py import-csv', os.path.relpath(out_path, PROJECT))

if __name__ == '__main__':
    main()
