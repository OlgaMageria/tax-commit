const $ = (s) => document.querySelector(s);
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const STATUS = { none: 'Nothing due', paid: 'Paid', upcoming: 'Upcoming', overdue: 'Overdue' };
const RATE_LABEL = { EP: '5% of income', VZ: '1% of income', ESV: '22% of min. wage' };
const EDIT = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/></svg>';
const DEL = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/></svg>';

const now = new Date();
const state = { year: now.getFullYear(), month: now.getMonth(), tax: 'EP', incomes: [], taxes: [], years: [] };
const VIEWS = ['income', 'taxes', 'settings'];

const fmt = (n) => (n < 0 ? '−' : '') + Math.abs(n).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).replace(/,/g, ' ');
const dmy = (iso) => (iso ? iso.split('-').reverse().join('.') : '—');
const pad = (n) => String(n).padStart(2, '0');
const isoOf = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
// 'DD.MM.YYYY' -> 'YYYY-MM-DD', or '' if malformed or not a real date (e.g. 31.02)
const isoFromDmy = (s) => {
  const m = /^(\d{2})\.(\d{2})\.(\d{4})$/.exec(s.trim());
  return m && isoOf(new Date(m[3], m[2] - 1, m[1])) === `${m[3]}-${m[2]}-${m[1]}` ? `${m[3]}-${m[2]}-${m[1]}` : '';
};
// [1,2,3,6] -> '4 · Jan–Mar, Jun'; whole year -> '12'
const monthsText = (months) => {
  if (!months.length) return 'None';
  if (months.length === 12) return '12';
  const name = (m) => MONTHS[m - 1].slice(0, 3);
  const runs = [];
  for (const m of months) {
    const last = runs[runs.length - 1];
    if (last && last[1] === m - 1) last[1] = m; else runs.push([m, m]);
  }
  return `${months.length} · ` + runs.map(([a, b]) => (a === b ? name(a) : `${name(a)}–${name(b)}`)).join(', ');
};
const sum = (rows, k) => rows.reduce((a, r) => a + r[k], 0);
// Opens a pop-up under its field, moved up if it would not fit in the window
function popUnder(pop, field) {
  const place = () => {
    const r = field.getBoundingClientRect();
    pop.style.left = `${Math.max(8, Math.min(r.left, innerWidth - pop.offsetWidth - 8))}px`;
    pop.style.top = `${Math.max(8, Math.min(r.bottom + 6, innerHeight - pop.offsetHeight - 8))}px`;
  };
  pop.addEventListener('beforetoggle', place);
  pop.addEventListener('toggle', place); // size is known only once it is open
}

// DD.MM.YYYY text field + our own calendar: Safari's native one stays open after a date is chosen
document.querySelectorAll('.date-field').forEach((f) => {
  const text = f.querySelector('input');
  const pop = document.createElement('div');
  pop.popover = 'auto';
  pop.className = 'popup calendar';
  pop.setAttribute('role', 'group');
  pop.setAttribute('aria-label', 'Calendar');
  pop.innerHTML = `<div class="cal-head">
      <button type="button" data-step="-1" aria-label="Previous month"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15 18l-6-6 6-6"/></svg></button>
      <b aria-live="polite"></b>
      <button type="button" data-step="1" aria-label="Next month"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 18l6-6-6-6"/></svg></button>
    </div><div class="cal-grid"></div>`;
  f.closest('form').append(pop); // inside the dialog, otherwise it could not be clicked
  f.querySelector('.date-pick').popoverTargetElement = pop;
  popUnder(pop, f);

  let first; // 1st day of the month on screen
  const draw = () => {
    const y = first.getFullYear(), m = first.getMonth();
    const chosen = isoFromDmy(text.value), today = isoOf(new Date());
    pop.querySelector('b').textContent = `${MONTHS[m]} ${y}`;
    pop.querySelector('.cal-grid').innerHTML = ['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su'].map((d) => `<span>${d}</span>`).join('') +
      Array.from({ length: new Date(y, m + 1, 0).getDate() }, (_, i) => {
        const iso = isoOf(new Date(y, m, i + 1));
        const col = i ? '' : ` style="grid-column-start:${(first.getDay() + 6) % 7 + 1}"`;
        return `<button type="button" data-iso="${iso}"${col} aria-label="${dmy(iso)}" aria-pressed="${iso === chosen}"${iso === today ? ' aria-current="date"' : ''}>${i + 1}</button>`;
      }).join('');
  };
  pop.addEventListener('beforetoggle', (e) => {
    if (e.newState !== 'open') return;
    const [y, m] = (isoFromDmy(text.value) || isoOf(new Date())).split('-');
    first = new Date(y, m - 1, 1);
    draw();
  });
  pop.onclick = (e) => {
    const step = e.target.closest('[data-step]');
    const day = e.target.closest('[data-iso]');
    if (step) {
      first = new Date(first.getFullYear(), first.getMonth() + Number(step.dataset.step), 1);
      draw();
    }
    if (day) {
      const value = dmy(day.dataset.iso);
      const changed = value !== text.value;
      text.value = value;
      pop.hidePopover();
      if (changed) text.dispatchEvent(new Event('change')); // same date again must not replace a saved rate
    }
  };
});
const card = (label, value, sub = '', cls = '') =>
  `<div class="card ${cls}"><div class="label">${label}</div><div class="value">${value}</div>${sub ? `<div class="sub">${sub}</div>` : ''}</div>`;

