const types = {
  exact:'Exact text',contains:'Contains text',visible:'Visible',absent:'Absent from DOM',hidden:'Hidden or removed',
  modal:'Popup or modal visible',enabled:'Element enabled',disabled:'Element disabled',
  url_exact:'URL equals',url_contains:'URL contains',date_after:'Date after (YYYY-MM-DD or today+Nd)',
  date_before:'Date before (YYYY-MM-DD or today+Nd)',
  number:'Number equals',range:'Inclusive range',positive:'Positive number',
  ascending:'Ascending numbers',descending:'Descending numbers',count:'Result count',nonblank:'All values nonblank',
  attribute:'Attribute equals',value:'Field value equals',capture:'Remember value',minimum:'Remember minimum',
  maximum:'Remember maximum',compare:'Equals remembered value',within:'Between remembered bounds',
  evidence:'Verify local screenshot and log'
};
const valueLabels = {
  exact:'Expected text',contains:'Text fragment',url_exact:'Expected exact URL',url_contains:'Expected URL fragment',
  date_after:'Reference date (YYYY-MM-DD or today+Nd)',date_before:'Reference date (YYYY-MM-DD or today+Nd)',
  number:'Expected number',range:'Minimum',count:'Expected count',
  attribute:'Expected attribute value',value:'Expected field value',capture:'Save as',minimum:'Save as',
  maximum:'Save as',compare:'Saved name',within:'Saved minimum name'
};
export function reviewReason(item) {
  if (item.assertion_review) return item.assertion_review;
  if (!item.assertions?.length) return item.expected_ui_text?.trim() ? '' : 'Choose an assertion type and observable target or confirm Expected UI Text.';
  if (item.expected_ui_text) return 'Choose only one assertion format.';
  const slots=new Set();
  for (const [i,a] of item.assertions.entries()) {
    const check='Check '+(i+1)+' — ';
    if (!Object.hasOwn(types,a.kind)) return check+'choose assertion type.';
    if (!a.target?.trim()) return check+'enter observable target.';
    if (valueLabels[a.kind] && !a.value?.trim()) return check+valueLabels[a.kind]+' required.';
    if (['range','within'].includes(a.kind) && !a.upper?.trim()) return check+'upper bound required.';
    if (a.kind==='attribute' && !a.attribute) return check+'choose attribute.';
    if (a.kind==='count' && !/^(0|[1-9]\d{0,3})$/.test(a.value)) return check+'enter a nonnegative count.';
    if (['range','number'].includes(a.kind) && ![a.value,...(a.kind==='range'?[a.upper]:[])].every(v=>/^-?\d{1,12}(\.\d{1,6})?$/.test(v))) return check+'enter decimal values.';
    if (a.kind==='range' && +a.value>+a.upper) return check+'minimum exceeds maximum.';
    if (['capture','minimum','maximum'].includes(a.kind)) {
      if (slots.has(a.value)) return check+'choose a unique capture name.';
      slots.add(a.value);
      if (i===item.assertions.length-1) return check+'finish with a comparison.';
    }
    if (['compare','within'].includes(a.kind) && (!slots.has(a.value) || (a.upper && !slots.has(a.upper)))) return check+'capture the referenced value first.';
  }
  return '';
}
export const unresolved=item=>!!reviewReason(item);
export function oracleEditor(cell,item,editor,change,redraw) {
  const button=(label,fn)=>{
    const b=document.createElement('button');
    b.type='button'; b.className='btn btn-sm btn-ghost'; b.textContent=label;
    b.onclick=()=>{fn();change();redraw();};
    return b;
  };
  cell.style.minWidth='17rem';
  const checks=item.assertions||[];
  for (const note of (item.steps || []).filter(s=>/^Review\s/.test(s))) {
    const help=document.createElement('p');
    help.className='muted-note';
    help.textContent=note;
    cell.append(help);
  }
  if(item.assertion_review){
    const issue=document.createElement('p');
    issue.textContent=item.assertion_review;
    cell.append(issue,button('Mark field reviewed',()=>{delete item.assertion_review;}));
  }
  function field(parent,a,key,label,options) {
    const l=document.createElement('label');
    l.style.cssText='display:grid;gap:3px;margin:6px 0;font-size:12px;white-space:normal';
    l.textContent=label;
    const e=document.createElement(options?'select':'input');
    if(options) for(const [id,text] of Object.entries(options))e.add(new Option(text,id));
    e.value=a[key]??(key==='source'?'text':'');
    e.setAttribute('aria-label',label+' '+item.id);
    e.style.cssText='padding:6px;min-width:0;width:100%;';
    e.oninput=()=>{
      if(key==='kind'){
        if(!e.value){delete item.assertions;}
        else {
          const next={kind:e.value,target:a.target||''};
          if(next.kind==='attribute')next.attribute='aria-label';
          if(!checks.length){item.assertions=[next];item.expected_ui_text='';}
          else checks[checks.indexOf(a)]=next;
        }
        change();redraw();
      } else {if(key==='dependency' && !e.value)delete a[key];else a[key]=e.value;change();}
    };
    l.append(e);parent.append(l);
  }
  if(!checks.length){
    field(cell,{},'kind','Assertion type',{'':'Exact UI text',...types});
    cell.append(editor);return;
  }
  checks.forEach((a,i)=>{
    const group=document.createElement('fieldset');
    group.style.cssText='border:1px solid currentColor;border-radius:9px;padding:9px;margin:5px 0;min-width:0';
    const legend=document.createElement('legend');
    legend.textContent='Check '+(i+1);
    group.append(legend);
    field(group,a,'kind','Assertion type',types);
    field(group,a,'target','What to check',null);
    if(a.kind==='evidence')field(group,a,'dependency','Unverified external dependency (blocks automation)');
    if(a.kind==='attribute')field(group,a,'attribute','Attribute',Object.fromEntries(
      'aria-label aria-expanded aria-selected aria-checked aria-disabled title role type alt min max checked disabled'.split(' ').map(k=>[k,k])));
    if(['capture','compare','date_after','date_before','number','range','within','minimum','maximum','positive','ascending','descending'].includes(a.kind))
      field(group,a,'source','Read from',{text:'Visible text',value:'Field value'});
    if(valueLabels[a.kind])field(group,a,'value',valueLabels[a.kind]);
    if(['range','within'].includes(a.kind))field(group,a,'upper',a.kind==='range'?'Maximum':'Saved maximum name');
    if(i)group.append(button('Move up',()=>{checks.splice(i-1,0,...checks.splice(i,1));}));
    group.append(button('Remove',()=>{checks.splice(i,1);if(!checks.length)delete item.assertions;}));
    cell.append(group);
  });
  cell.append(button('+ Add check',()=>checks.push({kind:'visible',target:''})));
}
