const modelNames = { songformer: 'SongFormer', edmformer: 'EDMFormer' };
const requiredModels = { both: ['songformer', 'edmformer'], songformer: ['songformer'], edmformer: ['edmformer'], basic: [] };
const statusNames = { pending: 'Waiting', running: 'Analyzing', succeeded: 'Complete', cached: 'Cached', failed: 'Failed' };
const stageNames = { fingerprint: 'Checking audio', basic: 'Basic analysis', songformer: 'SongFormer', edmformer: 'EDMFormer' };

function elapsed(job) {
  const started = job.started_at ? Date.parse(job.started_at) : NaN;
  const seconds = job.status === 'running' && Number.isFinite(started)
    ? (Date.now() - started) / 1000
    : job.timings?.total ?? (Date.parse(job.finished_at) - started) / 1000;
  if (!Number.isFinite(seconds)) return '—';
  const rounded = Math.max(0, Math.round(seconds));
  return rounded < 60 ? `${rounded} s` : `${Math.floor(rounded / 60)}m ${rounded % 60}s`;
}

export function createFolderAnalysis({ api, root, icon, escape, openTrack, tracksChanged }) {
  const state = {
    path: '', mode: 'both', scope: '20', batch: '', snapshot: null, busy: false,
    error: '', visible: false, timer: null, request: 0, completed: null,
  };
  const select = selector => root.querySelector(selector);
  const bridge = () => window.pywebview?.api;

  function markBusy() {
    if (!select('#folder-form')) return;
    const unavailable = requiredModels[state.mode].some(model => !state.snapshot?.engines?.[model]?.available);
    const enabled = state.snapshot?.enabled === true;
    select('#folder-start').disabled = state.busy || !enabled || unavailable || !state.path.trim();
    select('#folder-browse').hidden = !bridge()?.choose_folder;
    for (const input of root.querySelectorAll('#folder-form input, #folder-form select, #folder-browse')) {
      input.disabled = state.busy || !enabled;
    }
    select('#folder-start').textContent = state.busy ? 'Working…' : 'Start analysis';
  }

  function renderReadiness() {
    const target = select('#folder-models');
    const engines = state.snapshot?.engines;
    target.innerHTML = engines ? Object.entries(modelNames).map(([model, name]) => {
      const status = engines[model];
      return `<li>
        <div class="model-status"><strong>${name}</strong><span class="${status?.available ? 'queue-success' : 'queue-attention'}">${status?.available ? 'Ready' : 'Setup needed'}</span></div>
        ${status?.detail ? `<p>${escape(status.detail)}</p>` : ''}
      </li>`;
    }).join('') : '<li>Checking model availability…</li>';
    select('#folder-setup').hidden = !state.snapshot?.enabled || !engines || Object.keys(modelNames).every(model => engines[model]?.available);
  }

  function renderQueue() {
    const target = select('#folder-queue');
    const { snapshot } = state;
    if (!snapshot?.enabled) {
      target.innerHTML = `<p class="queue-empty">${snapshot ? 'Folder analysis is available in the DJAI desktop app.' : 'Loading the analysis queue…'}</p>`;
      return;
    }
    const batches = new Map();
    for (const job of snapshot.items) {
      if (!batches.has(job.batch_id)) batches.set(job.batch_id, []);
      batches.get(job.batch_id).push(job);
    }
    if (!batches.has(state.batch)) state.batch = batches.keys().next().value ?? '';
    const jobs = batches.get(state.batch) ?? [];
    const finished = jobs.filter(job => ['succeeded', 'cached', 'failed'].includes(job.status)).length;
    const failures = jobs.filter(job => job.status === 'failed').length;
    const { pending, running, failed } = snapshot.counts;
    const pauseAction = snapshot.paused ? 'resume' : 'pause';
    const pauseLabel = snapshot.paused ? 'Resume queue' : 'Pause queue';
    const scroll = select('.queue-table-scroll');
    const scrollTop = scroll?.scrollTop ?? 0;
    const focused = target.contains(document.activeElement) ? document.activeElement : null;
    target.innerHTML = `<div class="queue-overview">
      <div class="queue-totals" aria-label="Queue totals">
        <span><strong>${pending}</strong> waiting</span>
        <span><strong>${running}</strong> analyzing</span>
        <span class="${failed ? 'queue-failure' : ''}"><strong>${failed}</strong> failed</span>
        ${snapshot.paused ? '<span class="queue-attention"><strong>Paused</strong></span>' : ''}
      </div>
      <div class="queue-controls">
        <button class="button" type="button" data-queue-action="${pauseAction}" ${state.busy || (!snapshot.paused && !pending && !running) ? 'disabled' : ''}>${pauseLabel}</button>
        ${failed ? `<button class="button ghost" type="button" data-queue-action="retry" ${state.busy ? 'disabled' : ''}>Retry all failed</button>` : ''}
      </div>
    </div>
    ${jobs.length ? `
      <div class="queue-batch">
        <label>Batch<select id="folder-batch">${[...batches].map(([id, items]) => {
          const date = new Date(items[0].created_at).toLocaleString();
          const mode = requiredModels[items[0].mode]?.map(model => modelNames[model]).join(' + ') || 'Basic';
          return `<option value="${escape(id)}" ${id === state.batch ? 'selected' : ''}>${escape(date)} · ${escape(mode)} · ${items.length} ${items.length === 1 ? 'file' : 'files'}</option>`;
        }).join('')}</select></label>
        <a class="button ghost" href="/api/library/benchmark?batch_id=${encodeURIComponent(state.batch)}" download>${icon('download')} Download benchmark JSON</a>
      </div>
      <div class="queue-progress">
        <label for="folder-progress">${finished} of ${jobs.length} processed${failures ? ` · ${failures} failed` : ''}</label>
        <progress id="folder-progress" value="${finished}" max="${jobs.length}"></progress>
      </div>
      <div class="queue-table-scroll" tabindex="0" aria-label="Batch queue">
        <table class="queue-table">
          <thead><tr><th scope="col">Track file</th><th scope="col">Status</th><th scope="col">Elapsed</th><th scope="col">Actions</th></tr></thead>
          <tbody>${jobs.map(job => `<tr>
            <td><strong>${escape(job.filename)}</strong>${job.relative_path && job.relative_path !== job.filename ? `<span class="queue-path">${escape(job.relative_path)}</span>` : ''}${job.error ? `<p class="queue-failure job-error">${escape(job.error)}</p>` : ''}</td>
            <td><span class="job-state state-${escape(job.status)}">${escape(statusNames[job.status] ?? job.status)}</span>${job.status === 'running' && stageNames[job.stage] ? `<span class="queue-path">${stageNames[job.stage]}</span>` : ''}</td>
            <td class="mono">${elapsed(job)}</td>
            <td><div class="queue-row-actions">
              ${job.track_id ? `<button class="button ghost" type="button" data-queue-action="open" data-job="${escape(job.id)}" data-track="${escape(job.track_id)}" aria-label="Open ${escape(job.filename)} in workspace">Open track</button>` : ''}
              ${job.status === 'failed' ? `<button class="button ghost" type="button" data-queue-action="retry" data-job="${escape(job.id)}" aria-label="Retry ${escape(job.filename)}" ${state.busy ? 'disabled' : ''}>Retry</button>` : ''}
            </div></td>
          </tr>`).join('')}</tbody>
        </table>
      </div>` : '<p class="queue-empty">Choose a folder and start an analysis to populate the queue.</p>'}`;
    select('.queue-table-scroll')?.scrollTo(0, scrollTop);
    if (focused?.id) document.getElementById(focused.id)?.focus({ preventScroll: true });
    else if (focused?.dataset.queueAction) {
      const { queueAction, job } = focused.dataset;
      select(`[data-queue-action="${CSS.escape(queueAction)}"]${job ? `[data-job="${CSS.escape(job)}"]` : ''}`)?.focus({ preventScroll: true });
    } else if (focused?.matches('.queue-table-scroll')) select('.queue-table-scroll')?.focus({ preventScroll: true });
    else if (focused?.matches('a[download]')) select('a[download]')?.focus({ preventScroll: true });
  }

  function renderState() {
    if (!state.visible) return;
    const enabled = state.snapshot?.enabled;
    select('.folder-layout').classList.toggle('folder-unavailable', enabled === false);
    select('.folder-source').hidden = enabled === false;
    renderReadiness();
    renderQueue();
    select('#folder-error').textContent = state.error;
    select('#folder-error').hidden = !state.error;
    markBusy();
  }

  async function refresh() {
    clearTimeout(state.timer);
    const request = ++state.request;
    try {
      const snapshot = await api('/library/jobs');
      if (request !== state.request) return;
      const completed = snapshot.items.filter(job => job.track_id && job.status !== 'pending' && job.status !== 'running')
        .map(job => `${job.id}:${job.status}:${job.finished_at}`).join(',');
      if (state.completed !== null && state.completed !== completed) tracksChanged();
      state.completed = completed;
      state.snapshot = snapshot;
      state.error = '';
      renderState();
      if (!state.busy && snapshot.enabled && (snapshot.counts.pending || snapshot.counts.running) && (!snapshot.paused || snapshot.counts.running)) {
        state.timer = setTimeout(refresh, 1500);
      }
    } catch (error) {
      if (request !== state.request) return;
      state.error = error.message;
      renderState();
    }
  }

  async function run(action) {
    if (state.busy) return;
    clearTimeout(state.timer);
    state.request++;
    state.busy = true;
    state.error = '';
    renderState();
    try {
      await action();
    } catch (error) {
      state.error = error.message;
    } finally {
      state.busy = false;
    }
    if (state.error) {
      renderState();
      if (state.snapshot?.counts.running || (state.snapshot?.counts.pending && !state.snapshot?.paused)) state.timer = setTimeout(refresh, 1500);
    } else {
      await refresh();
    }
  }

  function show() {
    if (state.visible) return;
    state.visible = true;
    root.innerHTML = `<div class="folder-layout">
      <section class="panel folder-source" aria-labelledby="folder-source-heading">
        <div class="panel-heading"><h2 id="folder-source-heading">Source folder</h2>${icon('folder')}</div>
        <form id="folder-form" class="folder-form form-grid">
          <label class="span-two" for="folder-path">Audio folder</label>
          <div class="folder-path span-two">
            <input id="folder-path" name="path" value="${escape(state.path)}" placeholder="/Users/you/Music/DJ Library" required>
            <button id="folder-browse" class="button" type="button" data-queue-action="browse" hidden>${icon('folder')} Choose<span class="folder-browse-word"> folder</span></button>
          </div>
          <label class="span-two">Analysis mode<select id="folder-mode" name="mode">
            <option value="both">SongFormer + EDMFormer</option>
            <option value="songformer">SongFormer · Musical structure</option>
            <option value="edmformer">EDMFormer · DJ sections</option>
            <option value="basic">Basic · Tempo, key, and energy</option>
          </select></label>
          <label class="span-two">Files to analyze<select id="folder-scope" name="scope">
            <option value="20">First 20 files · Benchmark</option>
            <option value="all">Whole folder</option>
          </select></label>
          <button id="folder-start" class="button primary span-two" type="submit" disabled>Start analysis</button>
        </form>
        <div class="folder-readiness">
          <div class="section-heading"><h3>Model readiness</h3><button class="button ghost" type="button" data-queue-action="refresh">${icon('refresh')} Refresh</button></div>
          <ul id="folder-models" class="model-list"></ul>
          <p id="folder-setup" class="muted" hidden>From the downloaded DJAI source folder, run <code>bash scripts/setup-local-models.sh</code> in Terminal. Follow the setup prompts, then restart DJAI. Basic analysis is available while you set up the models.</p>
        </div>
        <p id="folder-error" class="error-text folder-error" role="alert" hidden></p>
      </section>
      <section class="panel folder-queue-panel" aria-labelledby="folder-queue-heading">
        <div class="panel-heading"><h2 id="folder-queue-heading">Analysis queue</h2><span class="heading-icon">${icon('disc')}</span></div>
        <div id="folder-queue"></div>
      </section>
    </div>`;
    select('#folder-mode').value = state.mode;
    select('#folder-scope').value = state.scope;
    renderState();
    void refresh();
  }

  function hide() {
    state.visible = false;
  }

  root.addEventListener('input', event => {
    if (event.target.id !== 'folder-path') return;
    state.path = event.target.value;
    markBusy();
  });
  root.addEventListener('change', event => {
    if (event.target.id === 'folder-mode') state.mode = event.target.value;
    else if (event.target.id === 'folder-scope') state.scope = event.target.value;
    else if (event.target.id === 'folder-batch') {
      state.batch = event.target.value;
      renderQueue();
    }
    markBusy();
  });
  root.addEventListener('submit', event => {
    event.preventDefault();
    if (select('#folder-start').disabled) return;
    void run(async () => {
      const result = await api('/library/folder', {
        method: 'POST', body: { path: state.path.trim(), mode: state.mode, limit: state.scope === '20' ? 20 : null },
      });
      state.batch = result.batch_id;
    });
  });
  root.addEventListener('click', event => {
    const button = event.target.closest('[data-queue-action]');
    if (!button || button.disabled) return;
    const { queueAction, job, track } = button.dataset;
    if (queueAction === 'refresh') void refresh();
    else if (queueAction === 'open') void openTrack(track);
    else if (queueAction === 'browse') void run(async () => {
      const path = await bridge().choose_folder();
      if (!path) return;
      state.path = path;
      const input = select('#folder-path');
      if (input) input.value = path;
    });
    else void run(() => api(`/library/jobs/${queueAction}`, {
      method: 'POST', body: job ? { job_id: job } : undefined,
    }));
  });
  window.addEventListener('pywebviewready', markBusy);

  return { show, hide };
}