async function api(path, method = 'GET', body) {
  const res = await fetch('/api/' + path, {
    method,
    headers: method === 'GET' ? {} : { 'Content-Type': 'application/json' },
    body: body && JSON.stringify(body),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || res.statusText);
  return data;
}

const run = (fn) => fn().catch((e) => alert(e.message));

function load() {
  const view = VIEWS.find((v) => location.hash === '#' + v) || 'income';
  for (const v of VIEWS) {
    $(`#${v}-view`).hidden = v !== view;
    $('#nav-' + v).classList.toggle('active', v === view);
    $('#nav-' + v).toggleAttribute('aria-current', v === view);
  }
  $('.year').hidden = view === 'settings';
  return run(async () => {
    state.years = await api('years');
    const ys = state.years.map((y) => y.year);
    if (!ys.includes(state.year)) state.year = Math.max(...ys);
    $('#year').textContent = state.year;
    $('#year-prev').disabled = state.year === ys[0];
    $('#year-next').disabled = state.year === ys[ys.length - 1];
    if (view === 'settings') {
      renderSettings();
    } else if (view === 'income') {
      state.incomes = await api(`incomes?year=${state.year}`);
      renderIncome();
    } else {
      state.taxes = await api(`taxes?year=${state.year}`);
      renderTaxes();
    }
  });
}

/* ---------- Income ---------- */
const monthOf = (r) => Number(r.date.slice(5, 7)) - 1;

function renderIncome() {
  const byMonth = MONTHS.map((_, i) => state.incomes.filter((r) => monthOf(r) === i));
  $('#months').innerHTML = MONTHS.map((m, i) => {
    const s = sum(byMonth[i], 'uah');
    return `<button type="button" data-month="${i}" aria-pressed="${i === state.month}"><b>${m.slice(0, 3)}</b><small>${s ? (s / 1000).toFixed(1) + 'k' : '—'}</small></button>`;
  }).join('');

  const rows = byMonth[state.month];
  const q = Math.floor(state.month / 3);
  const mUah = sum(rows, 'uah');
  const mUsd = sum(rows, 'usd');
  $('#month-title').textContent = `${MONTHS[state.month]} ${state.year}`;
  $('#income-cards').innerHTML =
    card('Month total', '₴ ' + fmt(mUah), '$ ' + fmt(mUsd)) +
    card(`Q${q + 1} total`, '₴ ' + fmt(sum(byMonth.slice(q * 3, q * 3 + 3).flat(), 'uah')), `${MONTHS[q * 3].slice(0, 3)} – ${MONTHS[q * 3 + 2].slice(0, 3)} ${state.year}`) +
    card('Year total', '₴ ' + fmt(sum(state.incomes, 'uah')), `${state.incomes.length} payments received`) +
    card('Set aside · ЄП 5% + ВЗ 1%', '₴ ' + fmt(mUah * 0.06), 'for this month', 'warm');

  $('#income-rows').innerHTML = rows.length
    ? rows.map((r) => `<tr>
        <td class="mono">${dmy(r.date)}</td>
        <td class="num mono">${fmt(r.usd)}</td>
        <td class="num mono muted">${r.rate.toFixed(4)}</td>
        <td class="num mono">${fmt(r.uah)}</td>
        <td class="actions"><div class="row-actions">
          <button type="button" data-edit="${r.id}" aria-label="Edit income ${dmy(r.date)}">${EDIT}</button>
          <button type="button" class="del" data-del="${r.id}" aria-label="Delete income ${dmy(r.date)}">${DEL}</button>
        </div></td></tr>`).join('')
    : `<tr><td colspan="5" class="empty">No income recorded for ${MONTHS[state.month]} ${state.year}.</td></tr>`;
  $('#t-usd').textContent = fmt(mUsd);
  $('#t-uah').textContent = fmt(mUah);
}

$('#months').onclick = (e) => {
  const b = e.target.closest('[data-month]');
  if (b) { state.month = Number(b.dataset.month); renderIncome(); }
};

$('#income-rows').onclick = (e) => {
  const edit = e.target.closest('[data-edit]');
  const del = e.target.closest('[data-del]');
  if (edit) openIncome(state.incomes.find((r) => r.id === Number(edit.dataset.edit)));
  if (del) {
    const r = state.incomes.find((x) => x.id === Number(del.dataset.del));
    if (confirm(`Delete income of ${dmy(r.date)} ($ ${fmt(r.usd)})?`)) run(() => api(`incomes/${r.id}`, 'DELETE').then(load));
  }
};

const incDlg = $('#income-dialog');
const incForm = $('#income-form');
const F = incForm.elements;
let editingIncome = null;
let rateReq = 0;

function setRateStatus(cls, text) {
  const el = $('#rate-status');
  el.className = 'pill ' + cls;
  el.textContent = text;
  el.hidden = !text;
}

function updatePreview() {
  const v = Math.round(Number(F.usd.value) * Number(F.rate.value) * 100) / 100;
  $('#uah-preview').textContent = '₴ ' + fmt(v || 0);
}

async function fetchRate() {
  const id = ++rateReq;
  const d = isoFromDmy(F.date.value);
  if (!d) return;
  setRateStatus('', 'fetching…');
  $('#income-error').textContent = '';
  try {
    const { rate } = await api(`rate?date=${d}`);
    if (id !== rateReq) return; // a newer date was picked meanwhile
    F.rate.value = rate;
    setRateStatus('ok', `NBU · ${dmy(d)}`);
    updatePreview();
  } catch (e) {
    if (id !== rateReq) return;
    setRateStatus('err', 'not fetched');
    $('#income-error').textContent = e.message + ' — you can type the rate manually.';
  }
}

function openIncome(r) {
  editingIncome = r || null;
  $('#income-dialog-title').textContent = r ? 'Edit income' : 'Add income';
  const thisMonth = state.year === now.getFullYear() && state.month === now.getMonth();
  F.date.value = dmy(r ? r.date : thisMonth ? isoOf(new Date()) : `${state.year}-${pad(state.month + 1)}-01`);
  F.usd.value = r ? r.usd : '';
  F.rate.value = r ? r.rate : '';
  $('#income-error').textContent = '';
  setRateStatus(r ? 'ok' : '', r ? 'saved rate' : '');
  if (!r) fetchRate();
  updatePreview();
  incDlg.showModal();
}

$('#add-income').onclick = () => openIncome();
F.date.addEventListener('change', fetchRate);
F.usd.addEventListener('input', updatePreview);
F.rate.addEventListener('input', () => { setRateStatus('', 'manual'); updatePreview(); });

incForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const body = { date: isoFromDmy(F.date.value), usd: F.usd.value, rate: F.rate.value };
  if (!body.date) { $('#income-error').textContent = 'Date must be a real date in DD.MM.YYYY format.'; return; }
  try {
    await api(editingIncome ? `incomes/${editingIncome.id}` : 'incomes', editingIncome ? 'PUT' : 'POST', body);
    incDlg.close();
    state.year = Number(body.date.slice(0, 4));
    state.month = Number(body.date.slice(5, 7)) - 1;
    load();
  } catch (err) {
    $('#income-error').textContent = err.message;
  }
});

