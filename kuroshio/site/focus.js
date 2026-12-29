// Keep the unmodified links and original desktop table usable if enhancement cannot run.
(() => {
  const zh = document.documentElement.lang.startsWith('zh');
  const t = (a, b) => zh ? a : b;
  const make = (tag, cls, label) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (label != null) n.textContent = label;
    return n;
  };
  function navigation() {
    const positions = document.querySelector('[data-markets]');
    const first = document.querySelector('a[data-review-link]')?.parentElement;
    if (!positions || !first || first.parentElement !== positions.parentElement) return;
    // The authenticated host may insert a maintenance link between these groups. Preserve it by identity.
    const mid = first.nextElementSibling;
    if (mid !== positions && !(mid?.tagName === 'A' && mid.nextElementSibling === positions)) return;
    const outer = make('div', 'focus-nav'), main = make('div','f-main'), sub = make('div','f-sub');
    main.append(make('span', '', t('每日研究','Daily research')));
    for (const [i,a] of [...first.querySelectorAll('a')].entries()) {
      if (i) main.append(make('i','','／'));
      if (a.getAttribute('href') === 'positions-tw.html#review') a.textContent = t('台股','Taiwan');
      if (a.getAttribute('href') === 'positions-us.html#review') a.textContent = t('美股','US');
      main.append(a);
    }
    const more = make('details'), links = make('div');
    more.append(make('summary','',t('部位與模擬','Holdings & paper')),links);
    for (const a of [...positions.querySelectorAll('a')]) {
      const labels = {'positions-tw.html':t('台股部位','Taiwan holdings'),
        'positions-us.html':t('美股部位','US holdings'), 'positions-quant.html':t('量化部位','Quant holdings'),
        'positions-tw.html#target':t('台股模擬','Taiwan paper')};
      a.textContent = labels[a.getAttribute('href')] || a.textContent;
      links.append(a);
    }
    sub.append(more);
    if (mid !== positions) sub.append(mid);
    outer.append(main,sub); first.replaceWith(outer); positions.remove();
  }
  function holdings() {
    const original = document.querySelector('#cash + .pf-table'), table = original?.querySelector('table');
    if (!table || table.tHead.rows[0].cells.length !== 6) return;
    const rows = [...table.tBodies[0].rows];
    if (!rows.length || rows.some(r => r.cells.length !== 6 || !r.cells[0].querySelector('strong'))) return;
    const section = make('div','f-hold-mobile'), sort = make('div','f-sort');
    const keys = ['ticker','quantity','cost','mark','value','weight'];
    const heads = [...table.tHead.rows[0].cells].map(c => c.textContent.trim());
    // Currency is taken from the displayed snapshot, not inferred by ticker.
    const currency = document.querySelector('.pf-time span')?.textContent.match(/\b(TWD|USD)\b/)?.[0] || '';
    sort.append(make('span','',currency));
    const label = make('label','',t('排序','Sort')), select = make('select');
    keys.forEach((k,i) => { const o = make('option','',heads[i]); o.value=k; select.append(o); });
    select.value='value';
    const button=make('button','','↓');button.type='button';
    label.append(select); sort.append(label,button);
    const head=make('div','f-cols f-col-head'), stocks=make('div','f-stocks');
    [t('標的','Symbol'),heads[1],t('快照價','Mark'),t('權重','Weight')].forEach(x=>head.append(make('span','',x)));
    for (const r of rows) {
      const c=[...r.cells].map(x=>x.textContent.trim()), ticker=r.cells[0].querySelector('strong').textContent;
      const d=make('details','f-stock'), summary=make('summary','f-cols'), id=make('span','f-stock-id');
      keys.forEach((k,i)=>d.dataset[k]=i?c[i]:ticker);
      id.append(make('b','',ticker),make('small','',c[0].slice(ticker.length).trim()));
      summary.append(id);
      [1,3,5].forEach(i=>{const v=make('span','',c[i]);v.setAttribute('aria-label',heads[i]+' '+c[i]);summary.append(v)});
      const dl=make('dl');
      [2,4].forEach(i=>{const pair=make('div');pair.append(make('dt','',heads[i]),make('dd','',c[i]));dl.append(pair)});
      d.append(summary,dl);stocks.append(d);
    }
    let direction=-1;
    function sortFeedback(){
      const text = direction===1?t('升冪，切換為降冪','Ascending; switch to descending')
        :t('降冪，切換為升冪','Descending; switch to ascending');
      button.setAttribute('aria-label',text);
    }
    sortFeedback();
    function reorder(){
      const key=select.value, number=v=>v.trim()===''?NaN:Number(v.replace(/[,％%]/g,'').replace('−','-'));
      const ordered=[...stocks.children].sort((a,b)=>{
        const x=a.dataset[key],y=b.dataset[key];
        if(key==='ticker') return direction*x.localeCompare(y,undefined,{numeric:true});
        const u=number(x),v=number(y);
        return Number.isFinite(u)&&Number.isFinite(v)?direction*(u-v):Number.isFinite(v)-Number.isFinite(u);
      });
      ordered.forEach(e=>stocks.append(e));button.textContent=direction===1?'↑':'↓';sortFeedback();
    }
    button.addEventListener('click',()=>{direction*=-1;reorder()});
    select.addEventListener('change',()=>{direction=select.value==='ticker'?1:-1;reorder()});
    section.append(sort,head,stocks);original.before(section);original.classList.add('f-hold-table');
  }
  // Deferred host scripts run before this event, so conditional authentication controls stay intact.
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',()=>{navigation();holdings()},{once:true});
  else {navigation();holdings();}
})();
