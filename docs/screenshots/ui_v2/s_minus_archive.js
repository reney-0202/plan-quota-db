(async()=>{const o={};o.before=document.documentElement.style.zoom;document.querySelector('[data-font="-1"]').click();o.zoom=document.documentElement.style.zoom;o.pct=document.querySelector('[data-font-pct]').textContent;
document.querySelector('#kinds [data-k="plans"]').click();o.kind=document.querySelector('#cnt').textContent;o.kindOn=document.querySelector('#kinds button.on').textContent;
document.querySelector('#kinds [data-k="quota"]').click();
const s=document.querySelector('#src');s.value='modeldial';s.dispatchEvent(new Event('input'));o.modeldial=document.querySelector('#cnt').textContent;s.value='';s.dispatchEvent(new Event('input'));
return o;})()