/* ---------- Taxes ---------- */
function formula(t) {
  if (t.code === 'ESV') {
    return `Fixed: 22% × minimum wage = ${fmt(t.esv_month)} ₴ per month, charged for the months chosen in Settings.\nDue: 19th of the month after the quarter; if that is a Saturday or Sunday — the next Monday.`;
  }
  const pct = t.code === 'EP' ? '5%' : '1%';
  return `Quarter accrual = round(income from 1 Jan to quarter end × ${pct} − accruals of earlier quarters, 2).\n` +
    'Due: fixed every year — 20.05, 19.08, 19.11, and 19.02 of the next year for the 4th quarter.';
}

function renderTaxes() {
  const t = state.taxes.find((x) => x.code === state.tax);
  $('#tax-tabs').innerHTML = state.taxes.map((x) => `
    <button type="button" data-tax="${x.code}" aria-pressed="${x.code === state.tax}">
      <span class="top"><b>${x.short}</b><span class="dim">${RATE_LABEL[x.code]}</span></span>
      <span class="dim">${x.name}</span>
      <span class="bal">₴ ${fmt(x.balance)}</span>
      <span class="dim">balance · ${x.next_due ? 'next due ' + dmy(x.next_due) : 'nothing due'}</span>
    </button>`).join('');

  $('#tax-eyebrow').textContent = `${t.short} · ${state.year}`;
  $('#tax-title').textContent = t.name;
  $('#tax-cards').innerHTML =
    card('Accrued', '₴ ' + fmt(t.accrued)) +
    card('Paid', '₴ ' + fmt(t.paid)) +
    card('Balance (paid − accrued)', '₴ ' + fmt(t.balance), t.balance < 0 ? 'owed' : t.balance > 0 ? 'overpaid' : 'settled', t.balance < 0 ? 'bad' : 'good');

  const esv = t.code === 'ESV';
  $('#base-label').textContent = esv ? 'Months' : 'Income, UAH';
  $('#quarter-rows').innerHTML = t.quarters.map((q) => `<tr>
      <th scope="row">${q.q}-й квартал</th>
      <td class="num mono muted">${esv ? q.months + ' × ' + fmt(t.esv_month) : fmt(q.income)}</td>
      <td class="num mono">${fmt(q.accrued)}</td>
      <td class="num mono">${dmy(q.due)}</td>
      <td class="num mono">${q.paid ? fmt(q.paid) : '—'}</td>
      <td><span class="badge ${q.status}">${STATUS[q.status]}</span></td></tr>`).join('');
  $('#t-base').textContent = esv ? sum(t.quarters, 'months') : fmt(sum(t.quarters, 'income'));
  $('#t-acc').textContent = fmt(t.accrued);
  $('#t-paid').textContent = fmt(t.paid);

  $('#payment-rows').innerHTML = t.payments.length
    ? t.payments.map((p) => `<li>
        <span class="mono muted">${dmy(p.date)}</span>
        <span class="amt mono">₴ ${fmt(p.amount)}</span>
        <span class="row-actions">
          <button type="button" data-pedit="${p.id}" aria-label="Edit payment ${dmy(p.date)}">${EDIT}</button>
          <button type="button" class="del" data-pdel="${p.id}" aria-label="Delete payment ${dmy(p.date)}">${DEL}</button>
        </span></li>`).join('')
    : `<li class="empty">No payments recorded for ${state.year}.</li>`;
  $('#formula').textContent = formula(t);
}

