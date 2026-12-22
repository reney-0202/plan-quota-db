(async()=>{const o={};o.zoom=document.documentElement.style.zoom||'1';o.pct=document.querySelector('[data-font-pct]')?.textContent;o.stored=localStorage.getItem('planquota.fontScale');
o.h1px=getComputedStyle(document.querySelector('h1')).fontSize; o.visualH1=document.querySelector('h1').getBoundingClientRect().height; return o;})()
