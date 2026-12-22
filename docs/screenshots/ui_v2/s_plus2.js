(async()=>{const o={};const b=document.querySelector('[data-font="1"]');b.click();b.click();b.click();
o.zoom=document.documentElement.style.zoom;o.pct=document.querySelector('[data-font-pct]').textContent;o.stored=localStorage.getItem('planquota.fontScale');return o;})()