$('#tax-tabs').onclick = (e) => {
  const b = e.target.closest('[data-tax]');
  if (b) { state.tax = b.dataset.tax; renderTaxes(); }
};

const payDlg = $('#payment-dialog');
const payForm = $('#payment-form');
const P = payForm.elements;
let editingPayment = null;

function openPayment(p) {
  editingPayment = p || null;
  $('#payment-dialog-title').textContent = p ? 'Edit payment' : 'Add payment';
  P.tax.value = state.tax;
  P.date.value = dmy(p ? p.date : isoOf(new Date()));
  P.amount.value = p ? p.amount : '';
  $('#payment-year-note').textContent = `Counts toward ${state.year} taxes.`;
  $('#payment-error').textContent = '';
  payDlg.showModal();
}

$('#add-payment').onclick = () => openPayment();
$('#payment-rows').onclick = (e) => {
  const t = state.taxes.find((x) => x.code === state.tax);
  const edit = e.target.closest('[data-pedit]');
  const del = e.target.closest('[data-pdel]');
  if (edit) openPayment(t.payments.find((p) => p.id === Number(edit.dataset.pedit)));
  if (del) {
    const p = t.payments.find((x) => x.id === Number(del.dataset.pdel));
    if (confirm(`Delete ${t.short} payment of ${dmy(p.date)} (₴ ${fmt(p.amount)})?`)) run(() => api(`payments/${p.id}`, 'DELETE').then(load));
  }
};

payForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const body = { tax: P.tax.value, year: state.year, date: isoFromDmy(P.date.value), amount: P.amount.value };
  if (!body.date) { $('#payment-error').textContent = 'Date must be a real date in DD.MM.YYYY format.'; return; }
  try {
    await api(editingPayment ? `payments/${editingPayment.id}` : 'payments', editingPayment ? 'PUT' : 'POST', body);
    payDlg.close();
    state.tax = body.tax;
    load();
  } catch (err) {
    $('#payment-error').textContent = err.message;
  }
});

