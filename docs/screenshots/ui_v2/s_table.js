(async()=>{const o={};o.zoom=document.documentElement.style.zoom||'1';o.pct=document.querySelector('[data-font-pct]').textContent;
document.querySelector('#tabP').click();o.tabP=document.querySelector('#pcnt').textContent;o.tabOn=document.querySelector('.tabs button.on').textContent;o.ptVisible=document.querySelector('#ptwrap').style.display!=='none';
document.querySelector('#tabQ').click();o.cnt=document.querySelector('#cnt').textContent;
const th=document.querySelectorAll('#t thead th')[11];th.click();o.sorted=th.className+' '+th.dataset.dir;
const q=document.querySelector('#q');q.value='claude';q.dispatchEvent(new Event('input'));o.search=document.querySelector('#cnt').textContent;q.value='';q.dispatchEvent(new Event('input'));
o.nil=document.querySelectorAll('td.nil').length;return o;})()
