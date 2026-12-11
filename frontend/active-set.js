import { renderGraph } from './graph.js';

const transferType = 'application/x-djai-track';
const graphKey = 'djai.active-set';

export function createActiveSet({ api, escape, getTrack, methodName, openTrack, openAutomation, openDraft, openRoute, exportSet, setsChanged, setSelected }) {
  const root = document.createElement('section');
  root.className = 'panel active-set';
  root.setAttribute('aria-label', 'Set tree');
  root.innerHTML = `
    <header class="panel-heading active-set-toolbar">
      <label for="active-set-select">Active set</label>
      <select id="active-set-select"></select>
      <button class="button" data-tree="new" type="button">New set</button>
      <button class="button" data-tree="route" type="button">Rehearse route</button>
      <button class="button" data-tree="export" type="button">Export</button>
    </header>
    <form class="active-set-create" hidden>
      <label>Set name <input name="name" required maxlength="150"></label>
      <button class="button primary" type="submit">Create</button>
      <button class="button ghost" data-tree="cancel-create" type="button">Cancel</button>
    </form>
    <p class="active-set-message" aria-live="polite" hidden></p>
    <div class="active-set-body">
      <div class="graph-scroll active-set-scroll" tabindex="0" aria-label="Scrollable set tree"></div>
      <div class="tree-zoom" aria-label="Set tree zoom" hidden>
        <button class="button" data-tree="zoom-out" type="button" aria-label="Zoom out of set tree">−</button>
        <button class="button" data-tree="zoom-reset" type="button" aria-label="Reset set tree zoom">100%</button>
        <button class="button" data-tree="zoom-in" type="button" aria-label="Zoom in on set tree">+</button>
      </div>
      <aside class="active-set-inspector" aria-label="Set selection" hidden></aside>
    </div>`;
  const picker = root.querySelector('select');
  const surface = root.querySelector('.active-set-scroll');
  const inspector = root.querySelector('aside');
  const form = root.querySelector('form');
  const status = root.querySelector('.active-set-message');
  let activeId = readPreference();
  let sets = [];
  let graph = null;
  let selected = null;
  let connectionSource = null;
  let variantId = null;
  let pending = false;
  let generation = 0;
  let zoom = 1;
  let pan = null;

  function readPreference() {
    try { return localStorage.getItem(graphKey) || ''; } catch { return ''; }
  }

  function remember() {
    try { localStorage.setItem(graphKey, activeId); } catch { /* Optional preference. */ }
  }

  const currentSet = () => sets.find(set => set.id === activeId);
  const path = () => `/sets/${encodeURIComponent(activeId)}`;
  const button = (action, label, id = '', css = '') =>
    `<button class="button ${css}" type="button" data-tree="${action}" data-id="${escape(id)}">${label}</button>`;
  const trackFor = id => getTrack(graph?.nodes.find(node => node.id === id)?.track_id);
  const recipeStatus = variant => ({ draft: 'Draft', auditioned: 'Auditioned', tested_by_ear: 'Tested by ear' })[variant?.status];
  const chosenVariant = edge => edge?.variants.find(variant => variant.id === variantId)
    ?? edge?.variants.find(variant => variant.automation_revision) ?? edge?.variants[0];

  function message(text, error = false) {
    status.textContent = text;
    status.hidden = !text;
    status.classList.toggle('error-text', error);
  }

  function render() {
    const set = currentSet();
    const focused = document.activeElement;
    const graphAction = focused?.dataset.action;
    const graphId = focused?.dataset.id;
    picker.innerHTML = sets.length
      ? sets.map(item => `<option value="${escape(item.id)}">${escape(item.name)}${item.locked ? ' · Locked' : ''}</option>`).join('')
      : '<option>No saved sets</option>';
    picker.value = set?.id ?? 'No saved sets';
    picker.disabled = !sets.length || pending;
    root.querySelector('[data-tree="export"]').disabled = !set?.entries.length;
    root.querySelector('[data-tree="route"]').disabled = !graph?.nodes.length;
    root.querySelector('.tree-zoom').hidden = !graph?.nodes.length;
    surface.classList.toggle('set-drop-enabled', Boolean(set && !set.locked));
    const left = surface.scrollLeft;
    const top = surface.scrollTop;
    if (graph?.nodes.length) {
      const nodes = graph.nodes.map(node => ({ ...getTrack(node.track_id), ...node }));
      const edges = graph.edges.map(edge => {
        const variant = chosenVariant(edge);
        return { ...edge, source_id: edge.source_entry_id, target_id: edge.target_entry_id,
          label: variant?.proposal?.method ? methodName(variant.proposal.method) : variant ? 'Draft' : 'Unprepared',
          unprepared: !variant };
      });
      surface.innerHTML = renderGraph(nodes, edges, selected, { occurrences: true });
      surface.firstElementChild.style.zoom = zoom;
      root.querySelector('[data-tree="zoom-reset"]').textContent = `${Math.round(zoom * 100)}%`;
    } else {
      surface.innerHTML = `<div class="set-tree-empty"><strong>${set ? 'Add a track to this set' : 'Create a set to get started'}</strong>
        <span>${set ? 'Drag from the collection or open a track and choose Add to set.' : 'Your set tree and transition connections appear here.'}</span></div>`;
    }
    surface.scrollTo(left, top);
    if (graphAction && graphId && !root.contains(focused)) {
      surface.querySelector(`[data-action="${CSS.escape(graphAction)}"][data-id="${CSS.escape(graphId)}"]`)?.focus({ preventScroll: true });
    }
    renderInspector();
  }

  function renderInspector() {
    inspector.hidden = !selected || !graph;
    if (inspector.hidden) return;
    const close = button('close', 'Close', '', 'ghost');
    if (selected.type === 'node') {
      const track = trackFor(selected.id);
      if (!track) { inspector.hidden = true; return; }
      const connecting = connectionSource && connectionSource !== selected.id;
      inspector.innerHTML = `<header><h3>${escape(track.title)}</h3>${close}</header>
        <p>${escape(track.artist || 'Unknown artist')}</p>
        <div class="compact-actions">
          ${button('track', 'Track details', track.id)}
          ${currentSet()?.locked ? '' : connecting
            ? button('connect', 'Connect here', selected.id, 'primary')
            : button('start-connection', 'Connect to…', selected.id)}
        </div>`;
      return;
    }
    const edge = graph.edges.find(item => item.id === selected.id);
    if (!edge) { inspector.hidden = true; return; }
    const variant = chosenVariant(edge);
    const method = variant?.proposal?.method;
    const outgoing = trackFor(edge.source_entry_id);
    const incoming = trackFor(edge.target_entry_id);
    inspector.innerHTML = `<header><h3>${method ? escape(methodName(method)) : variant ? 'Transition draft' : 'Unprepared'}</h3>${close}</header>
      <p>${escape(outgoing?.title)} → ${escape(incoming?.title)}</p>
      ${variant ? `<p class="edge-status">${escape(recipeStatus(variant))}${variant.notes ? ` · ${escape(variant.notes)}` : ''}</p>` : ''}
      ${edge.variants.length > 1 ? `<label>Recipe <select data-tree-variant>${edge.variants.map(item =>
        `<option value="${escape(item.id)}" ${item.id === variant?.id ? 'selected' : ''}>${escape(item.name)}</option>`).join('')}</select></label>` : ''}
      <div class="compact-actions">
        ${button('edit', variant ? 'Edit automation' : 'Create automation', edge.id, 'primary')}
        ${button('draft', 'Draft from cues', edge.id)}
        ${variant?.automation_revision ? button('rehearse', 'Rehearse', edge.id) : ''}
        ${variant?.automation_revision && variant.status === 'auditioned' ? button('verify', 'Mark tested by ear', edge.id) : ''}
        ${variant ? button('alternative', 'New alternative', edge.id) : ''}
      </div>`;
  }

  async function refresh(nextSets, force = false) {
    sets = nextSets;
    const next = currentSet() ?? sets[0];
    if (!next) {
      activeId = '';
      graph = null;
      selected = null;
      render();
      return;
    }
    if (!force && graph?.set_id === next.id && graph.revision === next.revision) {
      render();
      return;
    }
    if (activeId !== next.id || graph?.set_id !== next.id) {
      graph = null;
      selected = null;
      connectionSource = null;
      variantId = null;
    }
    activeId = next.id;
    remember();
    setSelected?.(activeId);
    const request = ++generation;
    render();
    try {
      const received = await api(`${path()}/graph`);
      if (request !== generation) return;
      graph = received;
      render();
    } catch (error) {
      if (request === generation) message(error.message, true);
    }
  }

  async function run(action) {
    if (pending) return;
    pending = true;
    try {
      await action();
    } catch (error) {
      message(error.message, true);
    } finally {
      pending = false;
      render();
    }
  }

  async function addTrack(track, detached = false) {
    if (!currentSet() || currentSet().locked || !track) return;
    await run(async () => {
      const updated = await api(`${path()}/entries`, {
        method: 'POST', body: { track_id: track.id, revision: graph?.revision, detached },
      });
      await refresh(sets.map(set => set.id === updated.id ? updated : set), true);
      await setsChanged();
      message(`Added ${track.title}.`);
    });
  }

  async function editor(edge, action, draft = null) {
    const variant = ['alternative', 'draft'].includes(action) ? null : chosenVariant(edge);
    const source = trackFor(edge.source_entry_id);
    const target = trackFor(edge.target_entry_id);
    if (!source || !target) throw new Error('Both occurrence recordings must be in the collection.');
    if (action === 'draft' && !draft) {
      openDraft({ source, target, setId: activeId, edge, onDraft: recipe => void run(() => editor(edge, 'draft', recipe)) });
      return;
    }
    const saved = variant ? await api(`/transition-variants/${encodeURIComponent(variant.id)}/automation`) : {};
    if (action === 'verify') {
      await verifyVariant(variant.id, saved.revision, 'tested_by_ear');
      message('Marked tested by ear for this revision.');
      return;
    }
    const setId = activeId;
    openAutomation({
      source, target, ...saved, ...(draft ? { recipe: draft } : {}), previewOnOpen: action === 'rehearse',
      save: async (recipe, revision) => {
        const result = await api(`/sets/${encodeURIComponent(setId)}/automation`, {
          method: 'PUT', body: {
            source_entry_id: edge.source_entry_id, target_entry_id: edge.target_entry_id,
            variant_id: saved.variantId ?? null, revision, recipe, ...(draft ? { origin: 'evidence_draft' } : {}),
          },
        });
        variantId = result.variantId;
        saved.variantId = result.variantId;
        await refresh(sets, true);
        return result;
      },
      onAudition: async (revision, rehearsalId) => {
        if (saved.variantId) await verifyVariant(saved.variantId, revision, 'auditioned', rehearsalId);
      },
    });
  }

  async function verifyVariant(id, revision, verified, rehearsalId = null) {
    await api(`/transition-variants/${encodeURIComponent(id)}/automation/verification`, {
      method: 'POST', body: { revision, status: verified, rehearsal_id: rehearsalId },
    });
    await refresh(sets, true);
  }

  function inspect(type, id) {
    selected = { type, id };
    variantId = null;
    render();
  }

  picker.addEventListener('change', async () => {
    activeId = picker.value;
    await refresh(sets, true);
  });
  inspector.addEventListener('change', event => {
    if (event.target.matches('[data-tree-variant]')) {
      variantId = event.target.value;
      renderInspector();
      inspector.querySelector('select')?.focus();
    }
  });
  root.addEventListener('click', event => {
    const control = event.target.closest('[data-tree]');
    if (!control || control.disabled) return;
    const { tree, id } = control.dataset;
    if (tree === 'new') { form.hidden = false; form.elements.name.focus(); }
    if (tree === 'cancel-create') form.hidden = true;
    if (tree === 'export') exportSet(currentSet());
    if (tree === 'route' && graph) openRoute(currentSet(), graph);
    if (['zoom-out', 'zoom-reset', 'zoom-in'].includes(tree)) {
      zoom = tree === 'zoom-reset' ? 1 : Math.min(2, Math.max(.5, zoom + (tree === 'zoom-in' ? .15 : -.15)));
      render();
    }
    if (tree === 'close') { selected = null; connectionSource = null; message(''); render(); }
    if (tree === 'track') openTrack(id);
    if (tree === 'start-connection') { connectionSource = id; message('Select the destination occurrence.'); }
    if (tree === 'connect') void run(async () => {
      graph = await api(`${path()}/edges`, { method: 'POST', body: {
        source_entry_id: connectionSource, target_entry_id: id, revision: graph.revision,
      } });
      const edge = graph.edges.find(item => item.source_entry_id === connectionSource && item.target_entry_id === id);
      connectionSource = null;
      if (edge) inspect('edge', edge.id);
      message('Connection created.');
      await setsChanged();
    });
    if (['edit', 'alternative', 'draft', 'rehearse', 'verify'].includes(tree)) {
      const edge = graph?.edges.find(item => item.id === id);
      if (edge) void run(() => editor(edge, tree));
    }
  });
  form.addEventListener('submit', event => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    void run(async () => {
      const set = await api('/sets', { method: 'POST', body: { name: form.elements.name.value } });
      activeId = set.id;
      form.reset();
      form.hidden = true;
      await refresh([...sets, set], true);
      await setsChanged();
    });
  });
  surface.addEventListener('dragover', event => {
    if (!surface.classList.contains('set-drop-enabled') || !event.dataTransfer.types.includes(transferType)) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'copy';
  });
  surface.addEventListener('drop', event => {
    const id = event.dataTransfer.getData(transferType);
    if (!id) return;
    event.preventDefault();
    const branch = event.altKey || Boolean(event.target.closest('.graph-node'));
    void addTrack(getTrack(id), branch);
  });
  surface.addEventListener('pointerdown', event => {
    if (event.button !== 0 || event.pointerType === 'touch' || event.target.closest('[data-action]')) return;
    pan = { id: event.pointerId, x: event.clientX + surface.scrollLeft, y: event.clientY + surface.scrollTop };
    surface.setPointerCapture(event.pointerId);
  });
  surface.addEventListener('pointermove', event => {
    if (pan?.id === event.pointerId) surface.scrollTo(pan.x - event.clientX, pan.y - event.clientY);
  });
  surface.addEventListener('lostpointercapture', () => { pan = null; });

  return {
    root, refresh, inspect, addTrack,
    async openVariant(variant) {
      await run(async () => {
        activeId = variant.set_id;
        await refresh(sets, true);
        const edge = graph?.edges.find(item => item.variants.some(candidate => candidate.id === variant.id));
        if (!edge) throw new Error('Restore both occurrences to reopen this automation.');
        selected = { type: 'edge', id: edge.id };
        variantId = variant.id;
        await editor(edge, 'rehearse');
      });
    },
    get canAdd() { return Boolean(currentSet() && !currentSet().locked); },
    dragTrack(event, id) {
      event.dataTransfer.setData(transferType, id);
      event.dataTransfer.effectAllowed = 'copy';
    },
  };
}
