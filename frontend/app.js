import { renderGraph } from './graph.js';
import { createFolderAnalysis } from './library.js';
import { createPlayer } from './player.js';
import { createHistory } from './history.js';
import { createPreparation } from './preparation.js';
import { createExportWizard } from './export-ui.js';
import { createActiveSet } from './active-set.js';
import { createAutomation } from './automation.js';
import { createRouteTools } from './route-ui.js';
import { createDraftDialog } from './draft-ui.js';
import { createCollectionTools } from './collection-tools.js';

const icons = {
  mark: '<path d="M3 12h3l2.6-5 3.3 10 3.4-13 2.5 8H21"/>',
  library: '<path d="M5 4v16M10 4v16M15 5l4 14"/>',
  graph: '<circle cx="5" cy="12" r="2.5"/><circle cx="18.5" cy="5" r="2.5"/><circle cx="18.5" cy="19" r="2.5"/><path d="m7.3 10.8 8.9-4.6m-8.9 7 8.9 4.6"/>',
  check: '<path d="m5 12 4 4L19 6"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  search: '<circle cx="10.5" cy="10.5" r="5.5"/><path d="m15 15 4 4"/>',
  upload: '<path d="M12 16V4m-5 5 5-5 5 5M4 15v5h16v-5"/>',
  arrow: '<path d="M4 12h15m-6-6 6 6-6 6"/>',
  chevron: '<path d="m9 6 6 6-6 6"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
  pencil: '<path d="m13 6 5 5M4 20l4.5-1 11-11a2.1 2.1 0 0 0-4-4l-11 11L4 20Z"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
  disc: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2"/><path d="M7 10a5.4 5.4 0 0 1 3-3m4 10a5.4 5.4 0 0 0 3-3"/>',
  refresh: '<path d="M19 8a8 8 0 1 0 1 7m-1-11v4h-4"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-9v.1"/>',
  branch: '<circle cx="6" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="5" r="2"/><path d="M6 7v10m12-10c0 9-12 4-12 10"/>',
  folder: '<path d="M3 6h7l2 2h9v12H3z"/>',
  list: '<path d="M9 6h11M9 12h11M9 18h11M4 6h.1M4 12h.1M4 18h.1"/>',
  settings: '<path d="M5 4v16M12 4v16M19 4v16M3 9h4m3 6h4m3-5h4"/>',
  undo: '<path d="M8 5 3 10l5 5m-5-5h12a5 5 0 0 1 0 10"/>',
  redo: '<path d="m16 5 5 5-5 5m5-5H9a5 5 0 0 0 0 10"/>',
  download: '<path d="M12 4v12m-4-4 4 4 4-4M4 16v4h16v-4"/>',
};

function icon(name) {
  return `<svg class="icon" aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">${icons[name] ?? ''}</svg>`;
}

const escape = value => String(value ?? '').replace(/[&<>"']/g, character => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
})[character]);

const $ = selector => document.querySelector(selector);
const state = {
  route: 'workspace',
  tracks: [],
  transitions: [],
  graph: null,
  selection: null,
  openApproved: null,
  graphFocus: null,
  query: '',
  trackFilter: 'all',
  classification: { categories: [], tracks: {}, playlists: [] },
  classFilter: '',
  playlistFilter: '',
  collectionSelection: new Set(),
  filteredTrackIds: [],
  trackDetails: false,
  sort: { key: 'title', ascending: true },
  layout: { library: 29, suggestions: 26, details_open: false },
  loading: true,
  busy: null,
  graphRequest: 0,
  graphError: '',
  dataError: '',
  editing: null,
  editingSections: null,
  connection: null,
  libraryChanged: false,
  media: new Map(),
};

const methodNames = {
  blend: 'Blend', echo_out: 'Echo out', hard_cut: 'Hard cut', loop_transition: 'Loop transition',
};
const factorNames = {
  harmony: 'Harmony', tempo: 'Tempo', phrasing: 'Phrasing', energy: 'Energy',
  vocals: 'Vocals', genre: 'Genre', execution: 'Execution',
};

function methodName(method) {
  return methodNames[method] ?? method ?? 'Transition';
}

function trackById(id) {
  return state.tracks.find(track => track.id === id);
}

function needsReview(transition) {
  return transition.warnings?.some(warning =>
    warning.startsWith('Saved settings differ') || warning.startsWith('Saved recipe uses an older track BPM'),
  );
}

function reviewBadge(transition) {
  return transition && needsReview(transition) ? '<span class="review-tag">Review settings</span>' : '';
}

function number(value, digits = 1) {
  if (value == null || value === '') return '—';
  return Number(value).toLocaleString(undefined, { maximumFractionDigits: digits });
}

function time(seconds) {
  if (seconds == null || !Number.isFinite(Number(seconds))) return '—';
  const whole = Math.max(0, Math.floor(seconds));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
}

function sectionTime(seconds) {
  const tenths = Math.round(Number(seconds) * 10);
  const stamp = time(tenths / 10);
  return tenths % 10 ? `${stamp}.${tenths % 10}` : stamp;
}

function subtitle(track) {
  return [track.artist || 'Unknown artist', track.version].filter(Boolean).join(' · ');
}

async function api(path, options) {
  const request = { ...options };
  if (request.body && !(request.body instanceof FormData)) {
    request.headers = { 'Content-Type': 'application/json' };
    request.body = JSON.stringify(request.body);
  }
  const response = await fetch(`/api${path}`, request);
  if (response.status === 204) return null;
  const body = await response.json().catch(() => null);
  if (response.ok) return body;
  const detail = body?.detail;
  const message = Array.isArray(detail)
    ? detail.map(item => item.msg).join(' · ')
    : detail;
  throw new Error((typeof message === 'string' ? message : message?.message) || `Request failed (${response.status})`);
}

function setNotice(message, error = false, details = []) {
  const notice = $('#notice');
  notice.hidden = !message;
  notice.classList.toggle('notice-error', error);
  notice.innerHTML = message
    ? `${icon('info')}<div>${escape(message)}${details.length ? `<ul>${details.map(item => `<li>${escape(item)}</li>`).join('')}</ul>` : ''}</div><button class="button icon-button" type="button" aria-label="Dismiss message" data-action="dismiss">${icon('close')}</button>`
    : '';
}

let layoutWrite = Promise.resolve();
function saveLayout(change) {
  if (Object.entries(change).every(([key, value]) => state.layout[key] === value)) return;
  Object.assign(state.layout, change);
  const body = { ...state.layout };
  layoutWrite = layoutWrite.then(() => api('/workspace/layout', { method: 'PUT', body }))
    .catch(error => setNotice(`Could not save the workspace layout. ${error.message}`, true));
}

function readRoute() {
  const route = location.hash.slice(1);
  state.route = ['workspace', 'sets', 'library', 'graph', 'approved'].includes(route) ? route : 'workspace';
}

function renderHeading() {
  const headings = {
    workspace: ['Set workspace', ''],
    sets: ['Sets', ''],
    library: ['Folder analysis', 'Run a 20-file benchmark or analyze a folder in the background.'],
    graph: ['Transition graph', 'Explore the paths you’ve approved. Select a track or arrow to inspect it.'],
    approved: ['Approved transitions', 'Review the transition recipes saved for your set.'],
  };
  const [title, description] = headings[state.route];
  const connect = ['graph', 'approved'].includes(state.route) && state.tracks.length > 1
    ? `<button class="button" type="button" data-action="connect" ${state.busy ? 'disabled' : ''}>${icon('branch')} Connect tracks</button>` : '';
  $('#page-title').innerHTML = `<div><h1>${title}</h1>${description ? `<p>${description}</p>` : ''}</div><div class="heading-actions">${['workspace', 'sets', 'graph', 'approved'].includes(state.route) ? `<div class="history-actions">${['undo', 'redo'].map(direction => {
    const label = history.next(direction);
    const title = label ? `${direction === 'undo' ? 'Undo' : 'Redo'} ${label}` : direction === 'undo' ? 'Undo' : 'Redo';
    return `<button type="button" class="button icon-button" data-action="${direction}" aria-label="${escape(title)}" title="${escape(title)}" ${!label || history.pending || state.busy ? 'disabled' : ''}>${icon(direction)}</button>`;
  }).join('')}</div>` : ''}${connect}</div>`;
  document.title = `DJAI — ${title}`;
}

