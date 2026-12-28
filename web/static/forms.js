function field(k, v, detail = '') {
  const hint = detail ? `<small>${esc(detail)}</small>` : '';
  if (k === 'first_payment_included')
    return `<label>${names[k]}<select name="${k}"><option value="">Unknown</option><option value="true"${selected(v === true)}>Yes</option><option value="false"${selected(v === false)}>No</option></select>${hint}</label>`;
  const value = v == null ? '' : whole(k) ? v : (v / 100).toFixed(2);
  return `<label>${names[k]}${whole(k) ? '' : ' ($)'}<input inputmode="${whole(k) ? 'numeric' : 'decimal'}" autocomplete="off" name="${k}" value="${esc(value)}" placeholder="Unknown">${hint}</label>`;
}
function termFields(proposal) {
  return `<div class="grid">${keys[proposal.kind].map((k) => field(k, proposal.values[k], proposal.sources[k] || proposal.warnings[k])).join('')}</div>`;
}
function newOffer(mode = 'new', manual = false) {
  const t = current(),
    revision = mode === 'revision',
    kind = mode === 'new' ? 'lease' : t.kind;
  const title = {
    new: manual ? 'Enter terms' : 'Paste dealer quote',
    revision: 'Add a revision',
    vehicle: 'Add another vehicle',
    dealer: 'Add a dealer',
  }[mode];
  const input = (k, caption, value = '', locked = false) =>
    `<label>${caption}<input name="${k}" required maxlength="80" ${locked ? 'readonly' : ''} value="${esc(value)}"></label>`;
  showModal(
    title,
    `<form id="prepare" autocomplete="off">
    <input type="hidden" name="mode" value="${mode}">
    <div class="grid">${input('case', 'Shopping case', mode === 'new' ? 'My shopping case' : t.label, mode !== 'new')}${input('dealer', 'Dealer', mode === 'new' || mode === 'dealer' ? '' : t.dealer, mode === 'vehicle' || revision)}
    ${input('vehicle', 'Vehicle label or stock ID', revision ? t.vehicle_id : '', revision)}<label>Deal type<select id="kind" name="kind">${[
      'lease',
      'purchase',
    ]
      .filter((k) => !revision || k === kind)
      .map(
        (k) =>
          `<option value="${k}"${selected(k === kind)}>${k === 'lease' ? 'Lease' : 'Purchase'}</option>`,
      )
      .join('')}</select></label></div>
    ${mode === 'new' ? `<details><summary>Private limits (optional)</summary><div class="grid" id="limits">${limits[kind].map((k) => field(k)).join('')}</div></details>` : '<p>This thread uses the existing case limits.</p>'}
    ${manual ? '' : `<label>Redacted dealer text ${revision || mode !== 'new' ? '(optional)' : ''}<textarea maxlength="4000" name="text" rows="5" placeholder="Paste one offer, without personal details…" ${mode === 'new' ? 'required' : ''}></textarea></label>`}
    <p class="muted">${manual ? 'Enter the figures on the next screen.' : 'Only the pasted text goes to local LM Studio. If extraction fails you can enter terms manually.'} No quote is saved until you confirm.</p>
    <div class="actions">${btn('Cancel', 'close')}<button class="primary">${manual ? 'Continue' : 'Review terms'} ${icon('arrow')}</button></div>
  </form>`,
  );
}
function confirmIntake() {
  const i = state.intake;
  showModal(
    'Check the offer',
    `<p>${esc(i.case)} · ${esc(i.dealer)} · ${esc(i.vehicle.vehicle_id)}</p>${i.text ? `<blockquote>${esc(i.text)}</blockquote>` : ''}
  ${i.error ? `<p class="warning">${esc(i.error)}</p>` : ''}
  <form id="commit"><p>Enter dollars, not cents. Leave missing values blank. Use 0 only for a confirmed zero.</p>${termFields(i.proposal)}
  <p class="muted">Saving stores confirmed terms and short source excerpts in local, unencrypted SQLite.</p>
  <div class="actions">${btn('Cancel', 'close')}<button class="primary">Confirm and save quote</button></div></form>`,
  );
}
function replyFields(v) {
  const r = v.report;
  return `<div class="eyebrow">Unconfirmed reply</div><blockquote>${esc(v.text)}</blockquote>
    ${v.error ? `<p class="warning">${esc(v.error)}</p>` : ''}
    <form id="correct"><p>Check the sources. Use dollars, whole months and miles. Leave unknowns blank.</p>${termFields(v.proposal)}
    <div id="preview">${r ? `<div class="notice">Proposed ${v.proposal.kind === 'lease' ? 'scheduled cost' : 'itemized total'}: <b>${cash(r.cost.scheduled ?? r.cost.itemized_otd)}</b>${r.cost.missing ? ' · Still needed: ' + r.cost.missing.map((k) => names[k]).join(', ') : r.cost.otd_difference ? ' · Reconcile the quoted total before comparing.' : ''}</div>` : ''}</div>
    <div class="actions"><button id="update" class="primary" hidden>Update preview</button>${r ? btn('Confirm new quote', 'confirm', 'primary') : ''}${btn('Review later', 'cancel')}</div></form>`;
}
function marketPanel(market) {
  const target = market.target;
  const vehicle = target
    ? [target.year, target.make, target.model, target.trim, target.condition].join(' · ')
    : '';
  const pick = market.nomination;
  const recommendation = pick
    ? `Inspect #${pick.candidate} first. Check ${esc(pick.check.replaceAll('_', ' '))}.`
    : esc(market.reason);
  const rows = market.eligible
    .map(
      (x) =>
        `<p>#${x.id} ${esc(x.dealer)} · ${cash(x.asking_price_cents)}
      <small>Listing updated ${esc(x.listed_as_of.slice(0, 10))} · ${x.age_days} days old${x.verify_availability ? ' · Verify availability' : ''}</small></p>`,
    )
    .join('');
  const excluded = market.excluded.map((x) => `#${x.id}: ${esc(x.issues.join(', '))}`).join('; ');
  return `<details><summary>Market screen · ${market.eligible.length} eligible</summary>
    <p><strong>${esc(market.source)}</strong><br>${esc(vehicle)}</p>
    <p>${rows ? `Asking prices: ${cash(market.low_cents)} – ${cash(market.high_cents)}.` : ''} ${recommendation}</p>
    ${rows}${excluded ? `<p>Excluded: ${excluded}.</p>` : ''}<p>${esc(market.notice)}</p></details>`;
}
function assistant(t) {
  const v = state.view,
    advice = v?.advice,
    latest = t.versions === state.version,
    actionable = latest && t.status === 'open';
  const messages = notes.get(key()) || [];
  const draft = v?.step === 'draft',
    form = v?.step === 'terms',
    refusal = v?.step === 'refusal';
  const simulation = t.mode === 'simulation' && !state.messages.length;
  let section = '';
  if (form) section = replyFields(v);
  else if (refusal)
    section = `<div class="eyebrow">Simulated reply · no new quote</div><blockquote>${esc(v.text)}</blockquote><div class="actions">${btn('Acknowledge reply', 'acknowledge', 'primary')}${btn('Review later', 'cancel')}</div>`;
  else if (draft)
    section = `<div class="draft"><div class="row"><h3>Dealer draft</h3><small>Not sent</small></div><small>${esc(t.dealer)} · Quote ${state.version}</small><p>${esc(advice.draft)}</p>
    <div class="actions">${btn('Edit greeting', 'edit', 'link')}${btn('Save draft', 'save', 'link')}${btn('Discard', 'cancel', 'link')}</div></div>
    ${v.simulation ? `<button class="primary wide" data-do="simulate">Approve for simulation ${icon('arrow')}</button><small>One scripted reply. No dealer will be contacted.</small>` : '<small>Local draft only. No message will be sent.</small>'}`;
  else if (!actionable)
    section = `<p class="notice">${latest ? 'This case is not open.' : 'Historical quote. Return to the latest version to request a draft.'}</p>${!latest ? btn('View latest', `version-${t.versions}`) : ''}`;
  else if (state.pending)
    section = btn('Review pending reply ' + icon('arrow'), 'advise', 'primary wide');
  else if (!advice || advice.draft) {
    section = `${
      simulation
        ? `<details class="settings"><summary>Simulation settings</summary>
    <label>Scripted dealer response<select id="reply"><option value="revised">Revised terms</option><option value="firm">No further changes</option>${t.kind === 'purchase' ? '<option value="fixed-addons">Add-ons cannot be removed</option>' : ''}</select></label>
    <label class="check"><input type="checkbox" id="sample">Show synthetic market screen</label></details>`
        : ''
    }
    <button class="primary wide" data-do="advise">${simulation ? 'Draft counteroffer' : 'Recommend next move'} ${icon('arrow')}</button>`;
  }
  const market = v?.comparison;
  return `<section class="card assistant"><div class="row pad"><h2><span class="spark">${icon('star')}</span>Negotiation assistant</h2><small>Quote ${state.version}</small></div>
    <div class="conversation" aria-live="polite">
      ${v?.result ? `<p class="notice">${esc(v.result)}</p>` : ''}
      ${
        !form && !refusal
          ? `<div class="bubble"><div class="eyebrow">${advice ? `Private · ${esc(advice.action.replaceAll('_', ' '))}` : 'What changed'}</div><p>${esc(advice ? advice.explanation.replace(/max_due|max_monthly|max_otd|min_annual_miles/g, (k) => names[k].toLowerCase()) : insight())}</p>
        ${advice ? `<small>${esc(advice.selection.replaceAll('_', ' '))} · ${esc(v.market)}</small>` : `${state.reports.at(-1).cost.scheduled != null || state.reports.at(-1).cost.itemized_otd != null ? btn('Show calculation', 'math', 'link') : btn('View source terms', 'sources', 'link')}`}</div>`
          : ''
      }
      ${market ? marketPanel(market) : ''}
      ${messages.map((m) => `<div class="ask">${esc(m.question)}</div><div class="bubble">${esc(m.answer)}</div>`).join('')}
      ${section}
    </div>
    ${!form && !refusal ? `<div class="composer"><div class="actions">${btn('What changed?', 'changed', 'pill')}${t.kind === 'lease' ? btn('What if 12,000 miles?', 'miles', 'pill') : btn('Check OTD', 'otd', 'pill')}</div><form id="question"><input name="question" aria-label="Question about selected quote" maxlength="220" placeholder="${t.kind === 'lease' ? 'Ask about changes or mileage…' : 'Ask about price or OTD…'}" value="${esc(questions.get(key()))}" required><button class="square primary" aria-label="Ask">${icon('send')}</button></form><small>Guided questions · Read-only · Never sends a message</small></div>` : ''}</section>`;
}
function render() {
  $('#local').textContent = state.model ? 'Local · Gemma 4' : 'Local · Manual';
  $('#local').title = state.model
    ? 'Configured for local inference. Each review shows whether the model or rules were used.'
    : 'No model calls';
  $('#newQuote').hidden = !state.thread;
  if (!state.thread) {
    app.innerHTML = landing();
    return;
  }
  const t = current();
  app.innerHTML =
    applicationHeader(t) +
    `<div class="columns" data-tab="${tab}">${comparison(t)}${assistant(t)}</div><p class="foot">${icon('lock')} Local workspace · No live dealer contact</p>`;
}
function ask(question) {
  const isLease = current().kind === 'lease';
  let answer =
    'I can explain quote changes, totals and lease mileage. Use the review buttons for drafts and decisions.';
  const mileage = question.match(/\b(\d[\d,]*)\s*(?:mi|miles|mileage)\b/i);
  if (mileage && isLease) {
    const target = Number(mileage[1].replaceAll(',', '')),
      annual = state.quotes.at(-1).annual_miles;
    answer = `Hypothetical only: ${num(target)} miles/year. The confirmed allowance is ${num(annual)}. Ask for a written quote at the new mileage; the revised payment is unknown. Nothing was changed.`;
  } else if (!isLease && /otd|out.the.door/i.test(question)) {
    const cost = state.reports.at(-1).cost,
      quoted = state.quotes.at(-1).quoted_otd;
    answer =
      'Itemized OTD: ' +
      cash(cost.itemized_otd) +
      '. Quoted OTD: ' +
      cash(quoted) +
      '. ' +
      (cost.otd_difference === 0
        ? 'The two totals match.'
        : cost.otd_difference
          ? insight()
          : 'Confirm the missing terms before reconciling the totals.');
  } else if (/chang|compar|total|differ|cost|otd|price|payment/i.test(question)) {
    const cost = state.reports.at(-1).cost;
    answer = `${isLease ? 'Scheduled cost' : 'Itemized OTD'}: ${cash(cost.scheduled ?? cost.itemized_otd)}. ${insight()}`;
  }
  const saved = questions.get(key()),
    expanded = $('.settings')?.open,
    marketOpen = $('.conversation details:not(.settings)')?.open;
  notes.set(key(), [...(notes.get(key()) || []), { question, answer }].slice(-4));
  const oldReply = $('#reply')?.value,
    sample = $('#sample')?.checked;
  $('.assistant').outerHTML = assistant(current());
  if ($('#reply') && oldReply) {
    $('#reply').value = oldReply;
    $('#sample').checked = sample;
  }
  if ($('.settings')) $('.settings').open = !!expanded;
  if ($('.conversation details:not(.settings)'))
    $('.conversation details:not(.settings)').open = !!marketOpen;
  if (saved) $('[name=question]').value = saved;
  Array.from(document.querySelectorAll('.conversation .bubble'))
    .at(-1)
    ?.scrollIntoView({ block: 'nearest' });
}
function choose(thread, version = 0) {
  return command('select', { thread, version });
}
function answer(action, fields) {
  return command(
    'answer',
    { gate: state.view.gate, answer: action, fields },
    action === 'simulate' ? 'Recording the simulation and reading the reply…' : 'Updating review…',
  );
}
function close() {
  if (busy) return;
  modal.close();
  if (state?.intake) command('cancel');
}
modal.addEventListener('cancel', (e) => {
  e.preventDefault();
  close();
});
document.addEventListener('click', (e) => {
  const action = e.target.closest('[data-do]')?.dataset.do;
  if (!action || busy || !state) return;
  $('#alert').hidden = true;
  if (action.startsWith('delete-')) return reviewDeletion(Number(action.slice(7)));
  if (action.startsWith('thread-')) return choose(Number(action.slice(7)));
  if (action.startsWith('version-')) return choose(state.thread, Number(action.slice(8)));
  if (action.startsWith('demo-')) return command('demo', { kind: action.slice(5) });
  if (['confirm', 'acknowledge', 'simulate', 'edit', 'save'].includes(action))
    return answer(action);
  switch (action) {
    case 'home':
      window.scrollTo(0, 0);
      if (state.thread) $('.tabs [data-do=offer]').click();
      break;
    case 'library':
      library();
      break;
    case 'history':
      historyModal();
      break;
    case 'close':
      close();
      break;
    case 'new':
      showModal(
        'New quote',
        `<p>Start a separate shopping case or try a synthetic negotiation.</p><div class="actions">${btn('Paste quote', 'paste', 'primary')}${btn('Enter terms', 'manual')}</div><h3>Try a simulation</h3>${demos()}`,
      );
      break;
    case 'alternative':
      showModal(
        'Add an alternative',
        `<p>Keep your case limits. Each vehicle and dealer has its own history.</p><div class="actions">${btn('Same dealer, another vehicle', 'vehicle')}${btn('Another dealer', 'dealer')}</div>`,
      );
      break;
    case 'manual':
    case 'paste':
      newOffer('new', action === 'manual');
      break;
    case 'vehicle':
    case 'dealer':
    case 'revision':
      newOffer(action);
      break;
    case 'offer':
    case 'chat':
      tab = action;
      $('.columns').dataset.tab = tab;
      document
        .querySelectorAll('.tabs button')
        .forEach((b) => b.classList.toggle('active', b.dataset.do === action));
      break;
    case 'sources':
    case 'math': {
      $('.tabs [data-do=offer]').click();
      const target = action === 'math' ? $('#math') : $('.inset details:last-of-type');
      if (target) {
        target.open = true;
        target.scrollIntoView({ block: 'nearest' });
      }
      break;
    }
    case 'changed':
      ask('What changed?');
      break;
    case 'otd':
      ask('Check the OTD price');
      break;
    case 'miles':
      ask('What if I drive 12,000 miles a year?');
      break;
    case 'cancel':
      command('cancel');
      break;
    case 'advise':
      command(
        'advise',
        { reply: $('#reply')?.value || 'revised', sample: !!$('#sample')?.checked },
        'Reviewing confirmed terms locally…',
      );
      break;
  }
});
document.addEventListener('change', (e) => {
  if (e.target.id === 'thread') {
    $('#version').disabled = true;
    choose(Number(e.target.value));
  }
  if (e.target.id === 'version') choose(state.thread, Number(e.target.value));
  if (e.target.id === 'kind' && $('#limits'))
    $('#limits').innerHTML = limits[e.target.value].map((k) => field(k)).join('');
});
document.addEventListener('input', (e) => {
  if (e.target.name === 'question') questions.set(key(), e.target.value);
  if (e.target.form?.id === 'correct') {
    $('#update').hidden = false;
    const confirm = $('[data-do=confirm]');
    if (confirm) confirm.hidden = true;
    $('#preview').textContent = 'Update the preview to check these edits before confirming.';
  }
});
document.addEventListener('submit', (e) => {
  e.preventDefault();
  if (busy) return;
  const data = Object.fromEntries(new FormData(e.target));
  switch (e.target.id) {
    case 'question':
      questions.delete(key());
      ask(data.question);
      break;
    case 'prepare': {
      const fields = {};
      for (const k of limits[data.kind]) if (data[k]) fields[k] = data[k];
      command(
        'prepare',
        { ...data, limits: fields },
        data.text ? 'Checking source terms with local Gemma…' : 'Preparing terms…',
      );
      break;
    }
    case 'commit':
      command('commit', { fields: data });
      break;
    case 'correct':
      answer('correct', data);
      break;
  }
});
command('open');
