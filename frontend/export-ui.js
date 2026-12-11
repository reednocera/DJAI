export function createExportWizard({ api, escape: esc, icon }) {
  const dialog = document.createElement('dialog');
  dialog.className = 'export-dialog';
  document.body.append(dialog);
  const state = { set: null, route: null, result: null, compatibility: null, choices: {}, error: '', busy: false, version: '', checked: new Set() };
  const button = (label, action, primary = false, disabled = false) =>
    `<button type="button" class="button ${primary ? 'primary' : ''}" data-export="${action}" ${disabled ? 'disabled' : ''}>${label}</button>`;
  const payload = () => ({ set_id: state.set.id, cue_choices: state.choices, ...state.route });

  function render() {
    const { result, compatibility, set, busy } = state;
    const verified = result?.production_ready && compatibility?.verified;
    const errors = result?.errors ?? [];
    dialog.innerHTML = `<div class="dialog-head"><h2>Export to Rekordbox 7</h2><button type="button" class="button icon-button" data-export="close" aria-label="Close">${icon('close')}</button></div>
      <p class="export-set-name">${esc(set?.name ?? '')}</p>
      ${busy ? '<p class="muted" role="status">Working…</p>' : ''}
      ${state.error ? `<p class="error-text" role="alert">${esc(state.error)}</p>` : ''}
      ${result ? `<section class="export-step" aria-labelledby="export-preflight">
        <h3 id="export-preflight">Preflight <span class="${result.ready ? 'queue-success' : 'queue-attention'}">${result.ready ? 'Ready' : 'Needs attention'}</span></h3>
        <dl class="export-counts">${[['tracks', 'Tracks'], ['playlist_entries', 'Playlist entries'], ['hot_cues', 'Hot cues'], ['memory_cues', 'Memory cues'], ['loops', 'Loops']].map(([key, label]) => `<div><dt>${label}</dt><dd class="mono">${result.counts?.[key] ?? 0}</dd></div>`).join('')}</dl>
        ${errors.length ? `<ul class="export-errors">${errors.map(error => `<li>${esc(error.message)}
          ${error.occurrences?.length ? `<label>Use cue data from<select data-export-choice="${esc(error.track_id)}"><option value="">Choose an occurrence</option>${error.occurrences.map(item => `<option value="${esc(item.id)}" ${state.choices[error.track_id] === item.id ? 'selected' : ''}>${esc(item.label)}</option>`).join('')}</select></label>` : ''}
        </li>`).join('')}</ul>` : ''}
        ${result.warnings?.length ? `<ul class="warning-list">${result.warnings.map(warning => `<li>${esc(warning.message)}</li>`).join('')}</ul>` : ''}
      </section>` : ''}
      ${compatibility ? `<section class="export-step"><h3>Rekordbox import check</h3>
        ${compatibility.verified ? `<p class="queue-success">Confirmed in Rekordbox ${esc(compatibility.record?.version ?? '')}</p>` : `<p>Download a test package and import it in Rekordbox 7 on your Mac. Confirm the checks after inspecting the imported playlist.</p>
          <form id="rekordbox-checks">
            <label class="editor-label">Rekordbox version<input name="version" placeholder="e.g. 7.2.0" value="${esc(state.version)}" required></label>
            <div class="export-checks">${compatibility.required_checks.map(check => `<label><input type="checkbox" name="checks" value="${esc(check.id)}" ${state.checked.has(check.id) ? 'checked' : ''} required> ${esc(check.label)}</label>`).join('')}</div>
            <button class="button" type="submit" ${busy ? 'disabled' : ''}>Confirm actual import</button>
          </form>`}
      </section>` : ''}
      <div class="dialog-actions">
        ${button('Close', 'close')}
        ${button('Run preflight', 'preflight', false, busy)}
        ${button('Download test ZIP', 'test', !verified, busy || !result?.ready)}
        ${button('Download export ZIP', 'production', true, busy || !verified)}
      </div>`;
  }

  async function work(action) {
    if (state.busy) return;
    state.busy = true;
    state.error = '';
    render();
    try { await action(); } catch (error) { state.error = error.message; }
    finally { state.busy = false; render(); }
  }

  async function preflight() {
    state.result = await api('/export/rekordbox/preflight', { method: 'POST', body: payload() });
  }

  async function download(mode) {
    const response = await fetch('/api/export/rekordbox/build', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...payload(), mode }),
    });
    if (!response.ok) {
      const error = (await response.json().catch(() => null))?.detail;
      if (error?.preflight) state.result = error.preflight;
      throw new Error(error?.message ?? (typeof error === 'string' ? error : `Export failed (${response.status}).`));
    }
    const blob = await response.blob();
    const filename = response.headers.get('Content-Disposition')?.match(/filename="([^"]+)"/i)?.[1] ?? 'DJAI-Rekordbox.zip';
    const bridge = window.pywebview?.api;
    if (bridge?.save_export) {
      const data = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onerror = () => reject(new Error('The export package could not be read.'));
        reader.onload = () => resolve(String(reader.result).split(',', 2)[1]);
        reader.readAsDataURL(blob);
      });
      const saved = await bridge.save_export(filename, data);
      if (saved?.error) throw new Error(saved.error);
      return;
    }
    const objectUrl = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = objectUrl;
    link.download = filename;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(objectUrl), 30000);
  }

  dialog.addEventListener('click', event => {
    const control = event.target.closest('[data-export]');
    if (!control || control.disabled) return;
    const action = control.dataset.export;
    if (action === 'close') dialog.close();
    else if (action === 'preflight') void work(preflight);
    else if (['test', 'production'].includes(action)) void work(() => download(action));
  });
  dialog.addEventListener('input', event => {
    if (event.target.name === 'version') state.version = event.target.value;
  });
  dialog.addEventListener('change', event => {
    if (event.target.name === 'checks') {
      if (event.target.checked) state.checked.add(event.target.value);
      else state.checked.delete(event.target.value);
    } else if (event.target.dataset.exportChoice) {
      const trackId = event.target.dataset.exportChoice;
      if (event.target.value) state.choices[trackId] = event.target.value;
      else delete state.choices[trackId];
    }
  });
  dialog.addEventListener('submit', event => {
    if (event.target.id !== 'rekordbox-checks') return;
    event.preventDefault();
    void work(async () => {
      state.compatibility = await api('/export/rekordbox/compatibility', { method: 'POST', body: { version: state.version.trim(), checks: [...state.checked] } });
      await preflight();
    });
  });

  return {
    open(set, route = null) {
      if (!set || state.busy) return;
      Object.assign(state, { set, route, result: null, compatibility: null, choices: {}, version: '', checked: new Set() });
      render();
      if (!dialog.open) dialog.showModal();
      void work(async () => {
        state.compatibility = await api('/export/rekordbox/compatibility');
        await preflight();
      });
    },
  };
}
