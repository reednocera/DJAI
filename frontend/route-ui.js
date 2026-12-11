const delay = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));

export function createRouteTools({ api, escape, openExport, time, methodName }) {
  const dialog = document.createElement('dialog');
  dialog.className = 'export-dialog route-dialog';
  dialog.setAttribute('aria-label', 'Route rehearsal');
  dialog.innerHTML = `
    <div class="dialog-head"><h2>Route rehearsal</h2><button class="button ghost" data-route-tool="close" type="button">Close</button></div>
    <div data-route-controls></div>
    <p data-route-status role="status" hidden></p>
    <audio data-route-audio controls preload="metadata" hidden></audio>
    <div data-route-markers></div>`;
  document.body.append(dialog);
  const content = dialog.querySelector('[data-route-controls]');
  const status = dialog.querySelector('[data-route-status]');
  const audio = dialog.querySelector('audio');
  const markers = dialog.querySelector('[data-route-markers]');
  let session;

  function message(value, error = false) {
    status.hidden = !value;
    status.textContent = value;
    status.classList.toggle('error-text', error);
  }

  const routePath = () => `/sets/${encodeURIComponent(session.set.id)}/route`;
  const routeBody = () => ({ entry_ids: session.ids, variant_ids: session.ids.slice(1).map((id, index) =>
    session.choices.get(`${session.ids[index]}:${id}`) ?? null) });
  const body = () => ({ ...routeBody(), mode: session.mode });
  const option = (value, label, selected = false) =>
    `<option value="${escape(value)}" ${selected ? 'selected' : ''}>${escape(label)}</option>`;

  function title(id) {
    const entry = session.graph.nodes.find(item => item.id === id);
    return entry?.title || 'Unavailable track';
  }

  function nextEntries() {
    return session.ids.length
      ? session.graph.edges.filter(edge => edge.source_entry_id === session.ids.at(-1) && !session.ids.includes(edge.target_entry_id))
        .map(edge => edge.target_entry_id)
      : session.graph.nodes.map(node => node.id);
  }

  function render() {
    const { plan, mode, job, set, ids } = session;
    const next = nextEntries();
    const enabled = ids.length > 0 && !job;
    content.innerHTML = `<p class="export-set-name">${escape(set.name)}</p>
      <div class="route-controls compact-actions">
        <button class="button" type="button" data-route-tool="primary" ${job ? 'disabled' : ''}>Primary route</button>
        <button class="button" type="button" data-route-tool="reset" ${job ? 'disabled' : ''}>Build a route</button>
        <label>${ids.length ? 'Next occurrence' : 'Start at'} <select data-route-step ${job || !next.length ? 'disabled' : ''}>
          ${option('', next.length ? 'Choose a track' : 'End of branch')}
          ${next.map(id => option(id, title(id))).join('')}
        </select></label>
        <button class="button" type="button" data-route-tool="remove" ${enabled ? '' : 'disabled'}>Remove last track</button>
      </div>
      ${ids.length ? `<ol class="route-sequence">${ids.map(id => `<li>${escape(title(id))}</li>`).join('')}</ol>` : ''}
      <div class="route-controls compact-actions">
        <label>Rehearsal <select data-route-mode ${job ? 'disabled' : ''}>
          ${option('full', 'Full route', mode === 'full')}${option('transitions', 'Transitions only', mode === 'transitions')}
        </select></label>
        <label>Audio format <select data-route-format ${job ? 'disabled' : ''}>
          ${option('wav', 'WAV', session.format === 'wav')}${option('mp3', 'MP3', session.format === 'mp3')}
        </select></label>
      </div>
      <details ${session.presetsOpen ? 'open' : ''} data-route-presets><summary>Saved routes</summary>
        <div class="route-controls compact-actions">
          <label>Saved route <select data-route-preset ${job || !session.presets.length ? 'disabled' : ''}>
            ${option('', 'Choose a saved route')}${session.presets.map(item =>
              option(item.id, `${item.name}${item.outdated ? ' · Needs attention' : ''}`, item.id === session.preset?.id)).join('')}
          </select></label>
          ${session.preset ? '<button class="button" data-route-tool="new-preset" type="button">Save as new</button>' : ''}
        </div>
        <form class="form-grid" data-route-save>
          <label>Route name<input name="name" value="${escape(session.name)}" maxlength="120" required></label>
          <label>Duration target (minutes)<input name="duration_target" type="number" min=".1" max="90" step="any" value="${session.durationTarget ?? ''}"></label>
          <label class="span-two">Route notes<textarea name="notes" maxlength="4000" rows="2">${escape(session.notes)}</textarea></label>
          <button class="button" type="submit" ${enabled ? '' : 'disabled'}>${session.preset ? 'Update saved route' : 'Save route'}</button>
          ${session.preset ? '<button class="button ghost" data-route-tool="delete-preset" type="button">Delete saved route</button>' : ''}
        </form>
        ${session.preset?.outdated ? `<ul class="warning-list">${session.preset.issues.map(issue => `<li>${escape(issue.message)}</li>`).join('')}</ul>` : ''}
      </details>
      ${plan ? `
        <section class="export-step">
          <h3>Route analysis ${plan.duration == null ? '' : `· ${time(plan.duration)}`}</h3>
          ${session.durationTarget && plan.duration != null ? `<p>Duration target ${time(session.durationTarget * 60)} · ${time(Math.abs(plan.duration - session.durationTarget * 60))} ${plan.duration > session.durationTarget * 60 ? 'over' : 'under'}</p>` : ''}
          ${plan.issues.length ? `<ul class="warning-list">${plan.issues.map(issue =>
            `<li class="${issue.severity === 'blocker' ? 'error-text' : ''}">${escape(issue.message)}</li>`).join('')}</ul>` : ''}
          ${plan.edges.filter(edge => edge.candidates.length > 1).map(edge => `
            <label>${escape(title(edge.source_entry_id))} → ${escape(title(edge.target_entry_id))}
              <select data-route-variant="${escape(`${edge.source_entry_id}:${edge.target_entry_id}`)}" ${job ? 'disabled' : ''}>
                ${option('', 'Choose a recipe', !edge.variant_id)}
                ${edge.candidates.map(item => option(item.id, `${item.name}${item.executable ? '' : ' · notes only'}`, item.id === edge.variant_id)).join('')}
              </select>
            </label>`).join('')}
          ${progression(plan.entries, plan.edges)}
        </section>` : ''}
      <div class="dialog-actions">
        <button class="button" type="button" data-route-tool="export" ${enabled && !plan?.issues.some(issue => issue.code === 'choose_recipe') ? '' : 'disabled'}>Export selected route</button>
        ${job ? '<button class="button" type="button" data-route-tool="cancel">Cancel render</button>' :
          `<button class="button primary" type="button" data-route-tool="render" ${plan?.renderable ? '' : 'disabled'}>Render rehearsal</button>`}
      </div>`;
  }

  function progression(entries, edges) {
    if (!entries.length) return '';
    const x = index => 12 + index * 316 / Math.max(1, entries.length - 1);
    const points = entries.map((item, index) => item.energy == null ? null : [x(index), 55 - item.energy * 4.5]);
    return `<figure class="route-progression"><figcaption>Energy progression</figcaption><svg role="img" aria-label="Energy progression by route position" viewBox="0 0 340 62">
        <path d="M12 55H328" class="energy-guide"/>
        ${points.map((point, index) => point && points[index - 1] ?
          `<path d="M${points[index - 1].join(' ')}L${point.join(' ')}" class="energy-curve"/>` : '').join('')}
        ${points.map(point => point ? `<circle cx="${point[0]}" cy="${point[1]}" r="3" fill="var(--accent)"/>` : '').join('')}
      </svg></figure>
      <div class="route-table-scroll"><table class="library-table"><thead><tr><th>Track</th><th>BPM</th><th>Class</th><th>Familiarity</th><th>Vocal density</th><th>Next transition</th></tr></thead>
      <tbody>${entries.map((item, index) => `<tr><td>${escape(item.title)}</td><td>${escape(item.bpm ?? 'Unknown')}</td>
        <td>${escape(item.classification ?? 'Unclassified')}</td><td>${escape(item.familiarity ?? 'Unknown')}</td>
        <td>${escape(item.vocal_density ?? 'Unknown')}</td><td>${edges[index]?.method ? escape(methodName(edges[index].method)) : '—'}</td></tr>`).join('')}</tbody></table></div>`;
  }

  function stopAudio() {
    audio.pause();
    audio.removeAttribute('src');
    audio.hidden = true;
    markers.innerHTML = '';
  }

  async function planRoute() {
    const current = session;
    const request = ++current.sequence;
    current.plan = null;
    stopAudio();
    render();
    message(current.ids.length ? 'Checking the selected route…' : '');
    if (!current.ids.length) return;
    try {
      const plan = await api(`${routePath()}/plan`, { method: 'POST', body: body() });
      if (session !== current || request !== current.sequence) return;
      current.plan = plan;
      render();
      message('');
    } catch (error) {
      if (session === current && request === current.sequence) message(error.message, true);
    }
  }

  async function startRender() {
    const current = session;
    if (!current.plan?.renderable || current.job) return;
    const job = {};
    current.job = job;
    stopAudio();
    render();
    message('Rendering audio locally…');
    try {
      let result = await api(`${routePath()}/render`, { method: 'POST', body: { ...body(), format: current.format } });
      const path = `/route-renders/${encodeURIComponent(result.id)}`;
      job.path = path;
      while (['pending', 'rendering'].includes(result.status)) {
        if (current.job !== job || session !== current) {
          await api(path, { method: 'DELETE' }).catch(() => {});
          return;
        }
        await delay(750);
        result = await api(path);
      }
      if (current.job !== job || session !== current) return;
      if (result.status !== 'ready') throw new Error(result.error || 'The rehearsal render ended early.');
      audio.src = result.audio_url;
      audio.hidden = false;
      markers.innerHTML = `<div class="compact-actions">${result.plan.markers.map((marker, index) =>
        `<button type="button" class="button" data-route-seek="${marker.start}">Transition ${index + 1} · ${time(marker.start)}</button>`).join('')}
        <a class="button" href="${escape(result.audio_url)}?download=true" download>Download ${escape(current.format.toUpperCase())}</a></div>`;
      message('Rehearsal ready.');
    } catch (error) {
      if (current.job === job && session === current) message(error.message, true);
    } finally {
      if (current.job === job && session === current) {
        current.job = null;
        render();
      }
    }
  }

  function cancelRender() {
    const job = session?.job;
    if (!job) return;
    session.job = null;
    if (job.path) void api(job.path, { method: 'DELETE' }).catch(() => {});
    message('Render cancelled.');
    render();
  }

  async function loadPresets(current) {
    const result = await api(`${routePath()}/presets`);
    if (session !== current) return;
    current.presets = result;
    render();
  }

  function updatePreset(preset) {
    session.preset = preset;
    session.name = preset?.name ?? '';
    session.notes = preset?.notes ?? '';
    session.durationTarget = preset?.duration_target == null ? null : preset.duration_target / 60;
    if (!preset) return;
    session.ids = [...preset.entry_ids];
    session.choices = new Map(preset.variant_ids.map((id, index) =>
      [`${session.ids[index]}:${session.ids[index + 1]}`, id]));
  }

  async function savePreset(form) {
    const current = session;
    const fields = new FormData(form);
    const preset = current.preset;
    const path = `${routePath()}/presets${preset ? `/${encodeURIComponent(preset.id)}` : ''}`;
    const button = form.querySelector('[type="submit"]');
    if (button.disabled) return;
    button.disabled = true;
    try {
      const saved = await api(path, { method: preset ? 'PUT' : 'POST', body: { ...routeBody(),
        name: fields.get('name'), notes: fields.get('notes'), duration_target: fields.get('duration_target') ? Number(fields.get('duration_target')) * 60 : null,
        ...(preset ? { revision: preset.revision } : {}),
      } });
      if (session !== current) return;
      updatePreset(saved);
      await loadPresets(current);
      if (session === current) message('Saved route.');
    } catch (error) {
      if (session === current) message(error.message, true);
    } finally {
      button.disabled = false;
    }
  }

  async function removePreset() {
    const current = session;
    const preset = current.preset;
    if (!preset || !window.confirm(`Delete saved route “${preset.name}”?`)) return;
    try {
      await api(`${routePath()}/presets/${encodeURIComponent(preset.id)}?revision=${preset.revision}`, { method: 'DELETE' });
      if (session !== current) return;
      updatePreset(null);
      await loadPresets(current);
      if (session === current) message('Deleted saved route.');
    } catch (error) {
      if (session === current) message(error.message, true);
    }
  }

  dialog.addEventListener('click', event => {
    const item = event.target.closest('[data-route-tool], [data-route-seek]');
    if (!item || item.disabled || !session) return;
    if (item.dataset.routeSeek != null) {
      audio.currentTime = Number(item.dataset.routeSeek);
      return;
    }
    switch (item.dataset.routeTool) {
      case 'close': dialog.close(); break;
      case 'primary': session.ids = session.set.entries.map(entry => entry.id); void planRoute(); break;
      case 'reset': session.ids = []; void planRoute(); break;
      case 'remove': session.ids.pop(); void planRoute(); break;
      case 'render': void startRender(); break;
      case 'cancel': cancelRender(); break;
      case 'new-preset': updatePreset(null); render(); break;
      case 'delete-preset': void removePreset(); break;
      case 'export': {
        const { set } = session;
        const route = routeBody();
        dialog.close();
        openExport(set, route);
        break;
      }
    }
  });
  dialog.addEventListener('change', event => {
    const field = event.target;
    if (field.matches('[data-route-step]') && field.value) session.ids.push(field.value);
    else if (field.matches('[data-route-mode]')) session.mode = field.value;
    else if (field.matches('[data-route-preset]')) updatePreset(session.presets.find(item => item.id === field.value) ?? null);
    else if (field.matches('[data-route-format]')) { session.format = field.value; return; }
    else if (field.dataset.routeVariant) session.choices.set(field.dataset.routeVariant, field.value || null);
    else return;
    void planRoute();
  });
  dialog.addEventListener('input', event => {
    if (!session || !event.target.form?.matches('[data-route-save]')) return;
    const field = event.target;
    if (field.name === 'duration_target') session.durationTarget = field.value ? Number(field.value) : null;
    else session[field.name] = field.value;
  });
  dialog.addEventListener('toggle', event => {
    if (session && event.target.matches('[data-route-presets]')) session.presetsOpen = event.target.open;
  }, true);
  dialog.addEventListener('submit', event => {
    if (!event.target.matches('[data-route-save]')) return;
    event.preventDefault();
    void savePreset(event.target);
  });
  dialog.addEventListener('close', () => {
    cancelRender();
    stopAudio();
    session = null;
  });

  return {
    open(set, graph) {
      session = { set, graph, ids: set.entries.map(entry => entry.id), choices: new Map(), mode: 'full',
        format: 'wav', sequence: 0, plan: null, job: null, presets: [], preset: null, presetsOpen: false,
        name: '', notes: '', durationTarget: null };
      if (!dialog.open) dialog.showModal();
      void planRoute();
      const current = session;
      void loadPresets(current).catch(error => { if (session === current) message(error.message, true); });
    },
  };
}
