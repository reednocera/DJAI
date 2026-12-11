const goals = {
  maintain: 'Maintain energy', build: 'Build energy', release: 'Release energy',
  change_style: 'Change style', contrast: 'Create contrast',
};
const methods = { blend: 'Blend', loop_transition: 'Loop transition', echo_out: 'Echo out', hard_cut: 'Hard cut' };
const verification = { draft: 'Draft', auditioned: 'Auditioned', tested_by_ear: 'Tested by ear' };
const defaultControls = { mode: 'discover', goal: 'maintain', max_tempo_pct: 8, max_key_shift: 2, allowed_methods: Object.keys(methods), avoid_used: false };

export function createPreparation({ api, escape, icon, number, time, methodName, history, getTracks, getFilteredIds, notify, player, setsRoot, onChange, busy: appBusy, onInspect, onApprove, onExport, onAutomation, onAddBranch }) {
  const host = document.createElement('div');
  host.className = 'preparation';
  const cueHost = document.createElement('div');
  cueHost.className = 'cue-panel';
  const dialog = document.createElement('dialog');
  dialog.className = 'preparation-dialog';
  document.body.append(dialog);
  const state = {
    track: null, setId: '', sets: [], variants: [], cues: [], controls: { ...defaultControls },
    pool: 'all', candidates: new Set(), candidateQuery: '', poolOpen: false, chatOpen: false,
    sourceEntry: '', proposals: [], proposalErrors: [], openProposal: 0, message: '', draft: null,
    direction: 'forward', bridgeTarget: '', bridges: [],
    assistant: null, plan: null, tab: 'sequence', busy: '', selectionVersion: 0, cueRequest: 0,
    setSearch: '', setTrack: '', cueTime: null, error: '', errorScope: '', hasProposed: false,
  };
  const cueIdentities = new Map();
  const currentCueId = id => cueIdentities.get(id) ?? id;
  function replaceCueId(original, id) {
    const previous = currentCueId(original);
    for (const [key, value] of cueIdentities) {
      if (value === previous) cueIdentities.set(key, id);
    }
    cueIdentities.set(original, id);
    cueIdentities.set(previous, id);
  }
  const esc = escape;
  const track = id => getTracks().find(item => item.id === id);
  const activeSet = () => state.sets.find(item => item.id === state.setId);
  const selectOptions = (items, chosen) => items.map(([value, label]) =>
    `<option value="${esc(value)}" ${String(value) === String(chosen) ? 'selected' : ''}>${esc(label)}</option>`).join('');
  const button = (action, label, value = '', className = '', disabled = false) =>
    `<button type="button" class="button ${className}" data-prep="${action}" data-value="${esc(value)}" ${disabled ? 'disabled' : ''}>${label}</button>`;
  const disabled = () => Boolean(state.busy || appBusy());

  function updateSet(updated) {
    state.sets = state.sets.some(item => item.id === updated.id)
      ? state.sets.map(item => item.id === updated.id ? updated : item) : [...state.sets, updated];
    renderSets();
    renderIntent();
  }

  function setPath(id = state.setId) {
    return `/sets/${encodeURIComponent(id)}`;
  }

  function renderError(scope) {
    return state.error && state.errorScope === scope ? `<p class="workbench-error" role="alert">${esc(state.error)}</p>` : '';
  }

  async function run(scope, action) {
    if (disabled()) return;
    state.busy = scope;
    state.error = '';
    rerenderScope(scope);
    try {
      return await action();
    } catch (error) {
      state.error = error.message;
      state.errorScope = scope;
    } finally {
      state.busy = '';
      rerenderScope(scope);
    }
  }

  function rerenderScope(scope) {
    if (scope === 'sets' || scope === 'variants') renderSets();
    if (scope === 'intent' || scope === 'variants') renderIntent();
    if (scope === 'cues') renderCues();
    if (dialog.open) {
      const feedback = dialog.querySelector('.workbench-error');
      if (feedback) {
        feedback.hidden = !state.error || state.errorScope !== scope;
        feedback.textContent = feedback.hidden ? '' : state.error;
      }
      for (const control of dialog.querySelectorAll('button[type="submit"], [data-prep="cue-delete"]')) control.disabled = disabled();
    }
  }

  function closeDialog() {
    if (dialog.open) dialog.close();
  }

  function showDialog(content) {
    dialog.innerHTML = content;
    if (!dialog.open) dialog.showModal();
  }

  function dialogHeader(title) {
    return `<div class="dialog-head"><h2>${esc(title)}</h2><button type="button" class="button icon-button" data-prep="close" aria-label="Close">${icon('close')}</button></div>`;
  }

  async function refresh() {
    try {
      const [sets, variants] = await Promise.all([api('/sets'), api('/transition-variants')]);
      state.sets = sets;
      state.variants = variants;
      if (!activeSet()) state.setId = sets[0]?.id ?? '';
      renderIntent();
      renderSets();
      onChange();
    } catch (error) {
      state.error = error.message;
      state.errorScope = 'sets';
      renderSets();
    }
  }

  function resetProposals() {
    state.selectionVersion++;
    state.proposals = [];
    state.bridges = [];
    state.proposalErrors = [];
    state.openProposal = 0;
    state.hasProposed = false;
  }

  function setTrack(item) {
    const changed = item?.id !== state.track?.id;
    state.track = item;
    if (!changed) return;
    state.cues = [];
    state.cueTime = null;
    state.sourceEntry = '';
    state.draft = null;
    resetProposals();
    renderIntent();
    renderCues();
    if (item) void loadCues(item);
  }

  async function loadCues(item) {
    const request = ++state.cueRequest;
    try {
      const cues = await api(`/tracks/${encodeURIComponent(item.id)}/cues`);
      if (request !== state.cueRequest || state.track?.id !== item.id) return;
      state.cues = cues;
      renderCues();
      player.setTrack({ ...state.track, cues });
    } catch (error) {
      if (request !== state.cueRequest || state.track?.id !== item.id) return;
      state.error = error.message;
      state.errorScope = 'cues';
      renderCues();
    }
  }

  function candidatePool() {
    if (state.pool === 'custom') return getTracks().filter(item => state.candidates.has(item.id)).map(item => item.id);
    if (state.pool === 'set') return [...new Set(activeSet()?.entries.map(entry => entry.track_id) ?? [])];
    if (state.pool === 'filtered') return getFilteredIds();
    return undefined;
  }

  function matchingOccurrences() {
    return activeSet()?.entries.filter(entry => entry.track_id === state.track?.id) ?? [];
  }

  function formControls() {
    const set = activeSet();
    const selectedEntry = state.sourceEntry || matchingOccurrences()[0]?.id;
    return {
      ...state.controls, source_id: state.track?.id, set_id: set?.id,
      source_entry_id: state.controls.mode === 'planned' ? selectedEntry : undefined,
      candidate_ids: state.controls.mode === 'discover' ? candidatePool() : undefined,
    };
  }

  function renderCandidates() {
    const list = host.querySelector('#candidate-results');
    if (!list) return;
    const search = state.candidateQuery.trim().toLocaleLowerCase();
    const eligible = getTracks().filter(item => item.id !== state.track?.id)
      .filter(item => `${item.title} ${item.artist} ${item.version ?? ''}`.toLocaleLowerCase().includes(search));
    list.innerHTML = eligible.length ? eligible.map(item => `<label><input type="checkbox" data-candidate="${esc(item.id)}" ${state.candidates.has(item.id) ? 'checked' : ''}> <span>${esc(item.title)} <small>${esc(item.artist)}</small></span></label>`).join('') : '<p class="muted">No candidates match.</p>';
  }

  function renderIntent() {
    const el = document.activeElement;
    const focusId = host.contains(el) ? el.id : '';
    if (!state.track) {
      host.innerHTML = '<p class="pane-message">Select a track to plan a transition.</p>';
      return;
    }
    const c = state.controls;
    const set = activeSet();
    const occurrences = matchingOccurrences();
    const plannedNext = set?.entries[set.entries.findIndex(entry => entry.id === (state.sourceEntry || occurrences[0]?.id)) + 1];
    const plannedUnavailable = c.mode === 'planned' && (!occurrences.length || !plannedNext);
    host.innerHTML = `<form id="transition-intent" class="intent-controls form-grid">
      <label>Mode<select name="mode">${selectOptions([['discover', 'Discover a track'], ['planned', 'Next in a set']], c.mode)}</select></label>
      <label>Goal<select name="goal">${selectOptions(Object.entries(goals), c.goal)}</select></label>
      ${c.mode === 'discover' ? `<label>Direction<select name="direction">${selectOptions([['forward', 'Find next'], ['previous', 'Find previous'], ['bridge', 'Find bridge']], state.direction)}</select></label>` : ''}
      ${c.mode === 'discover' && state.direction === 'bridge' ? `<label>Bridge destination<select name="bridge_target" required>${selectOptions([['', 'Choose a track'], ...getTracks().filter(item => item.id !== state.track.id).map(item => [item.id, item.title])], state.bridgeTarget)}</select></label>` : ''}
      <label class="span-two">Set context<select name="set_id">${selectOptions([['', 'Choose a set'], ...state.sets.map(item => [item.id, item.name])], state.setId)}</select></label>
      ${c.mode === 'planned' && occurrences.length > 1 ? `<label class="span-two">Outgoing occurrence<select name="source_entry_id">${selectOptions(occurrences.map(entry => [entry.id, `Track ${set.entries.indexOf(entry) + 1}`]), state.sourceEntry || occurrences[0].id)}</select></label>` : ''}
      ${c.mode === 'planned' ? `<p class="intent-context span-two muted">${plannedUnavailable ? 'Choose a set with this track followed by another entry.' : `Next in set · ${esc(track(plannedNext.track_id)?.title ?? 'Unavailable track')}`}</p>` : ''}
      <label>Max tempo change (%)<input name="max_tempo_pct" type="number" min="0" max="50" step="0.5" value="${c.max_tempo_pct}" required></label>
      <label>Max key shift (st)<input name="max_key_shift" type="number" min="0" max="12" step="1" value="${c.max_key_shift}" required></label>
      <fieldset class="span-two methods-picker"><legend>Allowed methods</legend>${Object.entries(methods).map(([value, label]) => `<label><input type="checkbox" name="allowed_methods" value="${value}" ${c.allowed_methods.includes(value) ? 'checked' : ''}> ${label}</label>`).join('')}</fieldset>
      ${c.mode === 'discover' ? `<label class="span-two">Candidate pool<select name="pool">${selectOptions([['all', 'Entire library'], ['filtered', 'Current collection filter'], ['set', 'Selected set'], ['custom', 'Choose tracks']], state.pool)}</select></label>
        ${state.pool === 'custom' ? `<details class="span-two candidate-search" id="candidate-picker" ${state.poolOpen ? 'open' : ''}><summary>Choose candidates · ${candidatePool().length} selected</summary><label>Search candidates<input id="candidate-query" type="search" value="${esc(state.candidateQuery)}"></label><div id="candidate-results"></div></details>` : ''}
        ${set ? `<label class="span-two checkbox-line"><input type="checkbox" name="avoid_used" ${c.avoid_used ? 'checked' : ''}> Exclude tracks already in this set</label>` : ''}
      ` : ''}
      <button class="button primary span-two" type="submit" ${disabled() || plannedUnavailable || !c.allowed_methods.length || (c.mode === 'discover' && state.pool !== 'all' && !candidatePool().length) ? 'disabled' : ''}>${state.busy === 'intent' ? 'Working…' : 'Find transitions'}</button>
    </form>
    ${renderError('intent')}
    ${renderProposals()}
    <details class="intent-chat" id="intent-chat" ${state.chatOpen ? 'open' : ''}><summary>Describe the transition</summary>
      <form id="assistant-intent" class="form-grid">
        <label class="span-two">What should happen next?<textarea rows="2" name="message" maxlength="1000" placeholder="Build energy without moving the tempo more than 3%." required>${esc(state.message)}</textarea></label>
        <button type="submit" class="button" ${disabled() ? 'disabled' : ''}>Interpret request</button>
        ${button('assistant-settings', 'Settings', '', 'ghost')}
      </form>
      ${state.draft ? renderDraft() : ''}
    </details>`;
    renderCandidates();
    if (focusId) host.querySelector(`#${CSS.escape(focusId)}`)?.focus({ preventScroll: true });
  }

  function renderDraft() {
    const { controls, explanation, model } = state.draft;
    return `<div class="assistant-draft"><strong>Draft controls</strong>
      ${explanation ? `<p>${esc(explanation)}</p>` : ''}
      <dl>${Object.entries(controls).map(([key, value]) => {
        const labels = { mode: 'Mode', goal: 'Goal', max_tempo_pct: 'Max tempo change', max_key_shift: 'Max key shift', allowed_methods: 'Methods', avoid_used: 'Exclude used tracks', candidate_ids: 'Candidate pool' };
        const display = key === 'goal' ? goals[value] : key === 'allowed_methods' ? value.map(item => methods[item] ?? item).join(', ') :
          key === 'candidate_ids' ? value.map(id => track(id)?.title ?? id).join(', ') : typeof value === 'boolean' ? value ? 'Yes' : 'No' : value;
        return labels[key] ? `<div><dt>${labels[key]}</dt><dd>${esc(display)}</dd></div>` : '';
      }).join('')}</dl>
      ${model ? `<p class="muted">${esc(model)}</p>` : ''}
      <div class="compact-actions">${button('apply-draft', 'Apply draft', '', 'primary')}${button('discard-draft', 'Discard', '', 'ghost')}</div>
    </div>`;
  }

  function renderProposals() {
    const warnings = state.proposalErrors.length ? `<ul class="warning-list proposal-warning">${state.proposalErrors.map(item => `<li>${esc(item.message ?? item)}</li>`).join('')}</ul>` : '';
    if (state.bridges.length) return `<div class="recommendation-list">${warnings}${state.bridges.map(item => `
      <article class="suggestion expanded"><div class="proposal-detail"><strong>${esc(track(item.track_id)?.title)}</strong>
        <p>${esc(methodName(item.incoming.method))} in · ${esc(methodName(item.outgoing.method))} out</p>
        ${listDetail('Cue evidence', [...(item.incoming.evidence ?? []), ...(item.outgoing.evidence ?? [])])}
        ${button('add-branch', 'Add branch track', item.track_id, '', !activeSet() || activeSet().locked)}
      </div></article>`).join('')}</div>`;
    if (!state.proposals.length) return warnings || (state.hasProposed ? '<p class="pane-message">No transitions fit these controls.</p>' : '');
    return `<div class="recommendation-list">${warnings}${state.proposals.map((item, index) => {
      const target = track(state.controls.mode === 'discover' && state.direction === 'previous' ? item.source_id : item.target_id);
      const open = state.openProposal === index;
      return `<article class="suggestion ${open ? 'expanded' : ''}">
        <button class="suggestion-toggle" type="button" data-prep="proposal-toggle" data-value="${index}" aria-expanded="${open}">
          <span class="suggestion-name"><strong>${esc(target?.title ?? 'Unavailable track')}</strong><span>${esc(methodName(item.method))}${target ? ` · ${number(target.performance_bpm ?? target.bpm)} BPM` : ''}</span></span>
          <span class="toggle-icon">${icon(open ? 'down' : 'chevron')}</span>
        </button>
        ${open ? `<div class="proposal-detail">
          ${item.purpose ? `<p>${esc(item.purpose)}</p>` : ''}
          ${item.evidence?.[0] ? `<p class="muted">${esc(item.evidence[0].message ?? item.evidence[0])}</p>` : ''}
          <dl class="proposal-cues">${[['Out', item.source_cue], ['In', item.target_cue]].map(([label, cue]) => cue ? `<div><dt>${label}</dt><dd><span class="mono">${time(cue.time ?? cue.start)}</span> ${esc(cue.label ?? '')}<small>${esc([cue.model, typeof cue.evidence === 'string' ? cue.evidence : null].filter(Boolean).join(' · '))}</small></dd></div>` : '').join('')}</dl>
          ${listDetail('Trade-offs', item.tradeoffs)}
          ${listDetail('Uncertainty', item.warnings)}
          ${listDetail('Cue evidence', item.evidence)}
          ${listDetail('Recipe', item.recipe, true)}
          <div class="compact-actions">
            ${button('stage', 'Stage audition', index, '', disabled())}
            ${button('load-staged-A', 'Load A', index, 'ghost', disabled())}
            ${button('load-staged-B', 'Load B', index, 'ghost', disabled())}
            ${button('edit-proposal', 'Edit', index, 'ghost', disabled())}
            ${target ? button('add-branch', 'Add branch track', target.id, '', !activeSet() || activeSet().locked) : ''}
            ${button('save-proposal', 'Save alternative', index, 'ghost', disabled())}
            ${button('approve-proposal', 'Approve', index, 'primary', disabled())}
          </div>
        </div>` : ''}
      </article>`;
    }).join('')}</div>`;
  }

  function listDetail(label, items, ordered = false) {
    if (!items?.length) return '';
    const tag = ordered ? 'ol' : 'ul';
    return `<details class="proposal-evidence"><summary>${label}</summary><${tag}>${items.map(item => `<li>${esc(item.message ?? item.text ?? item)}</li>`).join('')}</${tag}></details>`;
  }

  async function findProposals() {
    const version = state.selectionVersion;
    const controls = formControls();
    if (controls.mode === 'discover') {
      controls.direction = state.direction;
      if (state.direction === 'bridge') controls.target_id = state.bridgeTarget;
    }
    const result = await api('/discovery', { method: 'POST', body: controls });
    if (version !== state.selectionVersion) return;
    state.proposals = result.proposals;
    state.bridges = result.bridges ?? [];
    state.proposalErrors = result.warnings ?? [];
    state.openProposal = 0;
    state.hasProposed = true;
  }

  function showAssistantSettings() {
    const renderStatus = () => showDialog(`${dialogHeader('Conversation settings')}<div class="assistant-settings-body">
      <dl><div><dt>Service</dt><dd>Local Ollama</dd></div><div><dt>Model</dt><dd class="mono">${esc(state.assistant?.model ?? 'qwen3:4b')}</dd></div><div><dt>Status</dt><dd>${state.assistant ? state.assistant.available ? 'Ready' : 'Setup needed' : 'Checking…'}</dd></div></dl>
      ${state.assistant?.detail ? `<p class="muted">${esc(state.assistant.detail)}</p>` : ''}
      ${state.assistant && !state.assistant.available ? '<p>Install and open Ollama, then run <code>ollama pull qwen3:4b</code> in Terminal. If the service is stopped, run <code>ollama serve</code>. Use Refresh after setup.</p>' : ''}
      <div class="dialog-actions">${button('close', 'Close', '', 'ghost')}${button('assistant-settings', 'Refresh')}</div></div>`);
    state.assistant = null;
    renderStatus();
    return api('/assistant/status').then(result => { state.assistant = result; }).catch(error => {
      state.assistant = { available: false, detail: error.message };
    }).then(() => {
      if (dialog.open && dialog.querySelector('.assistant-settings-body')) renderStatus();
    });
  }

  async function interpret() {
    const version = state.selectionVersion;
    try {
      const draft = await api('/assistant/interpret', { method: 'POST', body: { message: state.message, context: formControls() } });
      if (version === state.selectionVersion) state.draft = draft;
    } catch (error) {
      throw new Error(`${error.message} Open Conversation settings for local setup.`);
    }
  }

  function applyDraft() {
    if (!state.draft) return;
    const { controls } = state.draft;
    for (const key of Object.keys(defaultControls)) {
      if (Object.hasOwn(controls, key)) state.controls[key] = controls[key];
    }
    if (Array.isArray(controls.candidate_ids)) {
      state.pool = 'custom';
      state.candidates = new Set(controls.candidate_ids);
    }
    state.draft = null;
    resetProposals();
    renderIntent();
  }

  function renderSets() {
    if (!setsRoot || setsRoot.hidden) return;
    const set = activeSet();
    setsRoot.innerHTML = `<div class="sets-layout">
      <aside class="panel sets-picker"><div class="panel-heading"><h2>Named sets</h2>${button('set-create', `${icon('plus')} New set`, '', '', disabled())}</div>
        ${state.sets.length ? `<ul>${state.sets.map(item => `<li><button type="button" data-prep="set-select" data-value="${esc(item.id)}" aria-pressed="${item.id === state.setId}"><strong>${esc(item.name)}</strong><span>${item.entries.length} ${item.entries.length === 1 ? 'track' : 'tracks'}${item.locked ? ' · Locked' : ''}</span></button></li>`).join('')}</ul>` : '<p class="pane-message">Create a set to arrange tracks and save transition alternatives.</p>'}
      </aside>
      <section class="panel set-content">${renderError('sets')}${renderError('variants')}
        ${set ? `<div class="panel-heading"><h2>${esc(set.name)}${set.locked ? ' <small class="muted">Locked</small>' : ''}</h2>
          <div class="compact-actions">${button('set-rename', 'Rename', '', 'ghost', set.locked || disabled())}
            ${button('set-lock', set.locked ? 'Unlock' : 'Lock', '', '', disabled())}
            ${button('set-export', 'Export', '', 'primary', !set.entries.length || disabled())}</div>
        </div><div class="set-tabs" aria-label="Set views">
          ${[['sequence', 'Sequence'], ['alternatives', 'Alternatives']].map(([value, label]) => `<button type="button" data-prep="set-tab" data-value="${value}" aria-pressed="${state.tab === value}">${label}</button>`).join('')}
        </div>${state.tab === 'alternatives' ? renderVariants(set) : renderSequence(set)}
        <div class="set-footer">${button('set-delete', 'Delete set', '', 'danger ghost', set.locked || disabled())}</div>` : '<p class="pane-message">Choose or create a set.</p>'}
      </section>
    </div>`;
  }

  function renderSequence(set) {
    return `<div class="set-body">
      ${set.locked ? '' : `<form id="set-add-track" class="set-add form-grid"><label>Search library<input type="search" name="search" id="set-track-search" value="${esc(state.setSearch)}"></label><label>Track<select name="track_id" id="set-track" required>${trackOptions()}</select></label><button class="button" type="submit" ${disabled() ? 'disabled' : ''}>Add track</button></form>`}
      ${set.entries.length ? `<ol class="set-sequence">${set.entries.map((entry, index) => {
        const item = track(entry.track_id);
        const duplicateCount = set.entries.filter(other => other.track_id === entry.track_id).length;
        const duplicates = duplicateCount > 1 ? ` · Occurrence ${set.entries.slice(0, index + 1).filter(other => other.track_id === entry.track_id).length} of ${duplicateCount}` : '';
        return `<li><span class="mono set-position">${index + 1}</span>
          <div class="set-track-title">${button('inspect-entry', esc(item?.title ?? 'Unavailable track'), item?.id ?? '', 'ghost', !item)}<span>${esc(item?.artist ?? '')}${duplicates}${item?.is_demo ? ' · Demo' : ''}</span></div>
          <span class="mono set-metrics">${item ? `${number(item.performance_bpm ?? item.bpm)} BPM · ${esc(item.performance_camelot ?? item.key_camelot ?? '—')} · E ${number(item.energy)}` : '—'}</span>
          ${set.locked ? '' : `<div class="compact-actions">${button('set-up', '↑<span class="sr-only"> Move up</span>', entry.id, '', !index || disabled())}
            ${button('set-down', '↓<span class="sr-only"> Move down</span>', entry.id, '', index === set.entries.length - 1 || disabled())}
            ${button('set-remove', 'Remove', entry.id, 'ghost', disabled())}</div>`}
        </li>`;
      }).join('')}</ol>
      ${renderEnergy(set)}` : '<p class="pane-message">Add a track from the library to start the sequence.</p>'}
    </div>`;
  }

  function trackOptions() {
    const term = state.setSearch.trim().toLocaleLowerCase();
    const items = getTracks().filter(item => `${item.title} ${item.artist} ${item.version ?? ''}`.toLocaleLowerCase().includes(term));
    return selectOptions([['', items.length ? 'Choose a track' : 'No tracks match'], ...items.map(item => [item.id, `${item.title} · ${item.artist || 'Unknown artist'}`])], state.setTrack);
  }

  function renderEnergy(set) {
    const points = set.entries.map((entry, index) => {
      const energy = track(entry.track_id)?.energy;
      if (energy == null || !Number.isFinite(Number(energy))) return null;
      return { x: set.entries.length === 1 ? 300 : 30 + index * 540 / (set.entries.length - 1), y: 104 - Number(energy) * 9, energy, index };
    });
    if (points.every(point => !point)) return '';
    return `<figure class="set-energy"><figcaption>Energy curve</figcaption>
      <svg viewBox="0 0 600 121" role="img" aria-label="Energy in set order, out of ten: ${esc(points.map(point => point?.energy ?? 'unknown').join(', '))}">
        ${[14, 59, 104].map((y, index) => `<path d="M26 ${y}H581" class="energy-guide"/><text x="4" y="${y + 3}">${[10, 5, 0][index]}</text>`).join('')}
        ${points.map((point, index) => point && points[index - 1] ? `<path class="energy-curve" d="M${points[index - 1].x} ${points[index - 1].y}L${point.x} ${point.y}"/>` : '').join('')}
        ${points.filter(Boolean).map(point => `<circle cx="${point.x}" cy="${point.y}" r="3.5"><title>Track ${point.index + 1} · ${point.energy}/10</title></circle>`).join('')}
      </svg>
    </figure>`;
  }

  function renderVariants(set) {
    const variants = state.variants.filter(item => (item.set_id ?? '') === set.id || !item.set_id);
    if (!variants.length) return '<p class="pane-message">Save a transition proposal as an alternative from the workspace.</p>';
    return `<ul class="set-variants">${variants.map(item => {
      const proposal = item.proposal ?? item;
      return `<li><div><strong>${esc(item.name || `${track(item.source_id)?.title ?? 'Unavailable'} → ${track(item.target_id)?.title ?? 'Unavailable'}`)}</strong>
        <p class="muted">${esc(methodName(proposal.method))} · ${esc(verification[item.status] ?? 'Draft')}${!item.set_id ? ' · Library alternative' : ''}</p>
        ${item.notes ? `<p>${esc(item.notes)}</p>` : ''}</div>
        <div class="compact-actions">${button('variant-stage', 'Stage audition', item.id, '', disabled())}${button('variant-edit', 'Edit alternative', item.id, 'ghost', disabled())}</div>
      </li>`;
    }).join('')}</ul>`;
  }

  function chooseSet(id) {
    if (state.setId === id) return;
    state.setId = id;
    state.sourceEntry = '';
    resetProposals();
    renderIntent();
    renderSets();
  }

  async function patchSet(id, fields) {
    const current = state.sets.find(item => item.id === id);
    if (!current) throw new Error('The set no longer exists.');
    const updated = await api(setPath(id), { method: 'PATCH', body: { ...fields, revision: current.revision } });
    updateSet(updated);
    return updated;
  }

  async function reorder(entryId, direction) {
    const set = activeSet();
    const ids = set.entries.map(entry => entry.id);
    const index = ids.indexOf(entryId);
    const target = index + direction;
    if (index < 0 || target < 0 || target >= ids.length) return;
    const next = [...ids];
    [next[index], next[target]] = [next[target], next[index]];
    const apply = order => patchSet(set.id, { entry_ids: order });
    await apply(next);
    history.record('set reorder', () => apply(ids), () => apply(next));
  }

  async function addEntry(trackId) {
    const set = activeSet();
    const updated = await api(`${setPath()}/entries`, { method: 'POST', body: { track_id: trackId, revision: set.revision } });
    state.setTrack = '';
    state.setSearch = '';
    updateSet(updated);
  }

  async function removeEntry(entryId) {
    const set = activeSet();
    const entry = set.entries.find(item => item.id === entryId);
    if (!entry) return;
    const current = () => state.sets.find(item => item.id === set.id);
    const remove = async () => {
      const updated = await api(`${setPath(set.id)}/entries/${encodeURIComponent(entryId)}?revision=${current().revision}`, { method: 'DELETE' });
      updateSet(updated);
    };
    const restore = async () => {
      const updated = await api(`${setPath(set.id)}/entries`, {
        method: 'POST', body: { track_id: entry.track_id, entry_id: entryId, revision: current().revision },
      });
      updateSet(updated);
      await patchSet(set.id, { entry_ids: set.entries.map(item => item.id) });
    };
    await remove();
    history.record('set entry removal', restore, remove);
  }

  function showSetEditor(kind) {
    const set = activeSet();
    const deleting = kind === 'delete';
    const title = kind === 'create' ? 'New set' : deleting ? 'Delete set' : 'Rename set';
    showDialog(`<form id="set-editor" data-kind="${kind}">${dialogHeader(title)}
      ${deleting ? `<p>Delete ${esc(set.name)} and its set-specific alternatives?</p>` : `<label class="editor-label">Name<input name="name" required maxlength="120" value="${esc(kind === 'rename' ? set.name : '')}" autofocus></label>`}
      <p class="error-text workbench-error" hidden role="alert"></p>
      <div class="dialog-actions">${button('close', 'Cancel', '', 'ghost')}<button type="submit" class="button ${deleting ? 'danger' : 'primary'}">${deleting ? 'Delete set' : 'Save set'}</button></div>
    </form>`);
  }

  async function saveSet(form) {
    const kind = form.dataset.kind;
    const set = activeSet();
    const name = form.elements.name?.value.trim();
    if (kind === 'create') {
      const created = await api('/sets', { method: 'POST', body: { name } });
      state.setId = created.id;
      state.tab = 'sequence';
      updateSet(created);
    } else if (kind === 'rename') {
      await patchSet(set.id, { name });
    } else {
      await api(`${setPath(set.id)}?revision=${set.revision}`, { method: 'DELETE' });
      state.sets = state.sets.filter(item => item.id !== set.id);
      state.variants = state.variants.filter(item => item.set_id !== set.id);
      chooseSet(state.sets[0]?.id ?? '');
      onChange();
    }
    closeDialog();
  }

  function proposalPlan(proposal) {
    const source = proposal.source_settings ?? {};
    const target = proposal.target_settings ?? {};
    return {
      ...proposal,
      overlap: proposal.overlap ?? (proposal.overlap_bars != null && proposal.overlap_bpm
        ? Math.min(30, proposal.overlap_bars * 240 / proposal.overlap_bpm) : undefined),
      source_bpm: proposal.source_bpm ?? source.bpm,
      target_bpm: proposal.overlap_bpm ?? proposal.target_bpm ?? target.bpm,
      source_key_shift: proposal.source_key_shift ?? source.key_shift,
      target_key_shift: proposal.target_key_shift ?? target.key_shift,
    };
  }

  function stage(proposal) {
    if (!track(proposal.source_id) || !track(proposal.target_id)) {
      notify('Both tracks need to be available in the library.', true);
      return;
    }
    state.plan = proposalPlan(proposal);
    state.stagedProposal = proposal;
    if (!setsRoot.hidden) onInspect(proposal.source_id);
    player.setPlan(state.plan);
    document.querySelector('#player-slot')?.scrollIntoView({ block: 'nearest' });
    notify('Audition staged. Load the tracks onto decks A and B to rehearse.');
  }

  async function loadProposalDeck(proposal, deck) {
    const id = proposal[deck === 'A' ? 'source_id' : 'target_id'];
    const item = track(id);
    if (!item) return;
    if (state.plan?.source_id !== proposal.source_id || state.plan?.target_id !== proposal.target_id ||
        state.plan?.method !== proposal.method || state.stagedProposal !== proposal) {
      state.plan = proposalPlan(proposal);
      state.stagedProposal = proposal;
      player.setPlan(state.plan);
    }
    await player.loadDeck(deck, item, { mode: 'planned' });
  }

  async function saveProposal(proposal) {
    const set = activeSet();
    const sourceEntry = set?.entries.find(entry => entry.id === proposal.source_entry_id);
    const targetEntry = set?.entries.find(entry => entry.id === proposal.target_entry_id);
    const variant = await api('/transition-variants', {
      method: 'POST',
      body: {
        source_id: proposal.source_id, target_id: proposal.target_id, set_id: set?.id,
        source_entry_id: sourceEntry?.id, target_entry_id: targetEntry?.id,
        proposal, notes: proposal.notes ?? '',
        name: `${track(proposal.source_id)?.title ?? 'Track'} → ${track(proposal.target_id)?.title ?? 'Track'}`.slice(0, 120),
      },
    });
    state.variants = [variant, ...state.variants];
    notify('Transition alternative saved as a draft.');
    onChange();
  }

  function showProposalEditor(index) {
    const item = state.proposals[index];
    if (!item) return;
    showDialog(`<form id="proposal-editor" data-index="${index}">${dialogHeader('Edit transition draft')}
      <div class="form-grid">
        <label class="span-two">Method<select name="method">${selectOptions(Object.entries(methods), item.method)}</select></label>
        ${['source', 'target'].map(side => {
          const itemTrack = track(item[`${side}_id`]);
          const cue = item[`${side}_cue`];
          const max = itemTrack?.duration;
          return `<label>${side === 'source' ? 'Outgoing' : 'Incoming'} cue (s)<input type="number" name="${side}" min="0" ${max ? `max="${max}"` : ''} step="any" value="${Number(cue?.time ?? cue?.start ?? 0)}" required></label>`;
        }).join('')}
        <label class="span-two">Notes<textarea name="notes" maxlength="4000" rows="3">${esc(item.notes ?? '')}</textarea></label>
      </div>
      <div class="dialog-actions">${button('close', 'Cancel', '', 'ghost')}<button type="submit" class="button primary">Apply edits</button></div>
    </form>`);
  }

  function applyProposalEdit(form) {
    const index = Number(form.dataset.index);
    const item = state.proposals[index];
    if (!item) return;
    const fields = Object.fromEntries(new FormData(form));
    const next = { ...item, method: fields.method, notes: fields.notes };
    let changed = fields.method !== item.method;
    for (const side of ['source', 'target']) {
      const cue = item[`${side}_cue`];
      const time = Number(fields[side]);
      if (cue && time === (cue.time ?? cue.start)) continue;
      next[`${side}_cue`] = { time, label: 'Manual cue', evidence: 'Edited by DJ' };
      changed = true;
    }
    if (changed) {
      next.recipe = [];
      next.evidence = [];
      next.tradeoffs = [];
      next.warnings = ['Cue or method edited. Rehearse the revised timing before approval.'];
      next.purpose = 'Edited transition';
      delete next.overlap_bpm;
      delete next.overlap_bars;
      delete next.overlap;
    }
    state.proposals[index] = next;
    closeDialog();
    renderIntent();
  }

  function showVariantEditor(id) {
    const item = state.variants.find(variant => variant.id === id);
    if (!item) return;
    showDialog(`<form id="variant-editor" data-id="${esc(id)}">${dialogHeader('Edit alternative')}
      <div class="form-grid">
        <label class="span-two">Name<input name="name" value="${esc(item.name ?? '')}" maxlength="120" required></label>
        ${item.automation_revision ? '' : `<label class="span-two">Verification<select name="status">${selectOptions(Object.entries(verification), item.status)}</select></label>`}
        <label class="span-two">Notes<textarea name="notes" maxlength="4000" rows="3">${esc(item.notes ?? '')}</textarea></label>
      </div><p class="error-text workbench-error" hidden role="alert"></p>
      <div class="dialog-actions">${button('close', 'Cancel', '', 'ghost')}<button type="submit" class="button primary">Save alternative</button></div>
    </form>`);
  }

  async function saveVariant(form) {
    const id = form.dataset.id;
    const prior = state.variants.find(item => item.id === id);
    const patch = async fields => {
      const updated = await api(`/transition-variants/${encodeURIComponent(id)}`, { method: 'PATCH', body: fields });
      state.variants = state.variants.map(item => item.id === id ? updated : item);
      renderSets();
      onChange();
    };
    const fields = Object.fromEntries(new FormData(form));
    const before = { name: prior.name, notes: prior.notes, ...(prior.automation_revision ? {} : { status: prior.status }) };
    await patch(fields);
    history.record('transition alternative edit', () => patch(before), () => patch(fields));
    closeDialog();
  }

  function renderCues() {
    const item = state.track;
    cueHost.innerHTML = item ? `<div class="panel-heading"><h3>Saved cues</h3>${button('cue-add', `${icon('plus')} Add cue`, '', 'ghost', !item.duration || disabled())}</div>
      ${renderError('cues')}${state.cues.length ? `<ul class="saved-cues">${state.cues.map(cue => `<li>
        <i style="--cue-color:${/^#[0-9a-f]{6}$/i.test(cue.color) ? cue.color : '#4F8CFF'}"></i>
        <span><strong>${esc(cue.name)}</strong><small>${cue.kind === 'hot' && Number.isInteger(cue.slot) && 'ABCDEFGH'[cue.slot] ? `Hot cue ${'ABCDEFGH'[cue.slot]}` : { hot: 'Hot cue', memory: 'Memory cue', loop: 'Loop' }[cue.kind] ?? 'Cue'}</small></span>
        <code>${time(cue.time)}${cue.end_time == null ? '' : `–${time(cue.end_time)}`}</code>
        ${button('cue-edit', 'Edit', cue.id, 'ghost', disabled())}</li>`).join('')}</ul>` : '<p class="pane-message">Save hot cues, memory cues, or loops for this track.</p>'}` : '';
  }

  function showCueEditor(cueId) {
    const cue = state.cues.find(item => item.id === cueId);
    const kind = cue?.kind ?? 'hot';
    const usedSlots = new Set(state.cues.filter(item => item.kind === 'hot' && item.id !== cue?.id).map(item => item.slot));
    showDialog(`<form id="cue-editor" data-cue="${esc(cueId ?? '')}" data-track="${esc(state.track.id)}">
      ${dialogHeader(cue ? 'Edit cue' : 'New cue')}
      <div class="form-grid">
        <label class="span-two">Name<input name="name" maxlength="120" value="${esc(cue?.name ?? '')}" placeholder="e.g. First downbeat" required autofocus></label>
        <label>Type<select name="kind">${selectOptions([['hot', 'Hot cue'], ['memory', 'Memory cue'], ['loop', 'Loop']], kind)}</select></label>
        <label>Color<input name="color" type="color" value="${esc(cue?.color ?? '#4f8cff')}"></label>
        <label id="cue-slot-label" ${kind === 'hot' ? '' : 'hidden'}>Hot cue slot<select name="slot" ${kind === 'hot' ? '' : 'disabled'}>
          ${selectOptions([['', 'Auto'], ...[...'ABCDEFGH'].map((label, slot) => [slot, label]).filter(([slot]) => !usedSlots.has(slot))], cue?.slot ?? '')}
        </select></label>
        <label>Time (s)<input name="time" type="number" value="${cue?.time ?? state.cueTime ?? 0}" min="0" max="${state.track.duration}" step="any" required></label>
        <label id="cue-end-label" ${kind === 'loop' ? '' : 'hidden'}>End (s)<input name="end_time" type="number" value="${cue?.end_time ?? ''}" min="0" max="${state.track.duration}" step="any" ${kind === 'loop' ? 'required' : 'disabled'}></label>
      </div><p class="error-text workbench-error" hidden role="alert"></p>
      <div class="dialog-actions">${cue ? button('cue-delete', 'Remove cue', cue.id, 'danger ghost') : ''}${button('close', 'Cancel', '', 'ghost')}<button class="button primary" type="submit">Save cue</button></div>
    </form>`);
  }

  const cueFields = cue => ({ name: cue.name, time: cue.time, color: cue.color, kind: cue.kind, end_time: cue.end_time ?? null, slot: cue.slot ?? null });
  const cuePath = (trackId, cueId) => `/tracks/${encodeURIComponent(trackId)}/cues${cueId ? `/${encodeURIComponent(cueId)}` : ''}`;

  async function changedCues(trackId) {
    const cues = await api(cuePath(trackId));
    if (state.track?.id === trackId) {
      state.cues = cues;
      renderCues();
      player.setTrack({ ...state.track, cues });
    }
    return cues;
  }

  async function createCue(trackId, fields) {
    let id;
    let savedFields = fields;
    const restore = async () => {
      const result = await api(cuePath(trackId), { method: 'POST', body: savedFields });
      id ??= result.id;
      replaceCueId(id, result.id);
      savedFields = cueFields(result);
      return changedCues(trackId);
    };
    const remove = async () => {
      await api(cuePath(trackId, currentCueId(id)), { method: 'DELETE' });
      return changedCues(trackId);
    };
    const cues = await restore();
    history.record('cue creation', remove, restore);
    return cues;
  }

  async function saveCue(form) {
    const id = form.dataset.cue;
    const trackId = form.dataset.track;
    const fields = Object.fromEntries(new FormData(form));
    fields.time = Number(fields.time);
    fields.end_time = fields.kind === 'loop' ? Number(fields.end_time) : null;
    fields.slot = fields.kind === 'hot' && fields.slot !== '' ? Number(fields.slot) : null;
    if (fields.kind === 'loop' && fields.end_time <= fields.time) throw new Error('A loop must end after its start.');
    if (id) {
      const prior = state.cues.find(cue => cue.id === id);
      const change = async next => {
        const result = await api(cuePath(trackId, currentCueId(id)), { method: 'PATCH', body: next });
        await changedCues(trackId);
        return cueFields(result);
      };
      const savedFields = await change(fields);
      history.record('cue edit', () => change(cueFields(prior)), () => change(savedFields));
    } else {
      await createCue(trackId, fields);
    }
    closeDialog();
  }

  async function deleteCue(id) {
    const trackId = state.track.id;
    const cue = state.cues.find(item => item.id === id);
    if (!cue) return;
    const remove = async () => {
      await api(cuePath(trackId, currentCueId(id)), { method: 'DELETE' });
      return changedCues(trackId);
    };
    const restore = async () => {
      const result = await api(cuePath(trackId), { method: 'POST', body: cueFields(cue) });
      replaceCueId(id, result.id);
      return changedCues(trackId);
    };
    await remove();
    history.record('cue removal', restore, remove);
    closeDialog();
  }

  function bindActions(root) {
    root.addEventListener('click', event => {
      const control = event.target.closest('[data-prep]');
      if (!control || control.disabled) return;
      const { prep: action, value = '' } = control.dataset;
      const proposal = state.proposals[Number(value)];
      switch (action) {
        case 'close': closeDialog(); break;
        case 'set-select': if (!disabled()) chooseSet(value); break;
        case 'set-tab': state.tab = value; renderSets(); break;
        case 'set-create': showSetEditor('create'); break;
        case 'set-rename': showSetEditor('rename'); break;
        case 'set-delete': showSetEditor('delete'); break;
        case 'set-lock': void run('sets', () => patchSet(state.setId, { locked: !activeSet().locked })); break;
        case 'set-up': void run('sets', () => reorder(value, -1)); break;
        case 'set-down': void run('sets', () => reorder(value, 1)); break;
        case 'set-remove': void run('sets', () => removeEntry(value)); break;
        case 'set-export': void onExport(activeSet()); break;
        case 'inspect-entry': onInspect(value); break;
        case 'add-branch': void onAddBranch?.(value); break;
        case 'variant-stage': {
          const variant = state.variants.find(item => item.id === value);
          if (variant?.automation_revision) void onAutomation?.(variant);
          else if (variant) stage(variant.proposal ?? variant);
          break;
        }
        case 'variant-edit': showVariantEditor(value); break;
        case 'proposal-toggle': state.openProposal = state.openProposal === Number(value) ? -1 : Number(value); renderIntent(); break;
        case 'stage': if (proposal) stage(proposal); break;
        case 'load-staged-A':
        case 'load-staged-B': if (proposal) void loadProposalDeck(proposal, action.at(-1)); break;
        case 'edit-proposal': showProposalEditor(Number(value)); break;
        case 'save-proposal': if (proposal) void run('intent', () => saveProposal(proposal)); break;
        case 'approve-proposal': if (proposal) void run('intent', () => onApprove(proposal)); break;
        case 'assistant-settings': void showAssistantSettings(); break;
        case 'apply-draft': applyDraft(); break;
        case 'discard-draft': state.draft = null; renderIntent(); break;
        case 'cue-add': showCueEditor(); break;
        case 'cue-edit': showCueEditor(value); break;
        case 'cue-delete': void run('cues', () => deleteCue(value)); break;
      }
    });
    root.addEventListener('submit', event => {
      const form = event.target;
      event.preventDefault();
      switch (form.id) {
        case 'transition-intent': void run('intent', findProposals); break;
        case 'assistant-intent': void run('intent', interpret); break;
        case 'set-add-track': {
          const id = form.elements.track_id.value;
          if (id) void run('sets', () => addEntry(id));
          break;
        }
        case 'set-editor': void run('sets', () => saveSet(form)); break;
        case 'cue-editor': void run('cues', () => saveCue(form)); break;
        case 'variant-editor': void run('variants', () => saveVariant(form)); break;
        case 'proposal-editor': applyProposalEdit(form); break;
      }
    });
  }

  for (const root of [host, setsRoot, cueHost, dialog]) bindActions(root);
  host.addEventListener('input', event => {
    const control = event.target;
    if (control.name === 'message') state.message = control.value;
    else if (control.id === 'candidate-query') {
      state.candidateQuery = control.value;
      renderCandidates();
    } else if (['max_tempo_pct', 'max_key_shift'].includes(control.name) && control.validity.valid) {
      state.controls[control.name] = Number(control.value);
    }
  });
  host.addEventListener('change', event => {
    const control = event.target;
    if (control.dataset.candidate) {
      if (control.checked) state.candidates.add(control.dataset.candidate);
      else state.candidates.delete(control.dataset.candidate);
    } else if (control.name === 'set_id') {
      chooseSet(control.value);
      return;
    } else if (control.name === 'source_entry_id') state.sourceEntry = control.value;
    else if (control.name === 'direction') state.direction = control.value;
    else if (control.name === 'bridge_target') state.bridgeTarget = control.value;
    else if (control.name === 'pool') state.pool = control.value;
    else if (control.name === 'allowed_methods') {
      state.controls.allowed_methods = [...host.querySelectorAll('[name="allowed_methods"]:checked')].map(input => input.value);
    } else if (control.name === 'avoid_used') state.controls.avoid_used = control.checked;
    else if (['mode', 'goal'].includes(control.name)) state.controls[control.name] = control.value;
    else if (!['max_tempo_pct', 'max_key_shift'].includes(control.name)) return;
    resetProposals();
    renderIntent();
    if (control.name) host.querySelector(`[name="${CSS.escape(control.name)}"]`)?.focus({ preventScroll: true });
    else if (control.dataset.candidate) host.querySelector(`[data-candidate="${CSS.escape(control.dataset.candidate)}"]`)?.focus({ preventScroll: true });
  });
  host.addEventListener('toggle', event => {
    if (event.target.id === 'candidate-picker') state.poolOpen = event.target.open;
    if (event.target.id === 'intent-chat') state.chatOpen = event.target.open;
  }, true);
  setsRoot.addEventListener('input', event => {
    if (event.target.id !== 'set-track-search') return;
    state.setSearch = event.target.value;
    setsRoot.querySelector('#set-track').innerHTML = trackOptions();
  });
  setsRoot.addEventListener('change', event => {
    if (event.target.id === 'set-track') state.setTrack = event.target.value;
  });
  dialog.addEventListener('change', event => {
    if (event.target.name !== 'kind' || event.target.form?.id !== 'cue-editor') return;
    const loop = event.target.value === 'loop';
    const end = dialog.querySelector('[name="end_time"]');
    dialog.querySelector('#cue-end-label').hidden = !loop;
    end.disabled = !loop;
    end.required = loop;
    const hot = event.target.value === 'hot';
    dialog.querySelector('#cue-slot-label').hidden = !hot;
    dialog.querySelector('[name="slot"]').disabled = !hot;
  });

  return {
    host, cueHost, setTrack, refresh, showSets: renderSets, renderCues, showAssistantSettings,
    get sets() { return state.sets; },
    chooseSet,
    tested: id => state.variants.some(item => item.status === 'tested_by_ear' && [item.source_id, item.target_id].includes(id)),
    withCues: item => item && { ...item, cues: state.track?.id === item.id ? state.cues : item.cues },
    get busy() { return Boolean(state.busy); },
    updateAuditionPlan: patch => { if (state.plan) state.plan = { ...state.plan, ...patch }; },
    async saveAuditionCue(item, seconds) {
      if (disabled()) throw new Error('Wait for the current edit to finish.');
      const current = item.id === state.track?.id ? state.cues : await api(cuePath(item.id));
      const count = current.filter(cue => cue.kind === 'hot').length;
      const kind = count < 8 ? 'hot' : 'memory';
      const cues = await createCue(item.id, { time: seconds, name: `Cue at ${time(seconds)}`, kind });
      state.cueTime = seconds;
      return { ...item, cues };
    },
  };
}
