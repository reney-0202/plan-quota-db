/* 字体大小调节：三个页面共用。选择保存在 localStorage（键 planquota.fontScale），同一浏览器里三个页面共用。
   通过 html 的 zoom 整体缩放，字号和间距一起变大变小。 */
(function(){
  const KEY='planquota.fontScale', MIN=0.8, MAX=1.6, STEP=0.1;
  const clamp = v => Math.min(MAX, Math.max(MIN, Math.round(v*10)/10));
  function load(){ try{ const v=parseFloat(localStorage.getItem(KEY)); return isFinite(v)? clamp(v):1; }catch(e){ return 1; } }
  function save(v){ try{ if(v===1) localStorage.removeItem(KEY); else localStorage.setItem(KEY, String(v)); }catch(e){} }
  let scale = load();
  function apply(){
    document.documentElement.style.zoom = scale===1 ? '' : String(scale);
    document.querySelectorAll('[data-font-pct]').forEach(el=>el.textContent = Math.round(scale*100)+'%');
    document.querySelectorAll('[data-font="-1"]').forEach(b=>b.disabled = scale<=MIN+1e-9);
    document.querySelectorAll('[data-font="1"]').forEach(b=>b.disabled = scale>=MAX-1e-9);
  }
  function set(v){ scale = clamp(v); save(scale); apply(); }
  function mount(){
    document.querySelectorAll('[data-fontctl]').forEach(box=>{
      if(box.dataset.ready) return; box.dataset.ready='1';
      box.classList.add('fontctl');
      box.setAttribute('role','group'); box.setAttribute('aria-label','字体大小');
      box.innerHTML = '<span class="fontctl-label">字体</span>'+
        '<button type="button" data-font="-1" title="减小字体（Ctrl/⌘ + -）" aria-label="减小字体">A−</button>'+
        '<span class="fontctl-pct" data-font-pct>100%</span>'+
        '<button type="button" data-font="1" title="增大字体（Ctrl/⌘ + +）" aria-label="增大字体">A+</button>'+
        '<button type="button" data-font="0" title="恢复默认大小（Ctrl/⌘ + 0）">默认</button>';
    });
    document.addEventListener('click', e=>{
      const b = e.target.closest('[data-font]'); if(!b) return;
      const d = b.getAttribute('data-font');
      set(d==='0' ? 1 : scale + STEP*Number(d));
    });
    document.addEventListener('keydown', e=>{
      if(!(e.ctrlKey||e.metaKey) || e.altKey) return;
      if(e.key==='=' || e.key==='+'){ e.preventDefault(); set(scale+STEP); }
      else if(e.key==='-' || e.key==='_'){ e.preventDefault(); set(scale-STEP); }
      else if(e.key==='0'){ e.preventDefault(); set(1); }
    });
    apply();
  }
  if(document.readyState==='loading') document.addEventListener('DOMContentLoaded', mount); else mount();
  window.planquotaFont = {get:()=>scale, set};
})();
