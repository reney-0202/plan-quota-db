// 无头 Chrome 测试驱动：固定用户目录以验证 localStorage 记忆；每个步骤 [url, 脚本, 截图名, 宽, 高]
import { spawn } from 'node:child_process';
import fs from 'node:fs';
const steps = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const profile = process.argv[3] || '/tmp/pq-chrome-profile';
const port = 9400 + Math.floor(Math.random()*400);
const chrome = spawn('google-chrome', ['--headless=new','--no-sandbox','--disable-gpu',`--user-data-dir=${profile}`,`--remote-debugging-port=${port}`,'--window-size=1600,1100','about:blank'], {stdio:'ignore'});
const sleep = ms => new Promise(r=>setTimeout(r,ms));
let targets;
for (let i=0;i<40;i++){ try{ targets = await (await fetch(`http://127.0.0.1:${port}/json`)).json(); if(targets.length) break; }catch{} await sleep(250); }
const page = targets.find(t=>t.type==='page');
const ws = new WebSocket(page.webSocketDebuggerUrl);
await new Promise(r=>ws.onopen=r);
let id=0; const pending={}; let errors=[];
ws.onmessage = e => { const m=JSON.parse(e.data); if(m.id && pending[m.id]){pending[m.id](m); delete pending[m.id];} if(m.method==='Runtime.exceptionThrown') errors.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text); if(m.method==='Runtime.consoleAPICalled' && m.params.type==='error') errors.push('console: '+m.params.args.map(a=>a.value||a.description).join(' ')); };
const send=(method,params={})=>new Promise(r=>{const i=++id; pending[i]=r; ws.send(JSON.stringify({id:i,method,params}));});
await send('Runtime.enable'); await send('Page.enable');
for (const st of steps){
  errors = [];
  await send('Emulation.setDeviceMetricsOverride',{width:st.w||1600,height:st.h||1100,deviceScaleFactor:1,mobile:!!st.mobile});
  await send('Page.navigate',{url:st.url}); await sleep(2200);
  let val = null;
  if(st.script){ const res = await send('Runtime.evaluate',{expression: fs.readFileSync(st.script,'utf8'), awaitPromise:true, returnByValue:true});
    val = res.result?.result?.value ?? res.result; if(res.result?.exceptionDetails) errors.push(JSON.stringify(res.result.exceptionDetails.exception?.description||res.result.exceptionDetails.text)); }
  await sleep(500);
  if(st.shot){ const shot = await send('Page.captureScreenshot',{format:'png'}); fs.writeFileSync(st.shot, Buffer.from(shot.result.data,'base64')); }
  console.log('== '+st.url+(st.shot?' -> '+st.shot:''));
  console.log(JSON.stringify(val));
  console.log('errors:', JSON.stringify(errors));
}
ws.close(); chrome.kill();
