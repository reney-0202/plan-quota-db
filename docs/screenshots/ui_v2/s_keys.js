(async()=>{const o={};const pct=()=>document.querySelector('[data-font-pct]').textContent;o.start=pct();
const key=(k,opt={})=>document.dispatchEvent(new KeyboardEvent('keydown',{key:k,ctrlKey:true,bubbles:true,cancelable:true,...opt}));
key('=');o.afterPlus=pct();key('-');key('-');o.afterMinus2=pct();key('0');o.after0=pct();
for(let i=0;i<10;i++) document.querySelector('[data-font="-1"]').click(); o.minClamp=pct(); o.minusDisabled=document.querySelector('[data-font="-1"]').disabled;
document.querySelector('[data-font="0"]').click(); for(let i=0;i<10;i++) document.querySelector('[data-font="1"]').click(); o.maxClamp=pct(); o.plusDisabled=document.querySelector('[data-font="1"]').disabled;
document.querySelector('[data-font="0"]').click(); o.end=pct(); return o;})()