/* ---------- Settings: years ---------- */
function renderSettings() {
  $('#year-rows').innerHTML = state.years.map((y) => `<tr>
      <td class="mono">${y.year}</td>
      <td class="num mono">${fmt(y.min_wage)}</td>
      <td class="num mono">${fmt(y.esv_month)}</td>
      <td class="mono">${monthsText(y.esv_months)}</td>
      <td class="actions"><div class="row-actions">
        <button type="button" data-yedit="${y.year}" aria-label="Edit ${y.year}">${EDIT}</button>
        ${state.years.length > 1 ? `<button type="button" class="del" data-ydel="${y.year}" aria-label="Delete ${y.year}">${DEL}</button>` : ''}
      </div></td></tr>`).join('');
}

const yearDlg = $('#year-dialog');
const yearForm = $('#year-form');
const Y = yearForm.elements;
const picker = $('#month-picker');
let esvMonths = new Set();

function updateEsvPreview() {
  const perMonth = Math.round(Number(Y.min_wage.value) * 22) / 100 || 0;
  $('#esv-preview').textContent = '₴ ' + fmt(perMonth);
  $('#esv-year-preview').textContent = '₴ ' + fmt(perMonth * esvMonths.size);
}

const chosenMonths = () => [...esvMonths].sort((a, b) => a - b);

function setEsvMonths(months) {
  esvMonths = new Set(months);
  document.querySelectorAll('#month-grid button').forEach((b) => b.setAttribute('aria-pressed', esvMonths.has(Number(b.dataset.m))));
  $('#esv-months-text').textContent = monthsText(chosenMonths());
  updateEsvPreview();
}

$('#month-grid').innerHTML = MONTHS.map((m, i) =>
  `<button type="button" data-m="${i + 1}" aria-label="${m}">${m.slice(0, 3)}</button>`).join('');
$('#month-grid').onclick = (e) => {
  const b = e.target.closest('[data-m]');
  if (!b) return;
  const m = Number(b.dataset.m);
  setEsvMonths(esvMonths.has(m) ? chosenMonths().filter((x) => x !== m) : [...esvMonths, m]);
};
$('#months-all').onclick = () => setEsvMonths(MONTHS.map((_, i) => i + 1));
$('#months-none').onclick = () => setEsvMonths([]);

popUnder(picker, $('#esv-months-field'));

function openYear(y) {
  $('#year-dialog-title').textContent = y ? `Edit ${y.year}` : 'Add year';
  Y.year.value = y ? y.year : Math.max(...state.years.map((x) => x.year)) + 1;
  Y.year.readOnly = !!y;
  Y.min_wage.value = y ? y.min_wage : '';
  $('#year-error').textContent = '';
  setEsvMonths(y ? y.esv_months : MONTHS.map((_, i) => i + 1));
  yearDlg.showModal();
  Y.min_wage.focus();
}

$('#add-year').onclick = () => openYear();
$('#year-rows').onclick = (e) => {
  const edit = e.target.closest('[data-yedit]');
  const del = e.target.closest('[data-ydel]');
  if (edit) openYear(state.years.find((y) => y.year === Number(edit.dataset.yedit)));
  if (del) {
    const y = state.years.find((x) => x.year === Number(del.dataset.ydel));
    const records = y.incomes || y.payments
      ? `This also deletes all its records: ${y.incomes} income(s) and ${y.payments} tax payment(s).`
      : 'It has no incomes or tax payments.';
    if (confirm(`Delete ${y.year}?\n\n${records}\nThis cannot be undone.`)) run(() => api(`years/${y.year}`, 'DELETE').then(load));
  }
};
Y.min_wage.addEventListener('input', updateEsvPreview);

yearForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const year = Number(Y.year.value);
  const exists = state.years.some((y) => y.year === year);
  if (exists && !Y.year.readOnly && !confirm(`${year} already exists. Replace its minimum wage and ЄСВ months?`)) return;
  try {
    await api('years', 'POST', { year, min_wage: Y.min_wage.value, esv_months: chosenMonths() });
    yearDlg.close();
    state.year = year; // jump to the new year everywhere
    load();
  } catch (err) {
    $('#year-error').textContent = err.message;
  }
});

/* ---------- Shared ---------- */
document.querySelectorAll('dialog .close').forEach((b) => { b.onclick = () => b.closest('dialog').close(); });
const stepYear = (d) => {
  const ys = state.years.map((y) => y.year);
  state.year = ys[ys.indexOf(state.year) + d] ?? state.year;
  load();
};
$('#year-prev').onclick = () => stepYear(-1);
$('#year-next').onclick = () => stepYear(1);
window.addEventListener('hashchange', load);
load();
