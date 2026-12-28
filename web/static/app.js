'use strict';
const $ = (s) => document.querySelector(s);
const app = $('#app'),
  modal = $('#modal');
const esc = (value) =>
  String(value ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
const cash = (n) =>
  n == null
    ? 'Unknown'
    : (n / 100).toLocaleString('en-US', {
        style: 'currency',
        currency: 'USD',
        minimumFractionDigits: n % 100 ? 2 : 0,
      });
const num = (n) => (n == null ? 'Unknown' : n.toLocaleString('en-US'));
const names = {
  monthly_with_tax: 'Monthly incl. tax',
  due_at_signing: 'Due at signing',
  months: 'Term (months)',
  annual_miles: 'Miles per year',
  first_payment_included: 'First payment included',
  refundable_in_due: 'Refundable deposit',
  other_required_costs: 'Other required costs',
  selling_price: 'Selling price',
  taxes: 'Taxes',
  fees: 'Fees',
  addons: 'Add-ons',
  unapplied_credits: 'Unapplied credits',
  quoted_otd: 'Quoted out-the-door',
  scheduled: 'Scheduled cost',
  effective_monthly: 'Effective monthly',
  itemized_otd: 'Itemized out-the-door',
  max_monthly: 'Monthly ceiling',
  max_due: 'Cash due ceiling',
  min_annual_miles: 'Minimum miles/year',
  max_otd: 'Out-the-door ceiling',
};
const keys = { lease: Object.keys(names).slice(0, 7), purchase: Object.keys(names).slice(7, 13) };
const limits = { lease: ['max_monthly', 'max_due', 'min_annual_miles'], purchase: ['max_otd'] };
const whole = (k) => ['months', 'annual_miles', 'min_annual_miles'].includes(k);
const format = (k, v) =>
  v == null ? 'Unknown' : typeof v === 'boolean' ? (v ? 'Yes' : 'No') : whole(k) ? num(v) : cash(v);
const icons = {
  star: 'M12 3c1 6 3 8 9 9-6 1-8 3-9 9-1-6-3-8-9-9 6-1 8-3 9-9ZM20 2v5m-2.5-2.5h5',
  arrow: 'M4 12h16m-7-7 7 7-7 7',
  page: 'M5 3h10l4 4v14H5zM9 11h6M9 15h6',
  lock: 'M5 10h14v11H5zM8 10V7a4 4 0 1 1 8 0v3m-4 4v3',
  car: 'M3 16V11l3-6h12l3 6v5H3ZM3 11h18M6 13.5h2m8 0h2M5 16v3m14-3v3',
  history: 'M3 11a9 9 0 1 1 2 7M3 5v6h6m3-4v6l3 2',
  plus: 'M12 4v16M4 12h16',
  close: 'M5 5l14 14M5 19 19 5',
  send: 'M12 20V4m-7 7 7-7 7 7',
  check: 'm4 12 5 5L20 6',
};
const icon = (name) =>
  `<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[name]}"/></svg>`;
const btn = (label, action, cls = 'secondary') =>
  `<button type="button" class="${cls}" data-do="${action}">${label}</button>`;
let state,
  busy = false,
  tab = 'offer',
  queued = null;
const notes = new Map(),
  questions = new Map();
const key = () => `${state.thread}:${state.version}`;
const current = () => state.threads.find((t) => t.thread_id === state.thread);
const scope = (t) => `${t.label} · ${t.dealer} · ${t.vehicle_id}`;
const selected = (yes) => (yes ? ' selected' : '');
function error(text) {
  const alert = modal.open ? $('#modalError') : $('#alert');
  alert.textContent = text;
  alert.hidden = false;
  if (!modal.open)
    alert.onclick = () => {
      alert.hidden = true;
    };
  if (modal.open) alert.scrollIntoView({ block: 'nearest' });
}
function showModal(title, body) {
  modal.innerHTML = `<div class="row"><h2 id="modalTitle">${esc(title)}</h2><button class="square" data-do="close" aria-label="Close">${icon('close')}</button></div><div id="modalError" role="alert" hidden></div>${body}`;
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
}
async function command(op, args = {}, progress = 'Updating workspace…') {
  if (busy) {
    if (op === 'select') queued = args;
    return;
  }
  busy = true;
  document.body.classList.add('busy');
  $('#alert').hidden = true;
  const status = $('#status');
  status.textContent = progress;
  status.hidden = false;
  if ($('#modalError')) $('#modalError').hidden = true;
  if (modal.open) modal.append(status);
  try {
    const r = await fetch('/work', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Workspace': 'local' },
      body: JSON.stringify({ op, token: state?.token, ...args }),
    });
    const data = await r.json();
    if (!r.ok) throw Error(data.error || 'Please reopen the workspace.');
    state = data;
    if (queued) return;
    modal.close();
    if (op === 'delete_case') {
      modal.replaceChildren();
      const removed = new Set(args.confirmed_threads.map(([id]) => String(id)));
      for (const cache of [notes, questions]) {
        for (const k of cache.keys()) if (removed.has(k.split(':')[0])) cache.delete(k);
      }
      if (state.thread) {
        // Keep any edits in a different case's unconfirmed reply intact.
        for (const option of document.querySelectorAll('#thread option')) {
          if (removed.has(option.value)) option.remove();
        }
      } else {
        tab = 'offer';
        render();
        window.scrollTo(0, 0);
      }
      if (state.threads.length) library();
      return;
    }
    if (op === 'select' || op === 'demo' || op === 'commit') tab = 'offer';
    if (op === 'advise' || op === 'answer') tab = 'chat';
    render();
    if (state.intake) confirmIntake();
    if (op === 'demo' || op === 'commit' || op === 'select') window.scrollTo(0, 0);
    if (tab === 'chat' && matchMedia('(max-width: 800px)').matches) window.scrollTo(0, 0);
  } catch (e) {
    if (op === 'select' && !queued) {
      // Never leave a new dealer selected above an older, actionable draft.
      modal.close();
      app.innerHTML =
        '<p>Selection unavailable. <a href="/">Reload the current workspace</a> before continuing.</p>';
      state = null;
    }
    error(e.message || 'Cannot reach the local workspace. Reload to retry.');
  } finally {
    status.hidden = true;
    document.body.append(status);
    document.body.classList.remove('busy');
    busy = false;
    if (queued) {
      const target = queued;
      queued = null;
      command('select', target);
    }
  }
}
function demos() {
  return `<div class="samples">${[
    ['lease', 'SUV lease', 'A lower payment, but more cash upfront'],
    ['purchase', 'Sedan purchase', 'A discount with new add-ons'],
  ]
    .map(
      ([k, title, copy]) =>
        `<button data-do="demo-${k}"><span class="tile">${icon(k === 'lease' ? 'car' : 'page')}</span><span><strong>${title}</strong><small>${copy}</small></span>${icon('arrow')}</button>`,
    )
    .join('')}</div>`;
}
function landing() {
  return `<section class="hero"><div><div class="eyebrow">Buyer workspace</div><h1>Know what your<br>offer really costs.</h1><p>Compare dealer quotes, see what changed and prepare your next move. You decide what happens next.</p><div class="actions">${btn(icon('page') + ' Paste quote', 'paste', 'primary')}${btn('Enter terms', 'manual')}</div></div><img src="/drive.svg" alt=""></section>
  <div class="row samplehead"><h2>Try a sample negotiation</h2><span class="badge">Simulation only</span></div>${demos()}
  <p class="foot">${icon('lock')} Saved locally on this device. No messages are sent to dealers.</p>`;
}
function library() {
  const cases = new Map();
  for (const thread of state.threads) {
    if (!cases.has(thread.case_id)) cases.set(thread.case_id, []);
    cases.get(thread.case_id).push(thread);
  }
  const rows = Array.from(
    cases,
    ([id, threads]) =>
      `<section class="caseGroup">
      <div class="row"><strong>#${id} · ${esc(threads[0].label)}</strong>
      ${btn('Delete case', 'delete-' + id, 'link danger')}</div>
      ${threads.map((t) => `<button class="case" data-do="thread-${t.thread_id}"><span><strong>${esc(t.dealer)} · ${esc(t.vehicle_id)}</strong><small>${t.kind} · ${t.versions} quote${t.versions === 1 ? '' : 's'} · ${t.mode} · Thread #${t.thread_id}</small></span>${icon('arrow')}</button>`).join('')}
    </section>`,
  ).join('');
  showModal(
    'Shopping cases',
    `<div class="caseList">${rows || '<p>No saved cases yet.</p>'}</div><h3>Start a new case</h3><div class="actions">${btn('Paste quote', 'paste', 'primary')}${btn('Enter terms', 'manual')}</div><h3>New simulation</h3>${demos()}`,
  );
}
function reviewDeletion(id) {
  const threads = state.threads.filter((t) => t.case_id === id);
  showModal(
    `Delete case #${id}?`,
    `<p><strong>${esc(threads[0].label)}</strong></p>
     <ul>${threads.map((t) => `<li>${esc(t.dealer)} · ${esc(t.vehicle_id)} · ${t.kind} · ${t.versions} quote${t.versions === 1 ? '' : 's'}</li>`).join('')}</ul>
     <p>This removes the entire case, including its private limits, quotes, evidence, drafts and messages. This cannot be undone.</p>
     <div class="actions">${btn('Cancel', 'library')}${btn('Permanently delete case', 'erase', 'danger')}</div>`,
  );
  modal.querySelector('[data-do=library]').focus();
  modal.querySelector('[data-do=erase]').onclick = () => {
    command(
      'delete_case',
      { case_id: id, confirmed_threads: threads.map((t) => [t.thread_id, t.versions]) },
      'Deleting case…',
    );
  };
}
function applicationHeader(t) {
  const historical = state.version < t.versions;
  return `<section class="selection"><div><div class="row start"><span class="eyebrow">${t.kind} · Case ${t.case_id}</span><span class="badge">${t.mode === 'simulation' ? 'Simulation only' : 'Manual case'}</span>${historical ? '<span class="warning">Historical</span>' : ''}</div><h1>${esc(t.label)}</h1><p>${esc(t.dealer)} <span> / </span> ${esc(t.vehicle_id)}</p></div>
  <div class="actions"><label class="sr" for="thread">Case and dealer</label><select id="thread">${state.threads.map((x) => `<option value="${x.thread_id}"${selected(x.thread_id === state.thread)}>#${x.thread_id} ${esc(scope(x))}</option>`).join('')}</select><select id="version" aria-label="Quote version">${Array.from(
    { length: t.versions },
    (_, i) =>
      `<option value="${i + 1}"${selected(i + 1 === state.version)}>Quote ${i + 1}${i + 1 === t.versions ? ' · Latest' : ''}</option>`,
  )
    .reverse()
    .join('')}</select></div></section>
  <div class="tabs">${btn('Offer', 'offer', tab === 'offer' ? 'active' : '')}${btn('Assistant', 'chat', tab === 'chat' ? 'active' : '')}</div>`;
}
function comparison(t) {
  const q = state.quotes.at(-1),
    old = state.quotes.at(-2),
    report = state.reports.at(-1),
    prior = state.reports.at(-2);
  const cost = report.cost,
    lease = t.kind === 'lease';
  const total = lease ? 'scheduled' : 'itemized_otd',
    delta = state.changes[total];
  const summary =
    delta != null
      ? delta === 0
        ? 'No change'
        : `${cash(Math.abs(delta))} ${delta > 0 ? 'higher' : 'lower'}`
      : !old
        ? 'First quote'
        : 'Not comparable';
  const rows = lease
    ? [
        'monthly_with_tax',
        'due_at_signing',
        'months',
        'annual_miles',
        'effective_monthly',
        'scheduled',
      ]
    : [...keys.purchase, 'itemized_otd'];
  const table = rows
    .map((k) => {
      const prev = old?.[k] ?? prior?.cost[k],
        now = q[k] ?? cost[k];
      const change = state.changes[k];
      const higherCost = k === 'unapplied_credits' ? change < 0 : change > 0;
      const cls = change && !whole(k) ? (higherCost ? 'up' : 'down') : '';
      return `<tr><th scope="row">${names[k]}</th>${old ? `<td>${format(k, prev)}</td>` : ''}<td>${format(k, now)}</td>${old ? `<td class="${cls}">${change ? `${change > 0 ? '+' : '−'}${format(k, Math.abs(change))}` : change === 0 ? 'Same' : '—'}</td>` : ''}</tr>`;
    })
    .join('');
  let formula = '';
  if (cost.scheduled != null)
    formula = `${cash(q.due_at_signing)} at signing − ${cash(q.refundable_in_due)} refundable + ${q.months - Number(q.first_payment_included)} × ${cash(q.monthly_with_tax)} + ${cash(q.other_required_costs)} other costs = ${cash(cost.scheduled)}. ${q.first_payment_included ? 'The first installment is already included at signing.' : 'The first installment is separate.'}`;
  if (cost.itemized_otd != null)
    formula = `${cash(q.selling_price)} price + ${cash(q.taxes)} tax + ${cash(q.fees)} fees + ${cash(q.addons)} add-ons − ${cash(q.unapplied_credits)} credits = ${cash(cost.itemized_otd)}.`;
  if (report.signing?.status === 'unitemized')
    formula += ' ' + cash(report.signing.difference) + ' due at signing is still unitemized.';
  const limitRows = Object.entries(report.limits)
    .map(
      ([k, status]) =>
        `<p>${names[k]} · ${format(k, state.limits[k])} <b class="${status === 'within' ? 'down' : 'up'}">${esc(status)}</b></p>`,
    )
    .join('');
  const editable =
    t.status === 'open' && t.mode === 'manual' && state.version === t.versions && !state.pending;
  return `<section class="card offer"><div class="row pad"><h2>Offer comparison</h2>${btn(icon('history') + ' History', 'history', 'link')}</div>
    <div class="metric"><div><small>${names[total]}</small><strong>${cash(cost[total])}</strong></div><div class="right"><span class="chip ${delta > 0 ? 'loss' : delta < 0 ? 'gain' : ''}">${summary}</span>${old ? `<small>vs. quote ${state.version - 1}</small>` : ''}</div></div>
    ${cost.missing || cost.blocked || cost.otd_difference || report.vs_previous?.warning ? `<div class="inset"><div class="warning">${esc(insight())}</div></div>` : ''}
    <table><thead><tr><th>Terms</th>${old ? '<th>Prior</th>' : ''}<th>Quote ${state.version}</th>${old ? '<th>Change</th>' : ''}</tr></thead><tbody>${table}</tbody></table>
    <div class="inset">${limitRows ? `<div class="limit">${icon('lock')}<div>${limitRows}</div></div>` : ''}
    ${formula ? `<details id="math"><summary>Show calculation</summary><p>${formula}</p></details>` : ''}
    <details><summary>Source terms · Quote ${state.version}</summary>${keys[t.kind].map((k) => `<div class="source"><span>${names[k]} · ${format(k, q[k])}</span><small>${esc(state.sources[k] || (q[k] == null ? 'Not provided' : 'Confirmed input'))}</small></div>`).join('')}</details>
    ${editable ? `<div class="actions compact">${btn('+ Add revision', 'revision')}${btn('Add alternative', 'alternative', 'link')}</div>` : ''}</div></section>`;
}
function insight() {
  const r = state.reports.at(-1),
    d = r.vs_previous,
    c = r.cost;
  if (c.missing)
    return (
      (!d ? 'This is the first quote. ' : '') +
      'Still needed: ' +
      c.missing.map((k) => names[k] || k).join(', ') +
      '. Only confirmed values are used.'
    );
  if (c.blocked) return c.blocked;
  if (c.otd_difference)
    return `The dealer’s total is ${cash(Math.abs(c.otd_difference))} ${c.otd_difference > 0 ? 'above' : 'below'} the itemized price. Ask for a corrected breakdown.`;
  if (!d)
    return 'This is the first confirmed quote in this thread. Add a revision to compare costs.';
  if (d.unmatched_or_unknown)
    return 'Check the lease duration and mileage. The two offers cannot be compared on equal terms.';
  if (d.blocked || d.warning) return d.blocked || d.warning;
  if (d.monthly_change < 0 && d.scheduled_change > 0 && d.upfront_change > 0)
    return `The payment dropped ${cash(-d.monthly_change)} a month, but you’d pay ${cash(d.upfront_change)} more at signing. That makes the lease ${cash(d.scheduled_change)} more expensive overall.`;
  const change = d.scheduled_change ?? d.itemized_otd_change;
  return change === 0
    ? 'The total is unchanged. Check the individual terms for differences.'
    : `Compared with the prior quote, the ${c.scheduled != null ? 'scheduled cost' : 'out-the-door price'} is ${cash(Math.abs(change))} ${change > 0 ? 'higher' : 'lower'}.`;
}
function historyModal() {
  showModal(
    'Thread history',
    `<p>${esc(scope(current()))}</p><h3>Confirmed versions</h3><div class="actions">${Array.from({ length: current().versions }, (_, i) => btn(`Quote ${i + 1}`, `version-${i + 1}`, state.version === i + 1 ? 'primary' : 'secondary')).join('')}</div><h3>Saved drafts</h3>${state.drafts.map((d) => `<blockquote><small>Draft ${d.id} · ${d.consumed_at ? 'Simulated' : 'Saved only'}</small>${esc(d.body)}</blockquote>`).join('') || '<p>No saved drafts.</p>'}<h3>Messages</h3>${state.messages.map((m) => `<blockquote><small>${esc(m.author)} · ${esc(m.origin)}${m.pending ? ' · Pending review' : ''}</small>${esc(m.body)}</blockquote>`).join('') || '<p>No exchanges yet.</p>'}`,
  );
}
