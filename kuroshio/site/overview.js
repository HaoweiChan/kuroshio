(() => {
  const box = document.querySelector('.overview');
  const fade = 'fade-' + (box.closest('.q-detail')?.id || 'nav');
  const plot = box.querySelector('.nav-plot');
  const input = plot.querySelector('input');
  const points = JSON.parse(plot.dataset.points).map(([date, value]) => ({date, value, t: Date.parse(date)}));
  const last = points.at(-1);
  const fmt = new Intl.NumberFormat('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const labels = plot.querySelector('.axis');
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('aria-hidden', 'true');
  plot.prepend(svg);
  const buttons = [...box.querySelectorAll('[data-period]')];
  // Clamp month ends, e.g. March 31 to February 28.
  function start(period) {
    const d = new Date(last.t);
    if (period === 'week') return last.t - 7 * 86400000;
    if (period === 'ytd') return Date.UTC(d.getUTCFullYear(), 0, 1);
    if (period === 'all_time') return -Infinity;
    const day = d.getUTCDate();
    d.setUTCMonth(d.getUTCMonth() - (period === 'month' ? 1 : 3) + 1, 0);
    return d.setUTCDate(Math.min(day, d.getUTCDate()));
  }
  let data, x, y;
  function inspect(i) {
    const p = data[i];
    const delta = p.value - data[0].value;
    const sign = delta > 0 ? '+' : '';
    box.querySelector('time').textContent = p.date;
    box.querySelector('.balance strong').textContent = fmt.format(p.value);
    const diff = box.querySelector('.difference');
    diff.className = 'difference ' + (delta < 0 ? 'neg' : 'pos');
    diff.textContent = sign + fmt.format(delta) + (data[0].value > 0 ?
      '   (' + sign + (100 * delta / data[0].value).toFixed(2) + '%)' : '');
    input.value = i;
    input.setAttribute('aria-valuetext', p.date + ' ' + fmt.format(p.value));
    const dot = svg.querySelector('circle');
    dot.setAttribute('cx', x(p));
    dot.setAttribute('cy', y(p));
    const guide = svg.querySelector('line');
    guide.setAttribute('x1', x(p));
    guide.setAttribute('x2', x(p));
    guide.style.display = i === data.length - 1 ? 'none' : '';
  }
  function draw() {
    const w = plot.clientWidth, h = svg.clientHeight;
    const values = data.map(p => p.value);
    const lo = Math.min(...values), hi = Math.max(...values);
    const span = last.t - data[0].t;
    x = p => 5 + (w - 10) * (p.t - data[0].t) / span;
    y = p => hi === lo ? h / 2 : 10 + (h - 20) * (hi - p.value) / (hi - lo);
    const path = data.map(p => x(p).toFixed(2) + ',' + y(p).toFixed(2)).join(' L');
    svg.innerHTML = '<defs><linearGradient id="' + fade + '" x2="0" y2="1">' +
      '<stop stop-color="currentColor" stop-opacity=".2"/><stop offset="1" stop-color="currentColor" stop-opacity="0"/>' +
      '</linearGradient></defs>' +
      [0.2,0.5,0.8].map(r => `<path d="M0 ${r*h}H${w}" stroke="var(--line)" stroke-dasharray="3 5"/>`).join('') +
      `<path fill="url(#${fade})" d="M${path} V${h} H5Z"/><path d="M${path}" fill="none" stroke="currentColor" ` +
      `stroke-linejoin="round" stroke-width="2.3"/><line y2="${h}" stroke="var(--muted)"/><circle r="4" fill="currentColor"/>`;
    labels.replaceChildren();
    const n = Math.min(data.length, Math.max(2, Math.floor(w / 100)));
    for (let i = 0; i < n; i++) {
      const tick = document.createElement('span');
      const day = new Date(data[0].t + span * i / (n - 1)).toISOString();
      tick.textContent = span > 310 * 86400000 ? day.slice(0, 7) : day.slice(5, 10);
      labels.append(tick);
    }
    inspect(data.length - 1);
  }
  buttons.forEach(btn => {
    const subset = points.filter(p => p.t >= start(btn.dataset.period));
    btn.disabled = subset.length < 2;
    btn.onclick = () => {
      buttons.forEach(b => b.setAttribute('aria-pressed', b === btn));
      data = subset;
      input.max = data.length - 1;
      draw();
    };
  });
  (buttons.find(b => b.dataset.period === 'month' && !b.disabled) ?? buttons.at(-1)).click();
  new ResizeObserver(draw).observe(plot);
  input.oninput = () => inspect(input.valueAsNumber);
  function pointAt(e) {
    const px = e.clientX - plot.getBoundingClientRect().left;
    let index = 0;
    data.forEach((p,i) => { if (Math.abs(x(p) - px) < Math.abs(x(data[index]) - px)) index = i; });
    inspect(index);
  }
  plot.addEventListener('pointerdown', pointAt);
  plot.addEventListener('pointermove', pointAt);
  plot.onpointerleave = e => { if (e.pointerType === 'mouse') inspect(data.length - 1); };
})();
