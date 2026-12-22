import json,glob,sys
sys.path.insert(0,'/workspace/plan-quota-survey')
from parse_mcp import parse
items={}
for f in sorted(glob.glob('raw/mozhenzhen_mcp/*.txt')):
    d,st=parse(f)
    if d:
        for x in d['items']: items[x['slug']]=x
lst=json.load(open('/workspace/plan-quota-survey/mzz_plans.html.flight.txt.plans.json'))
print('collected',len(items))
if len(sys.argv)>1:
    json.dump(items,open('raw/mozhenzhen_mcp_items.json','w'),ensure_ascii=False,indent=1)
