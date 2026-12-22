#!/usr/bin/env python3
"""Export the SQLite DB to a single local HTML page (no server needed)."""
import json, os, sqlite3
PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
con = sqlite3.connect(os.path.join(PROJECT, 'db', 'plan_quota.db'))
con.row_factory = sqlite3.Row
rows = [dict(r) for r in con.execute('''
  SELECT q.id, q.source, p.provider, p.plan_name, p.monthly_price, p.currency, p.status AS plan_status,
         q.canonical_plan, p.variant, q.model_name, q.model_norm, q.time_tier, q.context_tier, q.service_tier, q.scope,
         q.monthly_yi, q.five_hour_tokens, q.weekly_tokens, q.basis_class, q.basis_raw, q.confidence,
         q.record_status, q.source_date, q.source_url, q.fetched_date, q.method_note
  FROM quota_model q JOIN plans p USING(plan_id)''')]
gaps = [dict(r) for r in con.execute('SELECT * FROM gaps')]
sources = [dict(r) for r in con.execute('SELECT * FROM sources')]
plans = [dict(r) for r in con.execute('''
  SELECT source, provider, plan_name, source_plan_key, canonical_plan, monthly_price, currency, price_cny, billing_period,
         region, audience, status, purchase_status, quota_summary, quota_source, limit_text, conditions, supported_models, model_count,
         official_url, source_url, github_listed, mainstream_family, missing_plan_fields, plan_observed_date, fetched_date
  FROM plans ORDER BY source, provider, price_cny''')]
