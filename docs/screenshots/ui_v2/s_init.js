(async()=>{const o={};o.zoom=document.documentElement.style.zoom||'1';o.pct=document.querySelector('[data-font-pct]')?.textContent;
o.items=document.querySelectorAll('#plist .pitem').length;o.prod=document.querySelector('#content h2')?.textContent;o.fontctl=!!document.querySelector('.fontctl button');return o;})()
