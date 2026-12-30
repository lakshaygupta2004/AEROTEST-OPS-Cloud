// A fixed function shared by the browser runners. No script comes from a binding.
([css, a, saved]) => {
  const nodes = Array.from(document.querySelectorAll(css));
  const k = a.kind, v = a.value, n = nodes.length;
  const result = (ok, capture = null) => ({ok, count:n, capture});
  if (k === 'url_exact') return result(location.href === v);
  if (k === 'url_contains') return result(location.href.includes(v));
  if (k === 'absent') return result(n === 0);
  if (k === 'count') return result(n === Number(v));
  if (n > 2000) return result(false);
  const visible = e => e.checkVisibility({visibilityProperty:true,opacityProperty:true}) &&
    Array.from(e.getClientRects()).some(r => r.width > 0 && r.height > 0);
  if (k==='hidden') return result(!nodes.some(visible));
  if (!n || !nodes.every(visible)) return result(false);
  if (k === 'visible' || k === 'modal') return result(k==='visible' || n===1);
  const isDisabled = e => Boolean(e.disabled) || e.getAttribute('aria-disabled') === 'true';
  if (k === 'enabled') return result(nodes.every(e => !isDisabled(e)));
  if (k === 'disabled') return result(nodes.every(e => isDisabled(e)));
  if (nodes.some(e=>e.matches('input[type=password],input[type=hidden],[autocomplete=one-time-code],[contenteditable],iframe,script,style'))) return result(false);
  if (k === 'attribute') return result(nodes.every(e => e.getAttribute(a.attribute) === v));
  const field = k === 'value' || a.source === 'value';
  if (field && nodes.some(e=>!e.matches('input,textarea,select,output'))) return result(false);
  const values = nodes.map(e=>field ? e.value : e.innerText.trim());
  if (k==='exact'||k==='value') return result(values.every(x=>x===v));
  if (k==='contains') return result(values.every(x=>x.includes(v)));
  if (values.some(x=>!x.trim())) return result(false);
  if (k==='nonblank') return result(true);
  if (k==='date_after'||k==='date_before') {
    const toDay = raw => {
      const s = String(raw||'').trim();
      const rel = /^today(?:([+-])(\d{1,3})d)?$/.exec(s);
      if (rel) {
        const d = new Date();
        const base = Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate());
        const delta = rel[2] ? Number(rel[2]) * 86400000 * (rel[1] === '-' ? -1 : 1) : 0;
        return base + delta;
      }
      const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s);
      return m ? Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])) : NaN;
    };
    const bound = toDay(v);
    const days = values.map(toDay);
    if (!Number.isFinite(bound) || !days.every(Number.isFinite)) return result(false);
    return result(days.every(d => k==='date_after' ? d > bound : d < bound));
  }
  if (k==='capture') return result(n===1 && values[0].length<=512,values[0].slice(0,512));
  const number = x => {
    if (typeof x==='number') return x;
    const t=String(x).trim().replace(/^[₹$€£]\s*/,'');
    return /^-?(?:\d{1,12}|\d{1,3}(?:,\d{3}){1,3})(?:\.\d{1,6})?$/.test(t) ? Number(t.replaceAll(',','')) : NaN;
  };
  if (k==='compare') return result(Object.hasOwn(saved,v) && values.every(x=>
    typeof saved[v]==='number' ? number(x)===saved[v] : x===saved[v]));
  if (k==='within') {
    const bounds=[saved[v],saved[a.upper]];
    const clock=/^(?:[01]\d|2[0-3]):[0-5]\d$/;
    if (bounds.every(x=>clock.test(x)))
      return result(values.every(x=>clock.test(x) && bounds[0]<=x && x<=bounds[1]));
  }
  const nums=values.map(number);
  if (!nums.every(Number.isFinite)) return result(false);
  if (k==='minimum'||k==='maximum') return result(true,k==='minimum'?Math.min(...nums):Math.max(...nums));
  if (k==='number') return result(nums.every(x=>x===number(v)));
  if (k==='positive') return result(nums.every(x=>x>0));
  if (k==='range'||k==='within') {
    const lo=number(k==='range'?v:saved[v]), hi=number(k==='range'?a.upper:saved[a.upper]);
    return result(nums.every(x=>lo<=x && x<=hi));
  }
  if (k==='ascending'||k==='descending') return result(n>=2 && nums.every((x,i)=>
    !i || (k==='ascending'?nums[i-1]<=x:nums[i-1]>=x)));
  return result(false);
}