data = json.dumps({'rows': rows, 'gaps': gaps, 'sources': sources, 'plans': plans}, ensure_ascii=False).replace('</', '<\\/')
html = '''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>套餐额度合并库</title>
<style>
body{font-family:system-ui,-apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;margin:16px;color:#222}
h1{font-size:20px;margin:0 0 8px} .bar{display:flex;gap:8px;flex-wrap:wrap;margin:8px 0}
input,select{padding:6px;font-size:14px} table{border-collapse:collapse;width:100%;font-size:12.5px}
th,td{border:1px solid #ddd;padding:3px 6px;vertical-align:top} th{background:#f3f3f3;position:sticky;top:0;cursor:pointer}
tr.hist{color:#888} .src-codingplan{border-left:4px solid #4c8bf5}.src-modeldial{border-left:4px solid #e07b39}.src-mozhenzhen{border-left:4px solid #3aa76d}
small{color:#666} details{margin:8px 0}
</style></head><body>
<h1>套餐实测/精算额度合并库（codingplan.fyi · modeldial.com · mozhenzhen.com）</h1>
<small>每行是一个来源站的一条“套餐 × 模型”额度，数字保留各站原口径，不做合并。monthly_yi = 每月约可用亿 Token。点表头排序。</small>
<div class="bar"><button id="tabQ">模型级额度</button><button id="tabP">套餐级信息（各站全部套餐）</button></div>
<div class="bar">
<input id="q" placeholder="搜索：套餐 / 渠道 / 模型 / 对齐键" size="40">
<select id="src"><option value="">全部来源</option><option>codingplan</option><option>modeldial</option><option>mozhenzhen</option></select>
<select id="scope"><option value="">全部层级</option><option value="model">模型级</option><option value="mixed_models">混合模型</option><option value="plan_main_model">套餐主力模型（套餐级）</option></select>
<a href="subscription_ui.html">订阅档次视图</a> · <a href="archive.html">归档数据（旧数据）</a>
<span id="cnt"></span></div>
<details><summary>数据来源与缺口</summary><div id="meta"></div></details>
<table id="t"><thead><tr></tr></thead><tbody></tbody></table>
<div id="pbar" class="bar" style="display:none">
<select id="psrc"><option value="">全部来源</option><option>codingplan</option><option>modeldial</option><option>mozhenzhen</option></select>
<label><input type="checkbox" id="pmain"> 只看主流套餐（模真真）</label><span id="pcnt"></span></div>
<table id="pt" style="display:none"><thead><tr></tr></thead><tbody></tbody></table>
<script>
const D = __DATA__;
const cols = [["source","来源"],["provider","渠道"],["plan_name","套餐"],["monthly_price","月费"],["currency","币种"],["canonical_plan","对齐键"],["model_name","模型"],["time_tier","峰谷"],["context_tier","上下文"],["service_tier","服务档"],["scope","层级"],["monthly_yi","月可用(亿)"],["five_hour_tokens","5小时Token"],["weekly_tokens","每周Token"],["basis_class","口径分类"],["basis_raw","原口径"],["record_status","记录状态"],["source_date","来源日期"],["fetched_date","抓取日期"],["source_url","原始链接"],["method_note","说明"]];
const thead = document.querySelector('#t thead tr');
cols.forEach((c,i)=>{const th=document.createElement('th');th.textContent=c[1];th.onclick=()=>sortBy(i);thead.appendChild(th);});
let sortCol=-1, asc=true;
function isHist(r){return ['historical','archive'].includes(r.record_status);}
function fmt(v){if(v===null||v===undefined)return '';if(typeof v==='number')return Math.abs(v)>=1e6?v.toExponential(4):(+v.toFixed(4)).toString();return String(v);}
function render(){
  const q=document.getElementById('q').value.trim().toLowerCase(), s=document.getElementById('src').value, sc=document.getElementById('scope').value
  let rs=D.rows.filter(r=>(!s||r.source===s)&&(!sc||r.scope===sc));
  if(q){rs=rs.filter(r=>[r.provider,r.plan_name,r.model_name,r.model_norm,r.canonical_plan].some(x=>(x||'').toLowerCase().includes(q)));}
  if(sortCol>=0){const k=cols[sortCol][0];rs.sort((a,b)=>{let x=a[k],y=b[k];if(x===null)return 1;if(y===null)return -1;if(typeof x==='number'&&typeof y==='number')return asc?x-y:y-x;return asc?String(x).localeCompare(String(y)):String(y).localeCompare(String(x));});}
  else{rs.sort((a,b)=>(a.canonical_plan||'').localeCompare(b.canonical_plan||'')||(a.model_norm||'').localeCompare(b.model_norm||'')||a.source.localeCompare(b.source));}
  const tb=document.querySelector('#t tbody');tb.innerHTML='';
  const frag=document.createDocumentFragment();
  rs.slice(0,3000).forEach(r=>{const tr=document.createElement('tr');tr.className='src-'+r.source+(isHist(r)?' hist':'');
    cols.forEach(c=>{const td=document.createElement('td');if(c[0]==='source_url'&&r.source_url){const a=document.createElement('a');a.href=r.source_url;a.textContent='链接';a.target='_blank';td.appendChild(a);}else{td.textContent=fmt(r[c[0]]);}tr.appendChild(td);});
    frag.appendChild(tr);});
  tb.appendChild(frag);
  document.getElementById('cnt').textContent=`显示 ${Math.min(rs.length,3000)} / 匹配 ${rs.length} 条（库内共 ${D.rows.length} 条）`;
}
function sortBy(i){if(sortCol===i)asc=!asc;else{sortCol=i;asc=true;}render();}
['q','src','scope'].forEach(id=>document.getElementById(id).addEventListener('input',render));
document.getElementById('meta').innerHTML='<b>来源</b><ul>'+D.sources.map(s=>`<li>${s.source}: ${s.data_url} ｜ 许可: ${s.license} ｜ 数据日期: ${s.source_data_date} ｜ 抓取: ${s.fetched_date}<br><small>${s.notes||''}</small></li>`).join('')+'</ul><b>缺口</b><ul>'+D.gaps.map(g=>`<li><b>${g.source}</b> ${g.item}: ${g.detail}</li>`).join('')+'</ul>';
// ---- 套餐级 ----
const pcols=[["source","来源"],["provider","渠道"],["plan_name","套餐"],["source_plan_key","来源套餐键"],["canonical_plan","对齐键"],["monthly_price","月费"],["currency","币种"],["price_cny","折合人民币"],["billing_period","计费周期"],["region","地区"],["audience","适用对象"],["purchase_status","购买状态"],["quota_summary","额度说明"],["quota_source","额度口径"],["limit_text","限额规则"],["conditions","限制/条件"],["supported_models","支持模型"],["model_count","模型数"],["mainstream_family","主流家族"],["github_listed","GitHub表收录"],["missing_plan_fields","缺失字段"],["official_url","官方套餐页"],["source_url","原始链接"]];
const pthead=document.querySelector('#pt thead tr');
pcols.forEach(c=>{const th=document.createElement('th');th.textContent=c[1];pthead.appendChild(th);});
let mode='q';
function renderP(){
  const q=document.getElementById('q').value.trim().toLowerCase(), s=document.getElementById('psrc').value, m=document.getElementById('pmain').checked;
  let rs=D.plans.filter(r=>(!s||r.source===s)&&(!m||r.mainstream_family));
  if(q){rs=rs.filter(r=>[r.provider,r.plan_name,r.source_plan_key,r.canonical_plan,r.supported_models].some(x=>(x||'').toLowerCase().includes(q)));}
  const tb=document.querySelector('#pt tbody');tb.innerHTML='';const frag=document.createDocumentFragment();
  rs.forEach(r=>{const tr=document.createElement('tr');tr.className='src-'+r.source;
    pcols.forEach(c=>{const td=document.createElement('td');const v=r[c[0]];
      if((c[0]==='source_url'||c[0]==='official_url')&&v){const a=document.createElement('a');a.href=v;a.textContent='链接';a.target='_blank';td.appendChild(a);}
      else td.textContent=fmt(v);tr.appendChild(td);});
    frag.appendChild(tr);});
  tb.appendChild(frag);
  document.getElementById('pcnt').textContent=`匹配 ${rs.length} 个套餐（库内共 ${D.plans.length} 个）`;
}
function setMode(x){mode=x;const q=x==='q';
  document.getElementById('t').style.display=q?'':'none';document.getElementById('pt').style.display=q?'none':'';
  document.getElementById('pbar').style.display=q?'none':'flex';
  ['src','scope'].forEach(id=>document.getElementById(id).style.display=q?'':'none');
  document.getElementById('cnt').style.display=q?'':'none';
  q?render():renderP();}
document.getElementById('tabQ').onclick=()=>setMode('q');document.getElementById('tabP').onclick=()=>setMode('p');
['psrc','pmain'].forEach(id=>document.getElementById(id).addEventListener('input',renderP));
document.getElementById('q').addEventListener('input',()=>{if(mode==='p')renderP();});
render();
</script></body></html>'''
html = html.replace('__DATA__', data)
open(os.path.join(PROJECT, 'web', 'plan_quota.html'), 'w', encoding='utf-8').write(html)
print('wrote plan_quota.html', len(rows))