function render() {
  const active = document.activeElement;
  const scrollPositions = ['#track-list', '.recommendation-list', '.graph-scroll'].map(selector => {
    const element = $(selector);
    return [selector, element?.scrollLeft ?? 0, element?.scrollTop ?? 0];
  });
  const data = active?.dataset;
  const selector = active?.id ? `#${CSS.escape(active.id)}` : data?.action
    ? `[data-action="${CSS.escape(data.action)}"]${data.id ? `[data-id="${CSS.escape(data.id)}"]` : ''}` : '';
  const approvedCount = state.transitions.filter(item => item.status === 'approved').length;
  $('#approved-count').hidden = approvedCount === 0;
  $('#approved-count').textContent = approvedCount;
  for (const link of document.querySelectorAll('[data-route]')) {
    const current = link.dataset.route === state.route;
    if (current) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  $('#import-top').disabled = state.busy !== null;
  renderHeading();
  if (state.route !== 'library') folderAnalysis.hide();
  for (const view of document.querySelectorAll('.view')) {
    view.hidden = view.id !== state.route;
    if (view.hidden && !['workspace', 'sets'].includes(view.id)) view.innerHTML = '';
  }
  if (state.route === 'library') {
    folderAnalysis.show();
  } else if (state.loading) {
    $(`#${state.route}`).innerHTML = '<div class="loading-surface" role="status">Loading workspace…</div>';
  } else if (state.dataError) {
    $(`#${state.route}`).innerHTML = emptyPanel('info', 'Workspace unavailable', state.dataError,
      `<button class="button" type="button" data-action="retry">${icon('refresh')} Try again</button>`);
  } else if (state.route === 'workspace') {
    renderWorkspace();
  } else if (state.route === 'sets') {
    preparation.showSets();
  } else if (state.route === 'approved') {
    renderApproved();
  } else {
    renderGraphView();
  }
  for (const [scrollSelector, left, top] of scrollPositions) {
    $(scrollSelector)?.scrollTo(left, top);
  }
  if (selector && !document.contains(active)) document.querySelector(selector)?.focus({ preventScroll: true });
}

function emptyPanel(symbol, title, copy, actions = '') {
  return `<div class="empty-panel">
    <span class="empty-icon">${icon(symbol)}</span>
    <h2>${escape(title)}</h2>
    <p>${escape(copy)}</p>
    ${actions ? `<div class="empty-actions">${actions}</div>` : ''}
  </div>`;
}

function renderWorkspace() {
  const track = trackById(state.selection);
  if (!$('#workspace .set-workspace')) {
    $('#workspace').innerHTML = `<div class="set-workspace">
      <div id="active-set-slot"></div>
      <aside class="panel collection-panel" aria-label="Collection">
        <div class="panel-heading collection-heading"><h2>Collection</h2><span id="library-count" class="count"></span>
          <div class="library-toolbar"><label class="search-box">${icon('search')}<input id="track-search" type="search" placeholder="Search tracks" aria-label="Search tracks"></label>
            <select id="class-filter" aria-label="Filter by classification"></select>
            <select id="playlist-filter" aria-label="Filter by smart playlist" hidden></select>
            <details class="columns-menu"><summary>Columns</summary><div id="column-controls"></div></details>
            <button class="button" type="button" data-action="collection-tools">Collection tools</button>
          </div>
        </div>
        <div id="track-list" class="track-list collection-scroll" tabindex="0" aria-label="Track table"></div>
        <div id="library-footer" class="library-footer"></div>
      </aside>
      <section id="track-inspector" class="panel inspector workspace-track-inspector" aria-label="Track details" hidden>
        <div class="panel-heading"><h2>Track details</h2><button type="button" class="button ghost" data-action="close-track-details">Close</button></div>
        <div id="track-summary"></div>
        <div id="player-slot"></div>
        <div id="cue-slot"></div>
        <details class="workspace-assistant"><summary>Transition planning</summary><div id="preparation-slot"></div></details>
      </section>
    </div>`;
    $('#active-set-slot').append(activeSet.root);
    $('#player-slot').append(playerHost);
    $('#preparation-slot').append(preparation.host);
    $('#cue-slot').append(preparation.cueHost);
  }
  $('#track-search').value = state.query;
  $('#track-search').disabled = !state.tracks.length;
  $('#class-filter').innerHTML = `<option value="">All classifications</option><option value="unclassified">Unclassified</option>
    ${state.classification.categories.map(category => `<option value="${escape(category.id)}">${escape(category.name)}</option>`).join('')}`;
  $('#class-filter').value = state.classFilter;
  const playlists = $('#playlist-filter');
  playlists.hidden = !state.classification.playlists.length;
  playlists.innerHTML = `<option value="">All playlists</option>${state.classification.playlists.map(item =>
    `<option value="${escape(item.id)}">${escape(item.name)}</option>`).join('')}`;
  playlists.value = state.playlistFilter;
  $('#class-filter').disabled = !state.tracks.length;
  $('#column-controls').innerHTML = trackColumns.filter(([key]) => !initialColumns.includes(key)).map(([key, label]) =>
    `<label><input type="checkbox" data-column="${key}" ${extraColumns.has(key) ? 'checked' : ''}> ${label}</label>`).join('');
  $('#library-count').textContent = state.tracks.length;
  $('#library-footer').hidden = Boolean(state.tracks.length);
  $('#library-footer').innerHTML = state.tracks.length ? '' : `<div class="empty-actions">
    <button type="button" class="button primary" data-action="import">${icon('plus')} Browse audio</button>
    <button type="button" class="button ghost" data-action="demo" ${state.busy ? 'disabled' : ''}>${state.busy === 'demo' ? 'Loading demo…' : 'Load demo library'}</button>
  </div>`;
  $('#track-inspector').hidden = !track || !state.trackDetails;
  $('#track-summary').innerHTML = track ? `
    <div class="track-context-actions">
      <button class="button" type="button" data-action="load-A" data-id="${escape(track.id)}">Load A</button>
      <button class="button" type="button" data-action="load-B" data-id="${escape(track.id)}">Load B</button>
      <button class="button" type="button" data-action="add-to-set" data-id="${escape(track.id)}" ${activeSet.canAdd ? '' : 'disabled'}>Add to set</button>
      <button class="button" type="button" data-action="track-classification" data-id="${escape(track.id)}">Edit classification</button>
    </div>${renderTrack(track)}` : '';
  preparation.setTrack(track ?? null);
  player.setTrack(preparation.withCues(track) ?? null);
  renderTrackList();
}

const initialColumns = ['title', 'artist', 'classification', 'bpm', 'key'];
const extraColumns = new Set();
try {
  for (const key of JSON.parse(localStorage.getItem('djai.extra-columns') || '[]')) extraColumns.add(key);
} catch { /* Column preferences are optional. */ }
const classRecord = track => state.classification.tracks[track.id];
const className = id => state.classification.categories.find(category => category.id === id)?.name;
const trackColumns = [
  ['title', 'Track', track => track.title], ['artist', 'Artist', track => track.artist],
  ['classification', 'Classification', track => className(classRecord(track)?.primary) ?? 'Unclassified'],
  ['bpm', 'BPM', track => track.bpm], ['key', 'Key', track => track.key],
  ['energy', 'Energy', track => track.energy], ['familiarity', 'Familiarity', track => track.familiarity],
  ['duration', 'Duration', track => track.duration], ['version', 'Version', track => track.version],
  ['analysis', 'Analysis', analysisStatus], ['tested', 'Tested', track => preparation.tested(track.id) ? 'Yes' : '—'],
];

function analysisStatus(track) {
  if (track.is_demo) return 'Demo';
  if (track.analysis?.musical_sections?.length || track.analysis?.dj_sections?.length) return 'Model';
  return track.analysis?.waveform?.length ? 'Basic' : '—';
}

function renderTrackList() {
  const root = $('#track-list');
  if (!root) return;
  if (!state.tracks.length) {
    root.innerHTML = '<p class="library-empty">Imported tracks appear here.</p>';
    return;
  }
  const query = state.query.trim().toLocaleLowerCase();
  const playlist = state.classification.playlists.find(item => item.id === state.playlistFilter);
  const members = playlist ? new Set(playlist.track_ids) : null;
  const tracks = state.tracks.filter(track => {
    const record = classRecord(track);
    const categoryMatch = !state.classFilter || (state.classFilter === 'unclassified' ? !record?.primary
      : record?.primary === state.classFilter || record?.secondary?.includes(state.classFilter));
    return categoryMatch && (!members || members.has(track.id)) && [track.title, track.artist, track.version, track.genre, track.key, className(record?.primary)]
      .some(value => String(value ?? '').toLocaleLowerCase().includes(query));
  });
  const columns = trackColumns.filter(([key]) => initialColumns.includes(key) || extraColumns.has(key));
  const value = trackColumns.find(([key]) => key === state.sort.key)[2];
  tracks.sort((a, b) => {
    const left = value(a);
    const right = value(b);
    if (left == null || right == null) return left == null ? Number(right != null) : -1;
    const order = typeof left === 'number' && typeof right === 'number'
      ? left - right : String(left).localeCompare(String(right), undefined, { numeric: true, sensitivity: 'base' });
    return (state.sort.ascending ? order : -order) || String(a.title).localeCompare(String(b.title));
  });
  state.filteredTrackIds = tracks.map(track => track.id);
  const rowHeight = 34;
  const start = tracks.length > 150 ? Math.max(0, Math.floor(root.scrollTop / rowHeight) - 8) : 0;
  const stop = tracks.length > 150 ? Math.min(tracks.length, start + Math.ceil(root.clientHeight / rowHeight) + 24) : tracks.length;
  const spacer = rows => rows > 0
    ? `<tr aria-hidden="true" class="collection-spacer"><td colspan="${columns.length}" style="height:${rows * rowHeight}px"></td></tr>`
    : '';
  root.innerHTML = `<table class="library-table collection-table" aria-rowcount="${tracks.length + 1}">
    <thead><tr>${columns.map(([key, label]) => {
      const sorted = state.sort.key === key;
      return `<th scope="col" ${sorted ? `aria-sort="${state.sort.ascending ? 'ascending' : 'descending'}"` : ''}><button type="button" data-action="sort-tracks" data-id="${key}">${label}${sorted ? `<span aria-hidden="true"> ${state.sort.ascending ? '↑' : '↓'}</span>` : ''}</button></th>`;
    }).join('')}</tr></thead>
    <tbody>${spacer(start)}${tracks.slice(start, stop).map((track, index) => `<tr aria-rowindex="${start + index + 2}" data-drag-track="${escape(track.id)}" draggable="true" class="${state.collectionSelection.has(track.id) || (track.id === state.selection && state.trackDetails) ? 'track-selected' : ''}">
      ${columns.map(([key, , read]) => {
        if (key === 'title') return `<td><button class="table-track-name" type="button" draggable="true" data-action="select" data-id="${escape(track.id)}">${escape(track.title)}</button></td>`;
        if (key === 'classification' && state.classification.categories.length) {
          const record = classRecord(track);
          return `<td><select class="classification-cell" data-classify="${escape(track.id)}" aria-label="Classify ${escape(track.title)}" ${record?.locked ? 'disabled' : ''}><option value="">Unclassified</option>
            ${state.classification.categories.map(category => `<option value="${escape(category.id)}" ${record?.primary === category.id ? 'selected' : ''}>${escape(category.name)}</option>`).join('')}
          </select></td>`;
        }
        const data = read(track);
        return `<td title="${escape(data)}">${escape(key === 'duration' ? time(data) : typeof data === 'number' ? number(data) : data || '—')}</td>`;
      }).join('')}</tr>`).join('')}${spacer(tracks.length - stop)}</tbody>
  </table>${tracks.length ? '' : '<p class="library-empty">No tracks match these filters.</p>'}`;
}

async function loadClassifications() {
  try {
    state.classification = await api('/classifications');
    if (state.route === 'workspace') renderWorkspace();
  } catch (error) {
    setNotice(error.message, true);
  }
}

async function classify(id, primary) {
  const before = state.classification.tracks[id];
  try {
    const result = await api('/classifications/tracks', { method: 'PUT', body: { changes: [{
      track_id: id, primary: primary || null, secondary: (before?.secondary ?? []).filter(value => value !== primary),
      revision: before?.revision ?? 0,
    }] } });
    Object.assign(state.classification.tracks, result.tracks);
    await loadClassifications();
    void activeSet.refresh(preparation.sets);
  } catch (error) {
    renderTrackList();
    setNotice(error.message, true);
  }
}

const sectionTypes = {
  songformer: { name: 'Musical sections', engine: 'SongFormer', key: 'musical_sections' },
  edmformer: { name: 'DJ sections', engine: 'EDMFormer', key: 'dj_sections' },
};

function segmentDisplay(segments, extent) {
  const sectionLabels = [...new Set(segments.map(segment => segment.label))];
  return `<div class="segment-bar" aria-hidden="true">
    ${segments.map(segment => `<span class="segment tone-${sectionLabels.indexOf(segment.label) % 6}" style="left:${Math.max(0, Math.min(100, Number(segment.start) / extent * 100))}%;width:${Math.max(0, Math.min(100, (Number(segment.end) - Number(segment.start)) / extent * 100))}%"></span>`).join('')}
  </div>
  <ul class="segment-legend">${segments.map(segment => `<li><i class="tone-${sectionLabels.indexOf(segment.label) % 6}" aria-hidden="true"></i><span>${escape(segment.label)}</span><span class="mono muted">${sectionTime(segment.start)}–${sectionTime(segment.end)}</span></li>`).join('')}</ul>`;
}

function modelSections(analysis, extent, model) {
  const { name, engine, key } = sectionTypes[model];
  const predicted = analysis[key] ?? [];
  const correction = analysis.section_feedback?.[model];
  const sections = correction?.sections ?? predicted;
  const provenance = analysis.section_provenance?.[model];
  return `<div class="model-sections">
    <div class="section-heading structure-heading"><h3>${name}</h3>
      ${predicted.length ? `<button class="button ghost" type="button" data-action="edit-sections" data-id="${model}" ${state.busy ? 'disabled' : ''}>${icon('pencil')} Correct</button>` : ''}
    </div>
    ${sections.length && extent > 0 ? `<p class="section-source" title="${escape(provenance?.engine_identity ?? engine)}">${engine} · ${correction ? 'Corrected' : 'Estimated'}${provenance?.model_version ? ` · ${escape(provenance.model_version)}` : ''}</p>${segmentDisplay(sections, extent)}` : `<p class="section-source">${engine} analysis unavailable for this track.</p>`}
  </div>`;
}

function waveDisplay(track) {
  const analysis = track.analysis ?? {};
  const { waveform = [], segments = [] } = analysis;
  const extent = Number(track.duration) || Math.max(0, ...segments.map(segment => Number(segment.end)));
  const waves = waveform.length
    ? `<svg class="waveplot" viewBox="0 0 ${waveform.length * 4} 100" preserveAspectRatio="none" role="img" aria-label="Audio amplitude over the track duration">
        <path class="wave-midline" d="M0 50H${waveform.length * 4}"/>
        ${waveform.map((amplitude, index) => {
          const height = Math.max(2, Math.min(Number(amplitude) * 91, 91));
          const x = index * 4 + 2;
          return `<path class="wave-bar" d="M${x} ${50 - height / 2}v${height}"/>`;
        }).join('')}
      </svg>` : '<p class="no-waveform">Waveform unavailable</p>';
  return `<section class="wave-section">
    <div class="section-heading"><h3>Waveform</h3><span class="mono muted">${time(track.duration)}</span></div>
    <div class="plot-surface">${waves}</div>
    <div class="time-axis">${(extent > 0 ? [0, .25, .5, .75, 1] : [0]).map(ratio => `<span>${time(extent * ratio)}</span>`).join('')}</div>
    ${Object.keys(sectionTypes).map(model => modelSections(analysis, extent, model)).join('')}
    ${segments.length && extent > 0 ? `<details class="energy-segments"><summary>${track.is_demo ? 'Demo energy regions' : 'Loudness regions'} · Basic analysis</summary>${segmentDisplay(segments, extent)}</details>` : ''}
  </section>`;
}

function renderTrack(track) {
  const warnings = track.analysis?.warnings ?? [];
  const performanceTempo = track.performance_bpm ?? track.bpm;
  const performanceKey = track.performance_key || track.key;
  const performanceCamelot = track.performance_camelot || track.key_camelot;
  const keyText = [track.key, track.key_camelot].filter(Boolean).join(' · ');
  const performanceKeyText = [performanceKey, performanceCamelot].filter(Boolean).join(' · ');
  return `<div class="track-heading">
    <div class="track-heading-text">
      <div class="section-heading track-label"><span class="muted">Track analysis</span>${track.is_demo ? '<span class="demo-tag">Demo metadata</span>' : ''}</div>
      <h2>${escape(track.title)}</h2>
      <p>${escape(subtitle(track))}${track.genre ? ` <span class="separator">/</span> ${escape(track.genre)}` : ''}</p>
    </div>
    <button type="button" class="button ghost edit-button" data-action="edit" ${state.busy ? 'disabled' : ''}>${icon('pencil')} Edit track</button>
  </div>
  <dl class="track-metrics">
    <div><dt>Native BPM</dt><dd class="mono">${number(track.bpm)}</dd></div>
    <div><dt>Detected key</dt><dd class="mono">${escape(keyText || '—')}</dd></div>
    <div><dt>Energy</dt><dd class="mono">${number(track.energy)}${track.energy == null ? '' : '<span class="muted"> / 10</span>'}</dd></div>
  </dl>
  <details id="analysis-details" class="analysis-details" ${state.layout.details_open ? 'open' : ''}><summary>Analysis details</summary>
  ${waveDisplay(track)}
  ${renderMusicalEvidence(track)}
  <div class="performance">
    <h3>Performance settings</h3>
    <dl class="performance-values">
      <div><dt>Tempo</dt><dd class="mono">${number(performanceTempo)}${performanceTempo == null ? '' : ' BPM'}</dd></div>
      <div><dt>Key</dt><dd class="mono">${escape(performanceKeyText || '—')}</dd></div>
      <div><dt>Key shift</dt><dd class="mono">${track.key_shift > 0 ? '+' : ''}${number(track.key_shift ?? 0)} st</dd></div>
    </dl>
  </div>
  ${warnings.length ? `<div class="analysis-note">
    <ul>${warnings.map(warning => `<li>${escape(warning)}</li>`).join('')}</ul>
  </div>` : ''}</details>`;
}

function renderMusicalEvidence(track) {
  const evidence = track.musical_evidence ?? track.analysis?.musical_evidence;
  if (!evidence) return '';
  const grid = evidence.beatgrid;
  return `<section class="musical-evidence">
    <h3>Musical evidence</h3>
    <p>${grid?.bpm != null ? `${number(grid.bpm)} BPM · estimated beat phase ${number(grid.phase_seconds, 3)} s` : 'Beat grid unknown'}</p>
    ${evidence.opportunities?.length ? `<ul>${evidence.opportunities.slice(0, 16).map(point =>
      `<li>${sectionTime(point.time)} · ${escape(point.label)} · ${escape(point.provenance)}</li>`).join('')}</ul>` : ''}
    ${evidence.local_windows?.length ? `<details><summary>Local tempo and key</summary><ul>${evidence.local_windows.map(window =>
      `<li>${time(window.start)}–${time(window.end)} · ${number(window.bpm?.value)} BPM · ${escape(window.key?.value ?? 'Unknown key')}</li>`).join('')}</ul></details>` : ''}
    ${track.is_demo ? '' : `<button class="button" type="button" data-action="refresh-evidence" data-id="${escape(track.id)}">${evidence.local_windows?.length ? 'Refresh musical evidence' : 'Analyze musical evidence'}</button>`}
  </section>`;
}

async function refreshEvidence(id) {
  const track = trackById(id);
  if (!track || state.busy) return;
  state.busy = 'evidence';
  setNotice('Analyzing the selected recording…');
  try {
    const force = Boolean((track.musical_evidence ?? track.analysis?.musical_evidence)?.local_windows?.length);
    const result = await api(`/tracks/${encodeURIComponent(id)}/musical-evidence/refresh?force=${force}`, { method: 'POST' });
    track.musical_evidence = result.musical_evidence;
    renderWorkspace();
    setNotice('Musical evidence updated.');
  } catch (error) {
    setNotice(error.message, true);
  } finally {
    state.busy = null;
  }
}

function renderBreakdown(transition) {
  const factors = Object.entries(transition.breakdown ?? {});
  const recipe = transition.recipe ?? [];
  const warnings = transition.warnings ?? [];
  const cueItems = [['Outgoing', transition.source_cue], ['Incoming', transition.target_cue]].filter(([, cue]) => cue);
  return `<div class="breakdown">
    ${cueItems.length ? `<h4>Handoff cues</h4><dl class="proposal-cues">${cueItems.map(([side, cue]) => `<div><dt>${side}</dt><dd class="mono">${sectionTime(cue.time)}</dd></div>`).join('')}</dl>` : ''}
    ${factors.length ? `<h4>Score breakdown</h4><dl class="factors">
      ${factors.map(([key, factor]) => `<div><dt>${escape(factorNames[key] ?? key)}</dt><dd class="mono">${factor.known === false || factor.score == null ? 'Unknown' : `${number(factor.score)}<span class="muted"> / ${number(factor.max)}</span>`}</dd>${factor.note ? `<dd class="factor-note">${escape(factor.note)}</dd>` : ''}</div>`).join('')}
    </dl>` : ''}
    ${recipe.length ? `<h4>Transition recipe</h4><ol class="recipe">${recipe.map(step => `<li>${escape(step)}</li>`).join('')}</ol>` : ''}
    ${transition.notes ? `<h4>Notes</h4><p class="transition-notes">${escape(transition.notes)}</p>` : ''}
    ${warnings.length ? `<ul class="warning-list">${warnings.map(warning => `<li>${escape(warning)}</li>`).join('')}</ul>` : ''}
  </div>`;
}

function renderApproved() {
  const approved = state.transitions.filter(item => item.status === 'approved');
  $('#approved').innerHTML = approved.length ? `<div class="panel approved-panel">
    <div class="approved-heading"><span>Transition</span><span>Method</span><span>Score</span></div>
    ${approved.map(item => {
      const source = trackById(item.source_id);
      const target = trackById(item.target_id);
      const open = state.openApproved === item.id;
      return `<article class="approved-item">
        <button type="button" class="approved-toggle" data-action="approved-detail" data-id="${escape(item.id)}" aria-expanded="${open}">
          <span class="approved-pair"><strong>${escape(source?.title || item.source_id)}</strong>${icon('arrow')}<strong>${escape(target?.title || item.target_id)}</strong>${reviewBadge(item)}</span>
          <span class="approved-method">${escape(methodName(item.method))}</span><span class="score">${number(item.score, 0)}<span> / 100</span></span>${icon(open ? 'down' : 'chevron')}
        </button>
        ${open ? `<div class="approved-detail">${renderBreakdown(item)}
          <div class="suggestion-actions">
            <button type="button" class="button ghost" data-action="graph-edge" data-id="${escape(item.id)}">${icon('graph')} Show in graph</button>
            <button type="button" class="button ghost" data-action="edit-connection" data-id="${escape(item.id)}" ${state.busy ? 'disabled' : ''}>${icon('pencil')} Edit connection</button>
            <button type="button" class="button danger ghost" data-action="revoke" data-id="${escape(item.id)}" ${state.busy ? 'disabled' : ''}>Reject transition</button>
          </div></div>` : ''}
      </article>`;
    }).join('')}
  </div>` : `<div class="panel single-empty">${emptyPanel('check', 'No approved transitions', 'Approve a next track in the workspace to save its transition recipe here.',
    `<a class="button primary" href="#workspace">Back to workspace ${icon('arrow')}</a>`)}</div>`;
}

function renderGraphView() {
  const view = $('#graph');
  if (state.graphError) {
    view.innerHTML = `<div class="panel single-empty">${emptyPanel('info', 'Graph unavailable', state.graphError, '<button type="button" class="button ghost" data-action="retry-graph">Try again</button>')}</div>`;
    return;
  }
  if (!state.graph) {
    view.innerHTML = '<div class="loading-surface" role="status">Loading graph…</div>';
    return;
  }
  const { nodes, edges, warnings } = state.graph;
  if (!nodes.length) {
    view.innerHTML = `<div class="panel single-empty">${emptyPanel('graph', 'No tracks to map', 'Import tracks and approve transitions to see your set take shape.',
      `<a class="button primary" href="#workspace">Back to workspace ${icon('arrow')}</a>`)}</div>`;
    return;
  }
  const focus = state.graphFocus;
  const node = focus?.type === 'node' ? nodes.find(item => item.id === focus.id) : null;
  const edge = focus?.type === 'edge' ? edges.find(item => item.id === focus.id) : null;
  view.innerHTML = `<div class="graph-layout">
    <div class="panel graph-panel">
      <div class="panel-heading"><h2>Set map</h2><span class="muted">${nodes.length} ${nodes.length === 1 ? 'track' : 'tracks'} · ${edges.length} ${edges.length === 1 ? 'transition' : 'transitions'}</span></div>
      <div class="graph-scroll" tabindex="0" aria-label="Scrollable directed transition graph">${renderGraph(nodes, edges, focus)}</div>
      ${!edges.length ? '<p class="graph-empty-note">Connect two tracks here or approve a suggestion in the workspace.</p>' : ''}
      ${warnings.length ? `<details class="graph-warnings"><summary>${warnings.length} graph ${warnings.length === 1 ? 'note' : 'notes'}</summary>
        <ul>${warnings.map(warning => `<li>${escape(warning.message)}</li>`).join('')}</ul>
      </details>` : ''}
    </div>
    <aside class="panel graph-inspector" aria-label="Graph selection">
      <div class="panel-heading"><h2>${edge ? 'Transition detail' : node ? 'Track detail' : 'Graph detail'}</h2></div>
      ${node ? `<div class="graph-detail-content">
        <h3>${escape(node.title)}</h3><p class="muted">${escape(subtitle(node))}</p>
        <p class="mono">${number(node.performance_bpm ?? node.bpm)} BPM <span class="separator">·</span> ${escape(node.performance_camelot || node.key_camelot || node.key || '—')}</p>
        <button type="button" class="button ghost" data-action="inspect-track" data-id="${escape(node.id)}">Open in workspace ${icon('arrow')}</button>
      </div>` : edge ? `<div class="graph-detail-content">
        <h3>${escape(trackById(edge.source_id)?.title)} <span class="separator">→</span> ${escape(trackById(edge.target_id)?.title)}</h3>
        <p class="muted">${escape(methodName(edge.method))} <span class="separator">·</span> ${number(edge.score, 0)} / 100</p>
        ${reviewBadge(edge)}
        ${renderBreakdown(edge)}
        <button type="button" class="button ghost" data-action="edit-connection" data-id="${escape(edge.id)}" ${state.busy ? 'disabled' : ''}>${icon('pencil')} Edit connection</button>
      </div>` : emptyPanel('branch', 'Select a track or arrow', 'Open a track’s settings or review the recipe connecting two tracks.')}
    </aside>
  </div>`;
}

async function loadGraph() {
  const request = ++state.graphRequest;
  state.graphError = '';
  render();
  try {
    const graph = await api('/graph');
    if (state.graphRequest !== request) return;
    state.graph = graph;
  } catch (error) {
    if (state.graphRequest !== request) return;
    state.graphError = error.message;
  }
  render();
}

async function loadWorkspace(preferredSelection = state.selection) {
  state.libraryChanged = false;
  try {
    const [tracks, transitions] = await Promise.all([api('/tracks'), api('/transitions')]);
    state.tracks = tracks;
    state.transitions = transitions;
    state.selection = trackById(preferredSelection)?.id ?? tracks[0]?.id ?? null;
    state.graph = null;
    state.dataError = '';
  } catch (error) {
    state.dataError = error.message;
  } finally {
    state.loading = false;
    render();
  }
  if (!state.dataError) {
    await Promise.all([
      preparation.refresh(),
      loadClassifications(),
      loadMediaInventory(),
      state.route === 'graph' ? loadGraph() : Promise.resolve(),
    ]);
  }
}

const folderAnalysis = createFolderAnalysis({
  api, root: $('#library'), icon, escape,
  tracksChanged: () => {
    state.libraryChanged = true;
    if (state.route === 'workspace' && !state.busy && !document.querySelector('dialog[open]')) void loadWorkspace();
  },
  openTrack: async id => {
    if (!trackById(id) || state.libraryChanged) await loadWorkspace(id);
    if (!trackById(id)) {
      setNotice('This track is no longer in the workspace.', true);
      return;
    }
    if (state.selection !== id) selectTrack(id);
    state.query = '';
    location.hash = 'workspace';
  },
});

function selectTrack(id, moveToInspector = false) {
  if (!trackById(id)) return;
  state.selection = id;
  state.trackDetails = true;
  render();
  if (moveToInspector && matchMedia('(max-width: 720px)').matches) {
    $('#track-inspector')?.scrollIntoView({ block: 'start' });
  }
}

async function importFiles(files, demo = false) {
  if (state.busy || (!demo && !files.length)) return;
  state.busy = demo ? 'demo' : 'import';
  setNotice(demo ? 'Loading the demo set…' : `Analyzing ${files.length} ${files.length === 1 ? 'file' : 'files'}…`);
  render();
  try {
    const form = new FormData();
    for (const file of files) form.append('files', file);
    const result = await api(demo ? '/demo' : '/import', { method: 'POST', body: demo ? undefined : form });
    if (result.tracks.length) {
      state.query = '';
      await loadWorkspace(result.tracks[0].id);
      if (state.route !== 'workspace') location.hash = 'workspace';
    }
    const count = result.tracks.length;
    const errors = result.errors ?? [];
    const message = demo && count ? 'Demo set loaded. These tracks use example metadata.'
      : count ? `Imported ${count} ${count === 1 ? 'track' : 'tracks'}.`
      : errors.length ? 'No files were imported.' : 'No new tracks were added.';
    setNotice(message, errors.length > 0, errors.map(item => `${item.filename}: ${item.message}`));
  } catch (error) {
    setNotice(error.message, true);
  } finally {
    state.busy = null;
    $('#file-input').value = '';
    render();
  }
}

function openEdit() {
  const track = trackById(state.selection);
  if (!track) return;
  state.editing = track.id;
  const form = $('#edit-form');
  for (const input of form.elements) {
    if (input instanceof HTMLInputElement && input.name) input.value = track[input.name] ?? '';
  }
  $('#edit-error').hidden = true;
  $('#delete-confirm').hidden = true;
  $('#edit-dialog').showModal();
}

function setEditBusy(value) {
  for (const button of $('#edit-form').querySelectorAll('button')) button.disabled = value;
}

async function updateTrack(remove = false) {
  if (state.busy || !state.editing) return;
  const trackId = state.editing;
  const dialog = $('#edit-dialog');
  const editError = $('#edit-error');
  const form = $('#edit-form');
  const fields = Object.fromEntries(new FormData(form));
  const numericFields = ['bpm', 'energy', 'performance_bpm', 'key_shift'];
  for (const field of numericFields) fields[field] = fields[field] === '' ? null : Number(fields[field]);
  if (fields.key === '') fields.key = null;
  state.busy = remove ? 'delete' : 'save';
  setEditBusy(true);
  editError.hidden = true;
  try {
    await api(`/tracks/${encodeURIComponent(trackId)}`, {
      method: remove ? 'DELETE' : 'PATCH',
      body: remove ? undefined : fields,
    });
    dialog.close();
    setNotice(remove ? 'Track removed.' : 'Track settings saved.');
    await loadWorkspace(remove ? null : trackId);
  } catch (error) {
    editError.textContent = error.message;
    editError.hidden = false;
  } finally {
    state.busy = null;
    setEditBusy(false);
    render();
  }
}

function openSections(model) {
  const track = trackById(state.selection);
  const type = sectionTypes[model];
  const predicted = track?.analysis?.[type.key];
  if (state.busy || !predicted?.length) return;
  const feedback = track.analysis?.section_feedback?.[model];
  const sections = feedback?.sections ?? predicted;
  state.editingSections = { trackId: track.id, model };
  $('#sections-heading').textContent = `Correct ${type.name.toLowerCase()}`;
  $('#sections-instructions').textContent = 'Enter times in seconds. Sections must stay in order and may meet at a shared boundary.';
  $('#section-edit-list').innerHTML = sections.map((section, index) => `<fieldset class="section-edit-row form-grid">
    <legend>${escape(section.label)} · ${sectionTime(section.start)}–${sectionTime(section.end)}</legend>
    <label class="span-two">Label<input name="label-${index}" value="${escape(section.label)}" required maxlength="100"></label>
    <label>Start (s)<input name="start-${index}" value="${escape(section.start)}" type="number" min="0" step="any" required></label>
    <label>End (s)<input name="end-${index}" value="${escape(section.end)}" type="number" min="0" step="any" required></label>
  </fieldset>`).join('');
  $('#clear-sections').hidden = !feedback;
  $('#sections-error').hidden = true;
  $('#sections-dialog').showModal();
}

async function persistSections(track, model, sections) {
  const before = trackById(track.id)?.analysis?.section_feedback?.[model]?.sections ?? [];
  const snapshot = items => items.map(({ label, start, end }) => ({ label, start, end }));
  const apply = async items => {
    const updated = await api(`/tracks/${encodeURIComponent(track.id)}/section_feedback`, {
      method: 'PATCH', body: { model, sections: snapshot(items) },
    });
    state.tracks = state.tracks.map(item => item.id === track.id ? { ...item, ...updated } : item);
    render();
    return preparation.withCues(trackById(track.id));
  };
  const result = await apply(sections);
  if (JSON.stringify(snapshot(before)) !== JSON.stringify(snapshot(sections))) {
    history.record('section edit', () => apply(before), () => apply(sections));
  }
  return result;
}

async function loadMediaInventory() {
  try {
    const { items } = await api('/media/inventory');
    state.media = new Map(items.map(item => [item.track_id, item.status]));
    renderTrackList();
  } catch (error) {
    if (state.trackFilter === 'unavailable') setNotice(error.message, true);
  }
}

async function relinkAudio(track) {
  const bridge = window.pywebview?.api;
  if (!bridge?.choose_audio) {
    setNotice('Open DJAI on your computer to relink a local audio file.', true);
    return;
  }
  const path = await bridge.choose_audio();
  if (!path) return;
  const result = await api('/media/relink', { method: 'POST', body: { path, track_id: track.id } });
  if (!result.matched.includes(track.id)) throw new Error('No matching audio was found for this track.');
  const updated = trackById(track.id);
  state.media.set(track.id, 'available');
  renderTrackList();
  setNotice('Audio source relinked.');
  return preparation.withCues(updated);
}

async function saveSections(clear = false) {
  if (state.busy || !state.editingSections) return;
  const { trackId, model } = state.editingSections;
  const form = $('#sections-form');
  const error = $('#sections-error');
  const sections = clear ? [] : [...form.querySelectorAll('.section-edit-row')].map((row, index) => ({
    label: form.elements[`label-${index}`].value.trim(),
    start: Number(form.elements[`start-${index}`].value),
    end: Number(form.elements[`end-${index}`].value),
  }));
  const controls = [...form.querySelectorAll('input, button')];
  const duration = trackById(trackId)?.duration;
  error.hidden = true;
  if (sections.some((section, index) => !section.label || section.end <= section.start || (duration && section.end > duration) || (index > 0 && section.start < sections[index - 1].end))) {
    error.textContent = 'Use labels and non-overlapping time ranges within the track duration.';
    error.hidden = false;
    return;
  }
  state.busy = 'sections';
  for (const control of controls) control.disabled = true;
  try {
    await persistSections(trackById(trackId), model, sections);
    $('#sections-dialog').close();
    setNotice(clear ? 'Model sections restored.' : 'Section corrections saved.');
  } catch (failure) {
    error.textContent = failure.message;
    error.hidden = false;
  } finally {
    state.busy = null;
    for (const control of controls) control.disabled = false;
    render();
  }
}

function populateConnectionTracks(side, selected = $(`#connect-${side}`).value) {
  const search = $(`#connect-${side}-search`).value.trim().toLocaleLowerCase();
  const tracks = state.tracks.filter(track => track.id === selected || [track.title, track.artist, track.version]
    .some(value => String(value ?? '').toLocaleLowerCase().includes(search)));
  const select = $(`#connect-${side}`);
  select.innerHTML = `<option value="">${tracks.length ? 'Choose a track' : 'No tracks match'}</option>${tracks.map(track => `<option value="${escape(track.id)}">${escape(track.title)} · ${escape(subtitle(track))}</option>`).join('')}`;
  select.value = selected;
}

function connectionFields() {
  const fields = Object.fromEntries(new FormData($('#connect-form')));
  return { ...fields, method: fields.method || null };
}

function updateConnectionPair() {
  const { source_id, target_id } = connectionFields();
  const connection = state.connection;
  const previous = connection.pair;
  const next = JSON.stringify([source_id, target_id]);
  const existing = state.transitions.find(item => item.source_id === source_id && item.target_id === target_id);
  if (previous !== next) {
    if (previous) connection.drafts.set(previous, { method: $('#connect-method').value, notes: $('#connect-notes').value });
    const draft = connection.drafts.get(next);
    $('#connect-method').value = draft?.method ?? existing?.method ?? '';
    $('#connect-notes').value = draft?.notes ?? existing?.notes ?? '';
    connection.pair = next;
  }
  const status = $('#connect-existing');
  const duplicate = source_id && source_id === target_id;
  status.hidden = !existing && !duplicate;
  status.textContent = duplicate ? 'Choose two different tracks.' : existing ? `Saved transition · ${existing.status}${needsReview(existing) ? ' · Settings changed since approval' : ''}` : '';
  $('#connect-save').textContent = existing?.status === 'approved' ? 'Update connection' : 'Approve connection';
  for (const button of [$('#connect-save'), $('[data-action="preview-connect"]')]) {
    button.disabled = !source_id || !target_id || Boolean(duplicate);
  }
  $('#connect-preview').innerHTML = '';
  $('#connect-error').hidden = true;
}

function openConnection(id) {
  if (state.busy || state.tracks.length < 2) return;
  const existing = state.transitions.find(item => item.id === id);
  const graphTrack = state.route === 'graph' && state.graphFocus?.type === 'node' ? state.graphFocus.id : null;
  state.connection = { pair: null, drafts: new Map() };
  for (const side of ['source', 'target']) $(`#connect-${side}-search`).value = '';
  populateConnectionTracks('source', existing?.source_id ?? graphTrack ?? state.selection ?? '');
  populateConnectionTracks('target', existing?.target_id ?? '');
  updateConnectionPair();
  $('#connect-dialog').showModal();
}

async function submitConnection(save) {
  if (state.busy || !state.connection) return;
  const { notes, ...fields } = connectionFields();
  if (!fields.source_id || !fields.target_id || fields.source_id === fields.target_id) return;
  const controls = [...$('#connect-form').querySelectorAll('input, select, textarea, button')];
  const preview = $('#connect-preview');
  const error = $('#connect-error');
  state.busy = 'connect';
  error.hidden = true;
  if (!save) preview.innerHTML = '<p class="muted">Calculating preview…</p>';
  for (const control of controls) control.disabled = true;
  try {
    const before = savedConnection(fields.source_id, fields.target_id);
    const body = save ? { ...fields, notes, status: 'approved' } : fields;
    if (save && before?.proposal && before.method === fields.method) delete body.method;
    const transition = await api(save ? '/transitions' : '/transitions/preview', { method: 'POST', body });
    if (!save) {
      preview.innerHTML = `<div class="section-heading"><h3>${escape(methodName(transition.method))}</h3><span class="score">${number(transition.score, 0)}<span> / 100</span></span></div>${renderBreakdown(transition)}`;
      return;
    }
    applyConnection(transition);
    trackConnectionEdit(before, transition);
    $('#connect-dialog').close();
    setNotice('Connection saved to your transition graph.');
    if (state.route === 'graph') {
      state.graphFocus = { type: 'edge', id: transition.id };
      await loadGraph();
    }
  } catch (failure) {
    if (!save) preview.innerHTML = '';
    error.textContent = failure.message;
    error.hidden = false;
  } finally {
    state.busy = null;
    for (const control of controls) control.disabled = false;
    render();
  }
}

function savedConnection(sourceId, targetId) {
  return state.transitions.find(item => item.source_id === sourceId && item.target_id === targetId);
}

function applyConnection(transition, sourceId = transition.source_id, targetId = transition.target_id) {
  state.transitions = state.transitions.filter(item => item.source_id !== sourceId || item.target_id !== targetId);
  if (transition) state.transitions.unshift(transition);
  state.graph = null;
}

function trackConnectionEdit(before, after) {
  const { source_id, target_id } = after;
  const apply = async transition => {
    const current = savedConnection(source_id, target_id);
    const result = await api('/transitions/restore', {
      method: 'POST', body: { source_id, target_id, transition: transition ?? null, expected_updated_at: current?.updated_at ?? null },
    });
    applyConnection(result.transition, source_id, target_id);
    if (state.route === 'graph') await loadGraph();
    else render();
  };
  history.record('connection edit', () => apply(before), () => apply(after));
}

async function approveProposal(proposal) {
  const { source_id, target_id, method, notes } = proposal;
  if (source_id === target_id) throw new Error('Save this repeat transition as an occurrence-specific alternative.');
  const before = savedConnection(source_id, target_id);
  const saved = await api('/transitions', { method: 'POST', body: { source_id, target_id, method, notes, proposal, status: 'approved' } });
  applyConnection(saved);
  trackConnectionEdit(before, saved);
  render();
  setNotice('Transition approved and added to your graph.');
}

async function decide(action, id) {
  if (state.busy || action !== 'revoke') return;
  const before = state.transitions.find(item => item.id === id);
  if (!before) return;
  state.busy = 'decision';
  render();
  try {
    const saved = await api(`/transitions/${encodeURIComponent(id)}`, { method: 'PATCH', body: { status: 'rejected' } });
    state.openApproved = null;
    applyConnection(saved);
    trackConnectionEdit(before, saved);
    if (state.route === 'graph') await loadGraph();
    setNotice('Transition rejected.');
  } catch (error) {
    setNotice(error.message, true);
  } finally {
    state.busy = null;
    render();
  }
}

function openImport() {
  if (!state.busy) $('#file-input').click();
}

function dispatch(action, id) {
  switch (action) {
    case 'undo':
    case 'redo': if (!state.busy && !preparation.busy) void history.change(action); break;
    case 'sort-tracks':
      state.sort = { key: id, ascending: state.sort.key !== id || !state.sort.ascending };
      renderTrackList();
      $(`[data-action="sort-tracks"][data-id="${CSS.escape(id)}"]`)?.focus({ preventScroll: true });
      break;
    case 'load-A':
    case 'load-B': void player.loadDeck(action.at(-1), preparation.withCues(trackById(id))); break;
    case 'assistant-settings': void preparation.showAssistantSettings(); break;
    case 'import': openImport(); break;
    case 'demo': void importFiles([], true); break;
    case 'select': selectTrack(id, true); break;
    case 'track-classification': collectionTools.open([id]); break;
    case 'refresh-evidence': void refreshEvidence(id); break;
    case 'collection-tools': collectionTools.open(state.collectionSelection.size ? [...state.collectionSelection] : state.filteredTrackIds); break;
    case 'close-track-details': state.trackDetails = false; render(); break;
    case 'add-to-set': void activeSet.addTrack(trackById(id)); break;
    case 'occurrence-edge': activeSet.inspect('edge', id); break;
    case 'occurrence-node': activeSet.inspect('node', id); break;
    case 'edit': openEdit(); break;
    case 'edit-sections': openSections(id); break;
    case 'restore-sections': void saveSections(true); break;
    case 'close-sections': $('#sections-dialog').close(); break;
    case 'connect': openConnection(); break;
    case 'edit-connection': openConnection(id); break;
    case 'close-connect': $('#connect-dialog').close(); break;
    case 'preview-connect': void submitConnection(false); break;
    case 'close-edit': $('#edit-dialog').close(); break;
    case 'ask-delete': $('#delete-confirm').hidden = false; $('#delete-confirm button').focus(); break;
    case 'cancel-delete': $('#delete-confirm').hidden = true; $("[data-action='ask-delete']").focus(); break;
    case 'delete': void updateTrack(true); break;
    case 'dismiss': setNotice(''); break;
    case 'retry': state.loading = true; render(); void loadWorkspace(); break;
    case 'retry-graph': void loadGraph(); break;
    case 'approved-detail': state.openApproved = id === state.openApproved ? null : id; render(); break;
    case 'revoke': void decide(action, id); break;
    case 'graph-edge':
      state.graphFocus = { type: 'edge', id };
      if (state.route !== 'graph') location.hash = 'graph';
      else render();
      break;
    case 'graph-node': state.graphFocus = { type: 'node', id }; render(); break;
    case 'inspect-track': selectTrack(id); location.hash = 'workspace'; break;
  }
}

for (const element of document.querySelectorAll('[data-icon]')) element.innerHTML = icon(element.dataset.icon);
$('#import-top').addEventListener('click', openImport);
$('#file-input').addEventListener('change', event => void importFiles([...event.target.files]));
$('#edit-form').addEventListener('submit', event => {
  event.preventDefault();
  void updateTrack();
});
$('#edit-dialog').addEventListener('cancel', event => {
  if (state.busy === 'save' || state.busy === 'delete') event.preventDefault();
});
$('#edit-dialog').addEventListener('close', () => { state.editing = null; });
for (const [name, action] of [['sections', saveSections], ['connect', () => submitConnection(true)]]) {
  $(`#${name}-form`).addEventListener('submit', event => {
    event.preventDefault();
    void action();
  });
  $(`#${name}-dialog`).addEventListener('cancel', event => {
    if (state.busy === name) event.preventDefault();
  });
}
$('#connect-dialog').addEventListener('close', () => { state.connection = null; });
$('#sections-dialog').addEventListener('close', () => { state.editingSections = null; });
$('#connect-form').addEventListener('input', event => {
  if (event.target.id === 'connect-source-search') populateConnectionTracks('source');
  else if (event.target.id === 'connect-target-search') populateConnectionTracks('target');
});
$('#connect-form').addEventListener('change', event => {
  if (event.target.matches('select')) updateConnectionPair();
});
document.addEventListener('input', event => {
  if (event.target.id === 'track-search') {
    state.query = event.target.value;
    $('#track-list').scrollTop = 0;
    renderTrackList();
  }
});
$('#workspace').addEventListener('change', event => {
  const control = event.target;
  if (control.id === 'class-filter') {
    state.classFilter = control.value;
    $('#track-list').scrollTop = 0;
    renderTrackList();
  } else if (control.id === 'playlist-filter') {
    state.playlistFilter = control.value;
    $('#track-list').scrollTop = 0;
    renderTrackList();
  } else if (control.dataset.column) {
    if (control.checked) extraColumns.add(control.dataset.column);
    else extraColumns.delete(control.dataset.column);
    try { localStorage.setItem('djai.extra-columns', JSON.stringify([...extraColumns])); } catch { /* Optional. */ }
    renderTrackList();
  } else if (control.dataset.classify) {
    void classify(control.dataset.classify, control.value);
  }
});
$('#workspace').addEventListener('dragstart', event => {
  const row = event.target.closest('[data-drag-track]');
  if (row) activeSet.dragTrack(event, row.dataset.dragTrack);
});
let collectionFrame = 0;
$('#workspace').addEventListener('scroll', event => {
  if (event.target.id !== 'track-list' || state.tracks.length <= 150 || collectionFrame) return;
  collectionFrame = requestAnimationFrame(() => { collectionFrame = 0; renderTrackList(); });
}, true);
$('#workspace').addEventListener('toggle', event => {
  if (event.target.id !== 'analysis-details') return;
  saveLayout({ details_open: event.target.open });
}, true);

document.addEventListener('click', event => {
  const control = event.target.closest('[data-action]');
  if (control?.dataset.action === 'select' && (event.metaKey || event.ctrlKey || event.shiftKey)) {
    const { id } = control.dataset;
    if (state.collectionSelection.has(id)) state.collectionSelection.delete(id);
    else state.collectionSelection.add(id);
    control.closest('tr')?.classList.toggle('track-selected', state.collectionSelection.has(id));
    $('[data-action="collection-tools"]').textContent = state.collectionSelection.size
      ? `Collection tools (${state.collectionSelection.size})` : 'Collection tools';
    return;
  }
  if (control && !control.disabled) dispatch(control.dataset.action, control.dataset.id);
});
document.addEventListener('keydown', event => {
  if ((event.key === 'Enter' || event.key === ' ') && event.target.matches('svg [role="button"]')) {
    event.preventDefault();
    const { action, id } = event.target.dataset;
    dispatch(action, id);
  }
});
window.addEventListener('hashchange', () => {
  const previousRoute = state.route;
  readRoute();
  if (previousRoute === 'library' && state.route !== 'library' && state.libraryChanged) void loadWorkspace();
  else if (state.route === 'graph' && !state.loading && !state.dataError && !state.graph) void loadGraph();
  else render();
});

function fileDrag(event) {
  return [...(event.dataTransfer?.types ?? [])].includes('Files');
}

let dragDepth = 0;
window.addEventListener('dragenter', event => {
  if (!fileDrag(event) || state.busy) return;
  dragDepth++;
  document.body.classList.toggle('files-hover', state.route === 'workspace');
});
window.addEventListener('dragover', event => {
  if (!fileDrag(event)) return;
  event.preventDefault();
  event.dataTransfer.dropEffect = state.busy ? 'none' : 'copy';
});
window.addEventListener('dragleave', event => {
  if (!fileDrag(event)) return;
  dragDepth = Math.max(0, dragDepth - 1);
  if (!dragDepth) document.body.classList.remove('files-hover');
});
window.addEventListener('drop', event => {
  if (!fileDrag(event)) return;
  event.preventDefault();
  dragDepth = 0;
  document.body.classList.remove('files-hover');
  void importFiles([...event.dataTransfer.files]);
});

const history = createHistory({
  update: () => {
    renderHeading();
    preparation.renderCues();
  },
  notify: setNotice,
});
const playerHost = document.createElement('div');
playerHost.className = 'player-host';
const player = createPlayer({
  api, host: playerHost, rehearsalHost: $('#persistent-decks'), persistentDecks: true, onStatus: setNotice,
  onBoundaryChange: (track, lane, sections) => persistSections(track, lane, sections),
  onCueChange: (track, seconds) => preparation.saveAuditionCue(track, seconds),
  onRelink: relinkAudio,
  onPlanChange: plan => preparation.updateAuditionPlan(plan),
});
const exportWizard = createExportWizard({ api, escape, icon });
const collectionTools = createCollectionTools({ api, escape, data: () => state.classification,
  reload: loadClassifications, reloadTracks: loadWorkspace, recordHistory: (...args) => history.record(...args) });
const preparation = createPreparation({
  api, escape, icon, number, time: sectionTime, methodName, history, getTracks: () => state.tracks,
  getFilteredIds: () => state.filteredTrackIds,
  notify: setNotice, player, setsRoot: $('#sets'), onChange: () => {
    if (state.route === 'workspace' && !state.loading && !state.dataError) renderWorkspace();
    void activeSet.refresh(preparation.sets);
  },
  busy: () => Boolean(state.busy || history.pending),
  onInspect: id => { selectTrack(id); location.hash = 'workspace'; },
  onApprove: approveProposal,
  onExport: set => exportWizard.open(set),
  onAutomation: variant => activeSet.openVariant(variant),
  onAddBranch: id => activeSet.addTrack(trackById(id), true),
});
const automation = createAutomation({ api, escape, notify: setNotice });
const draft = createDraftDialog({ api, escape });
const routeTools = createRouteTools({ api, escape, methodName, time, openExport: exportWizard.open });
const activeSet = createActiveSet({
  api, escape, getTrack: id => {
    const track = trackById(id);
    return track ? { ...track, classification: className(classRecord(track)?.primary) } : null;
  }, methodName,
  openTrack: id => selectTrack(id, true),
  openAutomation: options => automation.open(options),
  openDraft: draft.open,
  openRoute: routeTools.open,
  exportSet: set => exportWizard.open(set),
  setsChanged: () => preparation.refresh(),
  setSelected: id => preparation.chooseSet(id),
});
readRoute();
render();
api('/workspace/layout')
  .then(layout => { state.layout = layout; })
  .catch(error => setNotice(error.message, true))
  .finally(() => loadWorkspace());
