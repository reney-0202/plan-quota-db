import json,sys,os,glob,shutil
A='/cursor/stores/user/grok-bot/agents/6ef56576-c37b-4676-a622-f83b28813b07/assets/'
OUT='/workspace/plan-quota-db/raw/mozhenzhen_mcp/'
def parse(f):
    t=open(f).read(); i=t.find('{"summary"')
    if i<0: return None,'nojson'
    try:
        d,_=json.JSONDecoder().raw_decode(t[i:]); return d,'ok'
    except Exception as e: return None,'truncated'
if __name__=='__main__':
    for f in sys.argv[1:]:
        p=f if os.path.exists(f) else A+f
        d,st=parse(p)
        if d is None:
            print(os.path.basename(f),st); continue
        slugs=[x['slug'] for x in d['items']]
        name=os.path.basename(p)
        shutil.copy(p,OUT+name)
        print(name,st,'total',d['total'],'q',json.dumps(d.get('query'),ensure_ascii=False),slugs)
