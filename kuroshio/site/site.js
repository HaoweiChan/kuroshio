const compare = new Intl.Collator(undefined, {numeric: true});
function order(a, b) {
  const parse = value => Number(value.replaceAll(',', '').replace('−', '-').replace(/%$/, ''));
  const n = parse(a), m = parse(b);
  if (a === '' || b === '') return Number(b === '') - Number(a === '');
  return Number.isFinite(n) && Number.isFinite(m) ? n - m : compare.compare(a, b);
}
function sortTable(th) {
  const table = th.closest('table'), body = table.tBodies[0];
  const asc = th.getAttribute('aria-sort') !== 'ascending';
  table.querySelectorAll('th').forEach(h => h.removeAttribute('aria-sort'));
  th.setAttribute('aria-sort', asc ? 'ascending' : 'descending');
  const value = row => {
    const cell = row.cells[th.cellIndex];
    return cell?.dataset.v ?? cell?.textContent.trim() ?? '';
  };
  [...body.rows].sort((a,b) => order(value(a),value(b)) * (asc ? 1 : -1)).forEach(r => body.append(r));
}
function showEmpty(box, empty) {
  let message = box.querySelector('.empty-list');
  if (!message) {
    message = document.createElement('p');
    message.className = 'empty-list';
    message.textContent = document.body.dataset.empty;
    box.append(message);
  }
  message.hidden = !empty;
}
function chipFilter(btn, attr) {
  const bar = btn.parentNode;
  bar.querySelectorAll('.chip').forEach(c => c.setAttribute('aria-pressed', c === btn));
  if (bar.closest('.desk')) return updateDesk();
  const box = bar.closest('.panel');
  const rows = [...box.querySelectorAll('tbody tr')];
  rows.forEach(row => row.hidden = btn.dataset.v !== 'all' && row.dataset[attr] !== btn.dataset.v);
  showEmpty(box, !rows.some(r => !r.hidden));
}
document.querySelectorAll('th[data-sort]').forEach(th => {
  const button = document.createElement('button');
  button.textContent = th.textContent;
  th.replaceChildren(button);
  th.addEventListener('click', () => sortTable(th));
});
document.querySelectorAll('.tablebox').forEach(box => showEmpty(box, !box.querySelector('tbody tr')));
const more = document.querySelector('.more-cols');
if (more) more.onclick = () => {
  const compact = more.closest('.holdings').classList.toggle('compact');
  more.setAttribute('aria-expanded', !compact);
  [more.textContent,more.dataset.less] = [more.dataset.less,more.textContent];
};
const desk = document.querySelector('.desk');
function updateDesk() {
  const search = desk.querySelector('input');
  const sort = desk.querySelector('select');
  const dir = desk.querySelector('.direction');
  const filter = desk.querySelector('[aria-pressed=true].chip').dataset.v;
  const reader = desk.querySelector('.reader');
  const list = desk.querySelector('ul');
  const key = sort.value;
  const rows = [...list.children].sort((a,b) =>
    order(a.dataset[key], b.dataset[key]) * (dir.textContent === '↓' ? -1 : 1));
  rows.forEach(row => {
    row.hidden = (filter !== 'all' && row.dataset.r !== filter) ||
      !row.dataset.symbol.toLowerCase().includes(search.value.trim().toLowerCase());
    list.append(row);
  });
  const visible = rows.filter(r => !r.hidden);
  showEmpty(desk.querySelector('.library'), !visible.length);
  reader.hidden = !visible.length;
  reader.replaceChildren();
  if (!visible.length) return;
  function select(row, open) {
    rows.forEach(r => r.firstElementChild.setAttribute('aria-current', r === row));
    reader.replaceChildren(row.querySelector('template').content.cloneNode(true));
    reader.querySelector('.back').onclick = () => {
      desk.classList.remove('reading');
      row.firstElementChild.focus();
    };
    const next = reader.querySelector('.next');
    next.hidden = visible.length < 2;
    next.onclick = () => {
      const target = visible[(visible.indexOf(row)+1) % visible.length];
      select(target, true);
      target.scrollIntoView({block:'nearest'});
    };
    const tabs = reader.querySelectorAll('.ranges button');
    const copy = reader.querySelectorAll('.ranges ~ p');
    tabs.forEach((tab,i) => tab.onclick = () => {
      tabs.forEach((t,j) => { t.setAttribute('aria-pressed',j === i); copy[j].hidden = j !== i; });
    });
    desk.classList.toggle('reading',open);
    if (open && matchMedia('(max-width: 760px)').matches) reader.querySelector('.back').focus();
  }
  visible.forEach(row => row.firstElementChild.onclick = e => {
    if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    select(row,true);
  });
  select(visible.find(row => row.firstElementChild.getAttribute('aria-current') === 'true') || visible[0],false);
}
if (desk) {
  desk.querySelector('input').oninput = updateDesk;
  desk.querySelector('select').onchange = updateDesk;
  const dir = desk.querySelector('.direction');
  dir.onclick = () => { dir.textContent = dir.textContent === '↓' ? '↑' : '↓'; updateDesk(); };
  updateDesk();
}
const eye = document.querySelector('.eye');
if (eye) eye.onclick = () => {
  const hidden = document.querySelector('.overview').classList.toggle('masked');
  eye.setAttribute('aria-pressed', hidden);
};
const currentPage = document.querySelector('header nav .on');
if (currentPage) {
  currentPage.setAttribute('aria-current','page');
  currentPage.parentElement.scrollLeft = currentPage.offsetLeft - currentPage.parentElement.clientWidth / 2;
}
