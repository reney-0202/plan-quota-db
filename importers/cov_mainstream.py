import json, glob, collections, os
from mainstream import MAIN, SLUG2FAM
def load_cov():
    cov = collections.defaultdict(dict); incomplete = []
    for fn in sorted(glob.glob(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'raw', 'mozhenzhen_mcp', '*'))):
        t = open(fn).read(); i = t.find('{"summary"')
        if i < 0: continue
        try: d, _ = json.JSONDecoder().raw_decode(t[i:])
        except Exception: continue
        q = d.get('query') or {}
        if not q.get('model'): continue
        if len(d.get('items', [])) < d.get('total', 0): incomplete.append((fn.split('/')[-1], q.get('model'), q.get('keyword'), q.get('sort')))
        for it in d.get('items', []):
            if it['slug'] in SLUG2FAM and it.get('matched_model'):
                cov[it['slug']][it['matched_model']['code']] = it['matched_model']
    return cov, incomplete
if __name__ == '__main__':
    cov, inc = load_cov()
    for f, ss in MAIN.items():
        for s in ss:
            c = cov.get(s, {})
            print(f, s, len(c), sorted(c))
    print('incomplete', inc)
