const LANES = {
  songformer: { title: 'Musical', engine: 'SongFormer', field: 'musical_sections' },
  edmformer: { title: 'DJ', engine: 'EDMFormer', field: 'dj_sections' },
};
const SECTIONS = {
  intro: ['Intro', '#a1a8b5'],
  verse: ['Verse', '#6ea8f5'],
  'pre-chorus': ['Pre-chorus', '#e2ad65'],
  chorus: ['Chorus', '#f5b763'],
  bridge: ['Bridge', '#b99bf1'],
  inst: ['Instrumental', '#5fcebc'],
  instrumental: ['Instrumental', '#5fcebc'],
  outro: ['Outro', '#a1a8b5'],
  buildup: ['Build-up', '#e5cb67'],
  drop: ['Drop', '#f48f7e'],
  breakdown: ['Breakdown', '#73d1e5'],
  silence: ['Silence', '#818895'],
};
const METHODS = {
  blend: 'Blend', hard_cut: 'Hard cut', echo_out: 'Echo out', loop_transition: 'Loop transition',
};
const ZOOM = [12, 24, 48, 96];
const clipLimit = 90;
const overlapLimit = clipLimit - 8;
const deckNames = ['A', 'B'];
const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
const key = value => String(value ?? '').toLowerCase().trim().replace(/build[ -]up/, 'buildup');
const sectionColor = label => SECTIONS[key(label)]?.[1] || '#a1a8b5';
const sectionName = label => SECTIONS[key(label)]?.[0] || label;
const wait = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));
const safe = value => String(value ?? '').replace(/[&<>"']/g, character =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[character]);
const clock = (seconds, precision = false) => {
  const tenths = Math.floor(Math.max(0, Number(seconds) || 0) * 10 + .00001);
  const whole = Math.floor(tenths / 10);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}${precision ? `.${tenths % 10}` : ''}`;
};
const trackPath = track => `/tracks/${encodeURIComponent(track.id)}`;
const mediaPath = track => `/media/${encodeURIComponent(track.id)}`;
const sectionsIn = (track, model) => track?.analysis?.section_feedback?.[model]?.sections
  ?? track?.analysis?.[LANES[model].field] ?? [];
const isCorrected = (track, model) => Boolean(track?.analysis?.section_feedback?.[model]?.sections);
const lengthOf = track => Number(track?.duration) || 0;
const isAvailable = source => source?.available === true;
const canStream = source => isAvailable(source) && source.playback_status === 'ready';
const cueTime = track => {
  const marks = trackCues(track);
  return marks[0]?.seconds ?? 0;
};
function trackCues(track) {
  const marks = track?.cues ?? track?.cue_markers ?? (track?.cue == null ? [] : [track.cue]);
  return (Array.isArray(marks) ? marks : [marks]).map((mark, index) => ({
    id: mark?.id ?? index,
    name: mark?.label ?? mark?.name ?? 'Cue',
    seconds: Number(mark?.time ?? mark?.seconds ?? mark?.position ?? mark),
    color: /^#[\da-f]{6}$/i.test(mark?.color) ? mark.color : '#c5f697',
    kind: mark?.kind ?? 'hot',
    slot: mark?.kind === 'hot' && Number.isInteger(mark.slot) ? 'ABCDEFGH'[mark.slot] : undefined,
  })).filter(mark => Number.isFinite(mark.seconds) && mark.seconds >= 0);
}

const waveMarkup = (kind, label) => `
  <div class="player-wave-frame" data-wave-frame="${kind}">
    <canvas data-wave="${kind}" tabindex="0" role="slider" aria-label="${label}"
      aria-valuemin="0" aria-valuemax="0" aria-valuenow="0"></canvas>
    <span class="player-wave-window" data-window hidden></span>
    <span class="player-playhead" data-playhead hidden></span>
    <span class="player-wave-empty" data-wave-empty hidden></span>
  </div><div class="player-axis" data-axis="${kind}" aria-hidden="true"></div>`;

const deckMarkup = name => `
  <section class="player-deck" data-deck="${name}" aria-label="Deck ${name}">
    <div class="player-deck-heading">
      <button class="player-deck-letter" data-player="activate" data-side="${name}"
        aria-label="Make deck ${name} active" aria-pressed="${name === 'A'}">${name}</button>
      <div class="player-deck-track"><strong data-deck-title>Empty deck</strong><span data-deck-source>Select a track to load.</span></div>
      <button class="player-button player-quiet" data-player="unload" data-side="${name}" aria-label="Unload deck ${name}" hidden>×</button>
    </div>
    <div class="player-deck-wave">
      <canvas data-deck-canvas aria-hidden="true"></canvas>
      <span class="player-deck-wave-empty" data-deck-wave-empty>Select a track and choose Load ${name}</span>
      <span class="player-deck-marker" data-deck-marker aria-hidden="true" hidden></span>
      <input type="range" data-deck-seek min="0" max="1" step="0.01" value="0" aria-label="Deck ${name} playhead" disabled>
    </div>
    <div class="player-deck-readout" data-deck-readout hidden>
      <span class="player-deck-tempo"><b data-deck-bpm>—</b> <small>BPM</small></span>
      <span class="player-deck-key" data-deck-key></span>
      <output data-deck-time aria-live="off">0:00.0</output>
    </div>
    <div data-deck-controls hidden>
      <div class="player-deck-tools">
        <button class="player-button" data-player="deck-play" data-side="${name}" data-deck-play>Play</button>
        <button class="player-button" data-player="deck-cue" data-side="${name}" title="Jump to deck cue">Cue</button>
        <button class="player-button" data-player="cue-here" data-side="${name}" title="Set deck cue at playhead">Set cue</button>
        <button class="player-button" data-player="solo" data-side="${name}" aria-pressed="false">Solo</button>
        <select data-mode aria-label="Deck ${name} playback settings"><option value="original">Original</option><option value="planned">Planned</option></select>
        <span class="player-deck-clip" data-deck-clip></span>
        <label class="player-deck-volume">Vol <input type="range" min="0" max="1" step=".01" value=".8" aria-label="Deck ${name} volume" data-volume></label>
      </div>
    </div>
  </section>`;

export function createPlayer({
  api, host, rehearsalHost, onBoundaryChange, onCueChange, onRelink, onStatus, onPlanChange, persistentDecks = false,
}) {
  const root = document.createElement('section');
  root.className = 'player-panel';
  root.setAttribute('aria-label', 'Track waveform and playback');
  root.innerHTML = `
    <header class="player-heading">
      <div class="player-heading-core"><h3>Waveform</h3><output class="player-time" data-track-time aria-live="off">0:00.0 / 0:00</output></div>
      <div class="player-controls">
        <button class="player-button player-primary" data-player="track-play">Play</button>
        <button class="player-button" data-player="save-cue" title="Save a cue at the playhead">Set cue</button>
        <label>Tint <select data-wave-tint aria-label="Waveform section tint"><option value="songformer">Musical</option><option value="edmformer">DJ</option><option value="none">None</option></select></label>
      </div>
    </header>
    <div class="player-track-status">
      <span data-track-status role="status"></span>
      <button class="player-button player-quiet" data-player="relink" hidden>Relink audio</button>
      <button class="player-button player-quiet" data-player="retry" hidden>Refresh audio</button>
      <button class="player-button player-quiet" data-player="stop-other" hidden></button>
    </div>
    <div class="player-wave-label">Whole track</div>
    ${waveMarkup('overview', 'Seek across the whole track')}
    <div class="player-wave-label player-detail-tools">
      <span>Detail <span data-detail-window></span></span>
      <div>
        <button class="player-button player-quiet" data-player="zoom-in" aria-label="Zoom in">+</button>
        <button class="player-button player-quiet" data-player="zoom-out" aria-label="Zoom out">−</button>
        <button class="player-button player-quiet" data-player="center" aria-label="Center detail on playhead">Center</button>
      </div>
    </div>
    ${waveMarkup('detail', 'Seek within the detail waveform')}
    <div data-section-lanes></div>
    <div class="player-cues" data-cues hidden aria-label="Saved track cues"></div>
  `;
  const rehearsal = document.createElement('section');
  rehearsal.className = 'player-rehearsal';
  rehearsal.setAttribute('aria-label', 'Transition rehearsal');
  rehearsal.innerHTML = `
    <header class="player-heading">
      <div class="player-heading-core"><h3>Decks</h3></div>
      <div class="player-controls">
        <label>Waveform <select data-deck-zoom aria-label="Deck waveform zoom"><option value="0">Full track</option><option value="12">12 s detail</option></select></label>
      </div>
    </header>
    <div class="player-decks">${deckNames.map(deckMarkup).join('')}</div>
    <div class="player-rehearsal-tools">
      <button class="player-button" data-player="both">Play both</button>
      <label class="player-fader"><span>A</span><input type="range" min="0" max="1" step=".01" value=".5" data-fader aria-label="Crossfader"><span>B</span></label>
      <div class="player-transition-tools">
        <label><span class="player-method-label">Method</span><select data-method aria-label="Rehearsal method">${Object.entries(METHODS).map(([value, label]) => `<option value="${value}">${label}</option>`).join('')}</select></label>
        <label><span data-handoff-label>Overlap</span> <input type="number" min="0" max="${overlapLimit}" step=".25" data-handoff aria-label="Overlap in seconds" value="8"> s</label>
        <button class="player-button player-primary" data-player="audition">Rehearse transition</button>
      </div>
    </div>
    <p class="player-rehearsal-status" data-rehearsal-status role="status"></p>
  `;

  const find = selector => root.querySelector(selector);
  const findRehearsal = selector => rehearsal.querySelector(selector);
  const control = action => find(`[data-player="${action}"]`);
  const rehearseControl = action => findRehearsal(`[data-player="${action}"]`);
  const audio = new Audio();
  audio.preload = 'metadata';
  const volume = name => findRehearsal(`[data-deck="${name}"] [data-volume]`);
  const decks = Object.fromEntries(deckNames.map(name => [name, {
    name, track: null, source: null, cue: 0, position: 0, mode: 'original', run: null,
    view: findRehearsal(`[data-deck="${name}"]`), clip: null, waveform: null, waveStart: 0, waveError: '',
  }]));
  const numeric = (value, fallback = 0) => Number.isFinite(Number(value)) && value != null && value !== ''
    ? Number(value) : fallback;
  const status = (message, isError = false) => {
    const surface = findRehearsal('[data-rehearsal-status]');
    surface.textContent = message;
    surface.classList.toggle('player-error', isError);
  };
  const setScript = (element, value) => {
    const rounded = value.toFixed(2);
    if (element.value !== rounded && document.activeElement !== element) element.value = rounded;
  };
  const setText = (element, value) => {
    if (element.textContent !== value) element.textContent = value;
  };
  const setAttribute = (element, name, value) => {
    if (element.getAttribute(name) !== value) element.setAttribute(name, value);
  };
  let selected = null;
  let source = null;
  let waveform = null;
  let waveMessage = '';
  let mediaRequest = null;
  let streamId = null;
  let streamTitle = '';
  let streamUrl = '';
  let streamPosition = 0;
  let settingStream = 0;
  let savedPositions = new Map();
  const cueCache = new Map();
  let zoomIndex = 1;
  let detailStart = 0;
  let tint = 'songformer';
  let drag = null;
  let sectionChange = false;
  let undo = null;
  let activeDeck = 'A';
  let deckZoom = 0;
  let solo = null;
  let context = null;
  let gainMaster = null;
  let plan = null;
  let generation = 0;
  let pending = false;
  let audition = null;
  let frame = 0;
  let disposed = false;
  const mediaControllers = new Map();
  const bound = new AbortController();

  function mount(waveHost, deckHost) {
    if (waveHost && root.parentElement !== waveHost) waveHost.append(root);
    const destination = deckHost ?? waveHost;
    if (destination && rehearsal.parentElement !== destination) destination.append(rehearsal);
    paint();
    refreshUI();
  }

  function trackPosition() {
    if (selected?.id === streamId && audio.readyState > 0) return audio.currentTime;
    return savedPositions.get(selected?.id) ?? cueTime(selected);
  }

  function detailSize() {
    return Math.min(lengthOf(selected), ZOOM[zoomIndex]);
  }

  function centerDetail(position = trackPosition()) {
    detailStart = clamp(position - detailSize() / 2, 0, Math.max(0, lengthOf(selected) - detailSize()));
    paint();
  }

  function seekTrack(seconds, center = false) {
    if (!selected) return;
    const position = clamp(seconds, 0, lengthOf(selected));
    savedPositions.set(selected.id, position);
    if (streamId === selected.id) {
      streamPosition = position;
      if (audio.readyState > 0) audio.currentTime = position;
    }
    if (center) centerDetail(position);
    updateClock();
  }

  function fit(canvas) {
    const rect = canvas.getBoundingClientRect();
    if (rect.width < 1 || rect.height < 1) return null;
    const scale = Math.min(2, window.devicePixelRatio || 1);
    const width = Math.round(rect.width * scale);
    const height = Math.round(rect.height * scale);
    if (canvas.width !== width) canvas.width = width;
    if (canvas.height !== height) canvas.height = height;
    return { width, height, scale, brush: canvas.getContext('2d') };
  }

  function paintWave(kind, start, extent) {
    const canvas = find(`[data-wave="${kind}"]`);
    const dimensions = fit(canvas);
    if (!dimensions) return;
    const { width, height, scale, brush } = dimensions;
    brush.clearRect(0, 0, width, height);
    if (!extent) return;
    const end = start + extent;
    const xAt = seconds => (seconds - start) / extent * width;
    const lane = tint === 'none' ? [] : sectionsIn(selected, tint);
    for (const part of lane) {
      const left = clamp(xAt(part.start), 0, width);
      const right = clamp(xAt(part.end), 0, width);
      brush.fillStyle = `${sectionColor(part.label)}14`;
      brush.fillRect(left, 0, right - left, height);
    }
    brush.strokeStyle = '#393d46';
    brush.lineWidth = scale;
    brush.beginPath();
    brush.moveTo(0, height / 2);
    brush.lineTo(width, height / 2);
    brush.stroke();

    const level = chooseLevel(waveform, extent, width / scale);
    if (level) {
      const { count, duration, packed } = level;
      const stride = Math.max(1, scale);
      let section = 0;
      brush.lineWidth = scale;
      for (let pixel = 0; pixel < width; pixel += stride) {
        const t = start + pixel / width * extent;
        while (section < lane.length && lane[section].end <= t) section++;
        const activeSection = lane[section]?.start <= t ? lane[section] : null;
        const spacing = level.spacing || duration / count;
        const [lo, hi] = peakRange(level, spacing, t, t + stride / width * extent);
        brush.strokeStyle = activeSection ? sectionColor(activeSection.label) : '#b9c2d1';
        if (!packed) brush.strokeStyle += 'a0';
        brush.beginPath();
        brush.moveTo(pixel + stride / 2, height * (.5 - clamp(hi, 0, 1) * .465));
        brush.lineTo(pixel + stride / 2, height * (.5 - clamp(lo, -1, 0) * .465) + scale);
        brush.stroke();
      }
    }
    for (const mark of trackCues(selected)) {
      if (mark.seconds < start || mark.seconds > end) continue;
      const x = clamp(xAt(mark.seconds), scale, width - scale);
      brush.fillStyle = mark.color;
      brush.fillRect(x, 0, scale, height);
      brush.beginPath();
      brush.moveTo(x, 0);
      brush.lineTo(x + 8 * scale, 0);
      brush.lineTo(x, 7 * scale);
      brush.fill();
    }
  }

  function paintAxis(kind, start, extent) {
    const axis = find(`[data-axis="${kind}"]`);
    axis.innerHTML = [0, .25, .5, .75, 1].map(ratio => `<span>${clock(start + extent * ratio)}</span>`).join('');
  }

  function paint() {
    if (!selected || !root.isConnected) return;
    const duration = lengthOf(selected);
    const extent = detailSize();
    paintWave('overview', 0, duration);
    paintWave('detail', detailStart, extent);
    paintAxis('overview', 0, duration);
    paintAxis('detail', detailStart, extent);
    const window = find('[data-window]');
    window.hidden = !duration || extent >= duration;
    window.style.left = `${detailStart / (duration || 1) * 100}%`;
    window.style.width = `${extent / (duration || 1) * 100}%`;
    find('[data-detail-window]').textContent = extent ? `· ${extent}s` : '';
    for (const element of root.querySelectorAll('[data-wave-empty]')) {
      element.hidden = Boolean(waveform?.levels.length);
      element.textContent = waveMessage || 'Waveform unavailable';
    }
    control('zoom-in').disabled = zoomIndex === 0;
    control('zoom-out').disabled = zoomIndex === ZOOM.length - 1 || extent >= duration;
    renderLanes();
    updateClock();
  }

  function renderLanes() {
    const surface = find('[data-section-lanes]');
    const duration = lengthOf(selected);
    const previousHandle = surface.contains(document.activeElement) && document.activeElement.dataset.boundary != null
      ? { ...document.activeElement.dataset } : null;
    surface.innerHTML = Object.entries(LANES).map(([model, lane]) => {
      const parts = drag?.model === model ? drag.next : sectionsIn(selected, model);
      const corrected = isCorrected(selected, model);
      const state = corrected ? 'Corrected' : 'Estimated';
      const editable = Boolean(onBoundaryChange && selected.analysis?.section_provenance?.[model]
        && selected.analysis?.[lane.field]?.length > 1);
      const boundaries = editable ? parts.slice(0, -1).map((part, index) => {
        const next = parts[index + 1];
        if (Math.abs(part.end - next.start) > .05) return '';
        return `<button class="player-boundary" aria-label="${safe(lane.title)} boundary at ${clock(part.end, true)}"
          title="Drag or use arrow keys to move boundary" data-boundary="${index}" data-model="${model}"
          style="left:${clamp(part.end / duration, 0, 1) * 100}%" ${sectionChange ? 'disabled' : ''}></button>`;
      }).join('') : '';
      const names = [...new Set(parts.map(part => part.label))];
      return `<div class="player-lane">
        <div class="player-lane-heading"><strong>${lane.title}</strong>
          <span>${parts.length ? `${state} · ${lane.engine}` : `${lane.engine} unavailable`}</span>
          ${undo?.model === model && undo.id === selected.id ? '<button class="player-button player-quiet" data-player="undo-boundary">Undo boundary</button>' : ''}
        </div>
        ${duration && parts.length ? `<div class="player-lane-bar ${corrected ? 'corrected' : 'estimated'}" data-lane="${model}">
          ${parts.map((part, index) => `<button data-section="${index}" data-model="${model}"
            class="player-section" title="${safe(sectionName(part.label))} · ${clock(part.start, true)}–${clock(part.end, true)}"
            style="left:${clamp(part.start / duration, 0, 1) * 100}%;width:${clamp((part.end - part.start) / duration, 0, 1) * 100}%;--section-color:${sectionColor(part.label)}">
            <span>${safe(sectionName(part.label))}</span></button>`).join('')}
          ${boundaries}
        </div><div class="player-legend" aria-label="${lane.title} section labels">${names.map(name => `<span><i style="--section-color:${sectionColor(name)}"></i>${safe(sectionName(name))}</span>`).join('')}</div>` : ''}
      </div>`;
    }).join('');
    if (previousHandle) {
      surface.querySelector(`[data-boundary="${previousHandle.boundary}"][data-model="${previousHandle.model}"]`)?.focus({ preventScroll: true });
    }
  }

  function renderCues() {
    const cues = find('[data-cues]');
    const marks = trackCues(selected);
    cues.hidden = !marks.length;
    cues.innerHTML = marks.map(mark => `<button class="player-button player-cue" data-cue-time="${mark.seconds}"
      style="--cue-color:${mark.color}" title="Seek to saved ${safe(mark.kind)} cue">${mark.slot ?? '◆'} ${safe(mark.name)}
      <span>${clock(mark.seconds, true)}</span></button>`).join('');
  }

  function updateClock() {
    if (!selected) return;
    const position = trackPosition();
    const duration = lengthOf(selected);
    const extent = detailSize();
    setText(find('[data-track-time]'), `${clock(position, true)} / ${clock(duration)}`);
    for (const [kind, start, size] of [['overview', 0, duration], ['detail', detailStart, extent]]) {
      const surface = find(`[data-wave-frame="${kind}"]`);
      const playhead = surface.querySelector('[data-playhead]');
      playhead.hidden = !size || position < start || position > start + size;
      playhead.style.left = `${clamp((position - start) / (size || 1), 0, 1) * 100}%`;
      const wave = surface.querySelector('canvas');
      setAttribute(wave, 'aria-valuemin', start.toFixed(1));
      setAttribute(wave, 'aria-valuemax', (start + size).toFixed(1));
      setAttribute(wave, 'aria-valuenow', clamp(position, start, start + size).toFixed(1));
      setAttribute(wave, 'aria-valuetext', clock(position, true));
    }
  }

  function refreshTrackUI() {
    root.hidden = !selected;
    if (!selected) return;
    const playable = canStream(source);
    const playing = streamId === selected.id && !audio.paused;
    const other = streamId && streamId !== selected.id && !audio.paused;
    const trackPlay = control('track-play');
    trackPlay.textContent = playing ? 'Pause' : 'Play';
    trackPlay.disabled = !playable;
    control('save-cue').disabled = !lengthOf(selected) || !onCueChange;
    control('relink').hidden = !onRelink || !source || isAvailable(source) || selected.is_demo;
    control('retry').hidden = !source?.retry;
    const stopOther = control('stop-other');
    stopOther.hidden = !other;
    stopOther.textContent = other ? `Pause ${streamTitle}` : '';
    find('[data-track-status]').textContent = source?.message ?? (playable ? 'System audio output' : 'Checking source audio…');
    renderCues();
    updateClock();
  }

  async function getSource(track, signal) {
    if (track.is_demo) return { status: 'demo', message: 'Demo metadata · no source audio' };
    const result = await api(`${mediaPath(track)}/status`, { signal });
    return {
      ...result,
      message: result.error ?? (result.playback_status === 'pending' ? 'Preparing playback audio…' : 'System audio output'),
      retry: result.available && result.playback_status === 'failed',
    };
  }

  function setTrack(track, force = false) {
    const changed = track?.id !== selected?.id;
    if (track?.cues) cueCache.set(track.id, track.cues);
    selected = track ? { ...track, cues: track.cues ?? cueCache.get(track.id) } : null;
    if (changed || force) {
      mediaRequest?.abort();
      mediaRequest = new AbortController();
      const { signal } = mediaRequest;
      source = null;
      waveform = initialWaveform(track);
      waveMessage = track?.is_demo ? 'Demo waveform unavailable' : 'Loading waveform…';
      drag = null;
      if (changed) {
        zoomIndex = 1;
        detailStart = 0;
        undo = null;
      }
      if (selected) {
        if (changed) centerDetail();
        loadMedia(selected, signal);
        if (changed && !track.cues) loadCues(selected, signal);
      }
    }
    const updatedDecks = deckNames.filter(name => selected && decks[name].track?.id === selected.id);
    for (const name of updatedDecks) decks[name].track = selected;
    if (updatedDecks.length) refreshDeckUI();
    refreshTrackUI();
    paint();
  }

  async function loadCues(track, signal) {
    try {
      const cues = await api(`${trackPath(track)}/cues`, { signal });
      if (signal.aborted || selected?.id !== track.id || selected.cues) return;
      setTrack({ ...selected, cues });
    } catch {
      // Cue editing has its own error surface in the track inspector.
    }
  }

  async function loadMedia(track, signal) {
    try {
      const media = await getSource(track, signal);
      if (signal.aborted) return;
      source = media;
      for (const deck of Object.values(decks)) {
        if (deck.track?.id === track.id) deck.source = media;
      }
      refreshDeckUI();
      refreshTrackUI();
      if (isAvailable(source)) {
        await Promise.allSettled([
          loadPeaks(track, 'overview', signal),
          loadPeaks(track, 'detail', signal),
          waitForPlayback(track, signal),
        ]);
      } else {
        waveMessage = source?.message || 'Source audio unavailable';
      }
    } catch (error) {
      if (signal.aborted) return;
      if (!source) source = { status: 'unavailable', message: error.message, retry: true };
      else waveMessage = error.message;
    }
    if (signal.aborted) return;
    refreshTrackUI();
    paint();
  }

  async function waitForPlayback(track, signal) {
    try {
      for (let attempt = 0; attempt < 210 && source?.playback_status === 'pending'; attempt++) {
        await wait(650);
        if (signal.aborted) return;
        const media = await getSource(track, signal);
        if (signal.aborted) return;
        source = media;
        refreshTrackUI();
      }
      if (signal.aborted) return null;
      if (source?.playback_status === 'pending') {
        source = { ...source, message: 'Playback audio is still preparing.', retry: true };
        refreshTrackUI();
      }
    } catch (error) {
      if (signal.aborted) return;
      source = { ...source, message: error.message, retry: true };
      refreshTrackUI();
    }
  }

  async function loadPeaks(track, level, signal) {
    try {
      const result = await getPeaks(track, level, signal);
      if (signal.aborted) return;
      const resolved = normaliseWaveform(result, track);
      if (resolved) {
        const other = (waveform?.levels ?? []).filter(entry => entry.packed && entry.level !== level);
        waveform = { levels: [...other, ...resolved.levels.map(entry => ({ ...entry, level }))] };
      } else {
        waveMessage = result?.error || 'Waveform unavailable';
      }
      paint();
    } catch (error) {
      if (signal.aborted) return;
      waveMessage = error.message;
      paint();
    }
  }

  async function getPeaks(track, level, signal) {
    const path = `${mediaPath(track)}/waveform?level=${level}`;
    let result = await api(path, { signal });
    for (let attempt = 0; attempt < 170 && result?.status === 'pending'; attempt++) {
      await wait(600);
      if (signal.aborted) return null;
      result = await api(path, { signal });
    }
    return result;
  }

  async function playTrack() {
    if (!selected || !canStream(source)) return;
    if (streamId === selected.id && !audio.paused) {
      audio.pause();
      return;
    }
    cancelPrepare();
    stopDecks();
    const url = source.audio_url ?? `/api${mediaPath(selected)}/audio`;
    if (streamId !== selected.id || streamUrl !== url || audio.error) {
      if (streamId) savedPositions.set(streamId, audio.readyState ? audio.currentTime : streamPosition);
      streamPosition = trackPosition();
      streamId = selected.id;
      streamTitle = selected.title;
      streamUrl = url;
      audio.src = url;
    }
    const ticket = ++settingStream;
    try {
      await audio.play();
    } catch (error) {
      if (ticket !== settingStream || error.name === 'AbortError') return;
      onStatus?.('Audio playback could not start. Refresh the source or relink the audio file.', true);
      refreshTrackUI();
    }
  }

  function adjustBoundary(parts, index, value) {
    const left = parts[index];
    const right = parts[index + 1];
    const minimum = .05;
    if (!left || !right || right.end - left.start < minimum * 2) return parts;
    const time = clamp(Math.round(value * 100) / 100, left.start + minimum, right.end - minimum);
    return parts.map((part, partIndex) => {
      if (partIndex === index) return { ...part, end: time };
      if (partIndex === index + 1) return { ...part, start: time };
      return part;
    });
  }

  async function saveBoundary(edit, isUndo = false) {
    if (sectionChange || !onBoundaryChange || selected?.id !== edit.id) return;
    sectionChange = true;
    const track = selected;
    const sections = edit.next.map(({ start, end, label }) => ({ start, end, label }));
    const parts = isUndo && edit.removeCorrection ? [] : sections;
    try {
      const savedTrack = await onBoundaryChange(track, edit.model, parts);
      if (selected?.id !== track.id) return;
      const feedback = { ...track.analysis?.section_feedback };
      if (parts.length) feedback[edit.model] = { ...feedback[edit.model], sections: parts };
      else delete feedback[edit.model];
      selected = savedTrack ? { ...savedTrack, cues: track.cues }
        : { ...track, analysis: { ...track.analysis, section_feedback: feedback } };
      undo = isUndo ? null : { ...edit, next: edit.before, removeCorrection: !edit.wasCorrected };
      onStatus?.(isUndo ? 'Section boundary restored.' : 'Section boundary saved.');
    } catch (error) {
      onStatus?.(error.message, true);
    } finally {
      sectionChange = false;
      paint();
    }
  }

  function deckField(deck, field) {
    return deck.view.querySelector(`[data-deck-${field}]`);
  }

  function ensureContext() {
    if (!context) {
      const AudioEngine = window.AudioContext ?? window.webkitAudioContext;
      if (!AudioEngine) throw new Error('Transition rehearsal requires Web Audio in this app window.');
      context = new AudioEngine();
      gainMaster = context.createGain();
      gainMaster.gain.value = .82;
      gainMaster.connect(context.destination);
    }
    return context.resume();
  }

  function clipPosition(deck, when = context?.currentTime ?? 0) {
    const run = deck.run;
    if (!run) return deck.position;
    const elapsed = clamp(when - run.start, 0, run.length);
    const offset = run.loop && run.offset + elapsed >= run.loop.end
      ? run.loop.start + (run.offset + elapsed - run.loop.start) % (run.loop.end - run.loop.start)
      : run.offset + elapsed;
    return clamp(run.clip.start + offset * run.clip.ratio, run.clip.start, run.clip.end);
  }

  function whenEnded(deck, run) {
    if (deck.run !== run) return;
    deck.position = clipPosition(deck, run.start + run.length);
    deck.run = null;
    for (const node of run.nodes) node.disconnect();
    if (!deckNames.some(name => decks[name].run)) audition = null;
    refreshDeckUI();
  }

  function stopDeck(deck) {
    const run = deck.run;
    if (!run) return;
    deck.position = clipPosition(deck);
    deck.run = null;
    clearTimeout(run.echoTimer);
    run.source.onended = null;
    try {
      run.source.stop();
    } catch {
      // The source may have ended in the current audio render quantum.
    }
    for (const node of run.nodes) node.disconnect();
  }

  function stopDecks() {
    for (const deck of Object.values(decks)) stopDeck(deck);
    audition = null;
    refreshDeckUI();
  }

  function cancelPrepare() {
    generation++;
    if (!prepareRequest) return;
    const { controller, job } = prepareRequest;
    prepareRequest = null;
    pending = false;
    controller.abort();
    if (job) api(`/rehearsals/${encodeURIComponent(job)}`, { method: 'DELETE' }).catch(() => {});
  }

  function cueValue(value, fallback = 0) {
    return numeric(value?.time ?? value?.seconds ?? value?.start ?? value, fallback);
  }

  function setPlan(value) {
    if (value === plan) return;
    plan = value ?? null;
    const settings = plan?.proposal ?? plan;
    if (settings) {
      const method = METHODS[settings.method] ? settings.method : 'blend';
      const pulse = numeric(settings.overlap_bpm ?? settings.source_settings?.bpm);
      const plannedBars = pulse > 0 && settings.overlap_bars != null ? settings.overlap_bars * 240 / pulse : null;
      findRehearsal('[data-method]').value = method;
      findRehearsal('[data-handoff]').value = clamp(
        numeric(settings.overlap ?? plannedBars, method === 'hard_cut' ? 0 : 8), 0, overlapLimit,
      ).toFixed(2);
      for (const [name, side] of [['A', 'source'], ['B', 'target']]) {
        const deck = decks[name];
        const trackId = settings[`${side}_id`] ?? plan[`${side}_id`];
        if (!deck.track || deck.track.id !== trackId || deck.run) continue;
        deck.cue = clampCue(deck, cueValue(settings[`${side}_cue`], deck.cue));
        deck.position = deck.cue;
        deck.clip = null;
      }
    }
    if (pending) cancelPrepare();
    updateMethodUI();
    refreshDeckUI();
  }

  function updateMethodUI() {
    const method = findRehearsal('[data-method]').value;
    const amount = findRehearsal('[data-handoff]');
    amount.disabled = method === 'hard_cut';
    amount.setAttribute('aria-label', method === 'echo_out' ? 'Echo overlap in seconds' : 'Overlap in seconds');
    findRehearsal('[data-handoff-label]').textContent = method === 'echo_out' ? 'Echo overlap' : 'Overlap';
  }

  async function loadDeck(name, track, options = {}) {
    const deck = decks[name];
    if (!deck || !track) return;
    cancelPrepare();
    stopDecks();
    mediaControllers.get(name)?.abort();
    const controller = new AbortController();
    mediaControllers.set(name, controller);
    deck.track = track;
    deck.source = null;
    deck.clip = null;
    const inspectedWaveform = selected?.id === track.id ? waveform : null;
    deck.waveform = track.is_demo ? null : inspectedWaveform ?? initialWaveform(track);
    deck.waveStart = 0;
    deck.waveError = '';
    deck.mode = options.mode === 'planned' ? 'planned' : 'original';
    deck.settings = { ...options };
    const settings = plan?.proposal ?? plan;
    const side = name === 'A' ? 'source' : 'target';
    const suggested = (settings?.[`${side}_id`] ?? plan?.[`${side}_id`]) === track.id ? settings?.[`${side}_cue`] : null;
    const explicitlySet = options.cue != null || suggested != null;
    const cached = track.cues ?? cueCache.get(track.id);
    const requested = cueValue(options.cue ?? suggested, cueTime({ ...track, cues: cached }));
    deck.cue = clamp(requested, 0, Math.max(0, lengthOf(track) - .05));
    deck.position = deck.cue;
    activeDeck = name;
    refreshDeckUI();
    status('');
    try {
      const media = await getSource(track, controller.signal);
      if (!controller.signal.aborted) deck.source = media;
    } catch (error) {
      if (controller.signal.aborted) return;
      deck.source = { status: 'unavailable', message: error.message };
    }
    if (controller.signal.aborted) return;
    refreshDeckUI();
    if (isAvailable(deck.source)) void loadDeckPeaks(deck, track, controller.signal);
    if (cached) return;
    try {
      const cues = await api(`${trackPath(track)}/cues`, { signal: controller.signal });
      if (controller.signal.aborted) return;
      cueCache.set(track.id, cues);
      if (!explicitlySet && !pending && !deck.run && deck.position === requested && deck.cue === requested) {
        deck.cue = clampCue(deck, cueTime({ ...track, cues }));
        deck.position = deck.cue;
      }
      refreshDeckUI();
    } catch {
      // Saved cue loading is independent of the deck's source availability.
    }
  }

  async function loadDeckPeaks(deck, track, signal) {
    if (deck.waveform?.levels.some(level => level.level === 'detail')) return;
    try {
      const result = await getPeaks(track, 'detail', signal);
      if (signal.aborted) return;
      deck.waveform = normaliseWaveform(result, track) ?? deck.waveform;
      deck.waveError = deck.waveform ? '' : result?.error || 'Waveform unavailable';
    } catch (error) {
      if (signal.aborted) return;
      deck.waveError = deck.waveform ? '' : error.message;
    }
    refreshDeckUI();
  }

  function unloadDeck(deck) {
    cancelPrepare();
    stopDecks();
    mediaControllers.get(deck.name)?.abort();
    deck.track = null;
    deck.source = null;
    deck.clip = null;
    deck.waveform = null;
    deck.waveStart = 0;
    deck.waveError = '';
    if (solo === deck.name) solo = null;
    refreshDeckUI();
    deck.view.querySelector('[data-player="activate"]').focus();
  }

  function currentMix() {
    return Number(findRehearsal('[data-fader]').value);
  }

  function updateMix() {
    if (!context) return;
    const cross = currentMix();
    const allPlaying = Object.values(decks).filter(deck => deck.run).length === 2;
    for (const deck of Object.values(decks)) {
      if (!deck.run) continue;
      const coefficient = deck.name === 'A' ? Math.cos(cross * Math.PI / 2) : Math.sin(cross * Math.PI / 2);
      const useFader = allPlaying && (!audition || audition.manualMix);
      const gain = Number(volume(deck.name).value) * (solo && solo !== deck.name ? 0 : useFader ? coefficient : 1);
      deck.run.volume.gain.setTargetAtTime(gain, context.currentTime, .012);
    }
  }

  function refreshDeckUI() {
    const method = findRehearsal('[data-method]').value;
    rehearsal.hidden = !persistentDecks && !decks.A.track && !decks.B.track && !plan;
    for (const deck of Object.values(decks)) {
      const { track, source: media, view, name } = deck;
      const selectedDeck = name === activeDeck;
      view.classList.toggle('is-active', selectedDeck);
      view.classList.toggle('is-loaded', Boolean(track));
      view.querySelector('[data-player="activate"]').setAttribute('aria-pressed', selectedDeck);
      deckField(deck, 'title').textContent = track?.title ?? 'Empty deck';
      deckField(deck, 'title').title = track?.title ?? '';
      deckField(deck, 'source').textContent = track
        ? (media?.available ? (track.artist || 'Local audio') : media?.message ?? 'Checking source audio…')
        : '';
      deckField(deck, 'controls').hidden = !track;
      deckField(deck, 'readout').hidden = !track;
      view.querySelector('[data-player="unload"]').hidden = !track;
      view.querySelector('[data-player="solo"]').setAttribute('aria-pressed', name === solo);
      view.querySelector('[data-mode]').value = deck.mode;
      deckField(deck, 'play').textContent = deck.run ? 'Pause' : 'Play';
      deckField(deck, 'play').disabled = !isAvailable(media) || (pending && !deck.run);
      view.querySelector('[data-player="cue-here"]').disabled = !track || pending;
      view.querySelector('[data-player="deck-cue"]').disabled = !track || pending;
      const seek = deckField(deck, 'seek');
      seek.disabled = !lengthOf(track) || pending;
      if (track) {
        const planned = deck.mode === 'planned' ? wantedSettings(deck, name === 'A' ? 'source' : 'target', method, false) : null;
        const bpm = deck.clip?.bpm ?? (planned ? planned.bpm : track.bpm);
        const pitch = deck.clip?.pitch ?? planned?.pitch ?? 0;
        deckField(deck, 'bpm').textContent = Number.isFinite(bpm) ? bpm.toFixed(2) : '—';
        deckField(deck, 'key').textContent = pitch && pitch === track.key_shift && track.performance_camelot
          ? track.performance_camelot : pitch ? `${pitch > 0 ? '+' : ''}${pitch} st` : track.key_camelot || track.key || '';
      } else {
        deckField(deck, 'marker').hidden = true;
      }
      const clipLabel = deck.clip ? `${clock(deck.clip.start)}–${clock(deck.clip.end)} · ` : '';
      const gridLabel = deckZoom && deckGrid(track) ? ' · Est. beats' : '';
      deckField(deck, 'clip').textContent = `${clipLabel}Cue ${clock(deck.cue, true)}${gridLabel}`;
      const empty = deckField(deck, 'wave-empty');
      empty.hidden = Boolean(deck.waveform);
      empty.textContent = track ? media?.available ? (deck.waveError || 'Preparing waveform…') : (media?.message ?? 'Checking source audio…')
        : `Select a track and choose Load ${name}`;
    }
    const allReady = deckNames.every(name => isAvailable(decks[name].source));
    const playing = deckNames.some(name => decks[name].run);
    const both = rehearseControl('both');
    both.textContent = pending ? 'Cancel' : playing ? 'Pause both' : 'Play both';
    both.disabled = !pending && !playing && !allReady;
    const auditionButton = rehearseControl('audition');
    auditionButton.textContent = audition ? 'Stop rehearsal' : 'Rehearse transition';
    auditionButton.disabled = !allReady || pending;
    auditionButton.title = `Rehearse ${METHODS[method].toLowerCase()} using the loaded tracks`;
    updateDeckClocks();
    for (const deck of Object.values(decks)) paintDeck(deck);
    ensureFrame();
  }

  function updateDeckClocks() {
    for (const deck of Object.values(decks)) {
      if (!deck.track) continue;
      const seconds = clipPosition(deck);
      const duration = lengthOf(deck.track);
      const extent = deckZoom ? Math.min(deckZoom, duration) : duration;
      if (extent && (seconds < deck.waveStart || seconds > deck.waveStart + extent || deck.waveStart + extent > duration)) {
        deck.waveStart = clamp(Math.floor(seconds / extent) * extent, 0, Math.max(0, duration - extent));
        paintDeck(deck);
      }
      setText(deckField(deck, 'time'), clock(seconds, true));
      const seek = deckField(deck, 'seek');
      setAttribute(seek, 'min', String(deck.waveStart));
      setAttribute(seek, 'max', String(deck.waveStart + extent));
      setScript(seek, seconds);
      setAttribute(seek, 'aria-valuetext', `${clock(seconds, true)} of ${clock(duration)}`);
      const marker = deckField(deck, 'marker');
      marker.hidden = !extent || !deck.waveform;
      marker.style.left = `${clamp((seconds - deck.waveStart) / (extent || 1), 0, 1) * 100}%`;
    }
  }

  function paintDeck(deck) {
    const canvas = deckField(deck, 'canvas');
    const dimensions = fit(canvas);
    if (!dimensions) return;
    const duration = lengthOf(deck.track);
    const extent = deckZoom ? Math.min(duration, deckZoom) : duration;
    const marks = trackCues(deck.track?.cues ? deck.track : { ...deck.track, cues: cueCache.get(deck.track?.id) });
    drawDeckWave(dimensions, deck, extent, marks, deckZoom > 0);
    if (deck.waveform) deckField(deck, 'wave-empty').hidden = true;
    if (deck.waveform && extent) deckField(deck, 'marker').hidden = false;
  }

  function wantedSettings(deck, side, method, isRehearsal) {
    const settings = plan?.proposal ?? plan;
    const sameTrack = settings?.[`${side}_id`] === deck.track?.id || plan?.[`${side}_id`] === deck.track?.id;
    const sideSettings = sameTrack ? settings?.[`${side}_settings`] : null;
    const field = name => sameTrack ? settings?.[`${side}_${name}`] : null;
    const syncBpm = isRehearsal && sameTrack && side === 'target' && ['blend', 'loop_transition'].includes(method)
      ? settings?.overlap_bpm : null;
    const bpm = numeric(deck.settings?.bpm ?? syncBpm ?? field('bpm') ?? sideSettings?.bpm
      ?? deck.track.performance_bpm ?? deck.track.bpm, null);
    return {
      bpm: bpm >= 20 && bpm <= 350 ? bpm : null,
      pitch: numeric(deck.settings?.key_shift ?? field('key_shift') ?? sideSettings?.key_shift
        ?? deck.track.key_shift, 0),
    };
  }

  let prepareRequest = null;

  async function prepare(sourceDeck, targetDeck, sourceCue, targetCue, method, overlap, requestedSides, isRehearsal = false) {
    const sourceSettings = wantedSettings(sourceDeck, 'source', method, isRehearsal);
    const targetSettings = wantedSettings(targetDeck, 'target', method, isRehearsal);
    const body = {
      source_id: sourceDeck.track.id,
      target_id: targetDeck.track.id,
      source_cue: sourceCue,
      target_cue: targetCue,
      overlap,
      method,
      source_mode: sourceDeck.mode,
      target_mode: targetDeck.mode,
      source_bpm: sourceSettings.bpm,
      target_bpm: targetSettings.bpm,
      source_key_shift: sourceSettings.pitch,
      target_key_shift: targetSettings.pitch,
    };
    const signature = JSON.stringify(body);
    if (requestedSides.every(([deck, side]) => deck.clip?.signature === signature && deck.clip.side === side)) {
      return { overlap: requestedSides[0][0].clip.effectiveOverlap };
    }
    cancelPrepare();
    const ticket = generation;
    const controller = new AbortController();
    const { signal } = controller;
    const request = { controller, job: null };
    prepareRequest = request;
    pending = true;
    refreshDeckUI();
    status('Preparing local rehearsal clips…');
    try {
      let job = await api('/rehearsals', { method: 'POST', body, signal });
      request.job = job.id;
      while (!signal.aborted && ['queued', 'pending', 'rendering', 'running'].includes(job.status)) {
        await wait(450);
        if (signal.aborted) return null;
        job = await api(`/rehearsals/${encodeURIComponent(job.id)}`, { signal });
      }
      if (signal.aborted || ticket !== generation) return null;
      if (job.status !== 'ready') throw new Error(job.error || 'The rehearsal clips could not be prepared.');
      const clips = Object.fromEntries(await Promise.all(requestedSides.map(async ([deck, side]) => {
        const data = job[side];
        if (!data?.audio_url || !Number.isFinite(data.duration) || data.duration > clipLimit + .25) {
          throw new Error('The rehearsal clip is unavailable or exceeds the 90-second preview limit.');
        }
        const response = await fetch(data.audio_url, { signal });
        if (!response.ok) throw new Error('Could not open the prepared rehearsal audio.');
        const buffer = await context.decodeAudioData(await response.arrayBuffer());
        if (buffer.duration > clipLimit + .25) throw new Error('Prepared audio exceeds the 90-second preview limit.');
        const start = data.source_start ?? 0;
        const end = data.source_end ?? start + buffer.duration;
        return [side, {
          signature, side, buffer, start, end, effectiveOverlap: job.overlap,
          ratio: buffer.duration ? (end - start) / buffer.duration : 1,
          offset: data.cue_offset ?? 0,
          bpm: data.bpm ?? deck.track.bpm,
          pitch: data.key_shift ?? 0,
        }];
      })));
      if (signal.aborted || ticket !== generation) return null;
      for (const [deck, side] of requestedSides) deck.clip = clips[side];
      return { overlap: job.overlap };
    } catch (error) {
      if (!signal.aborted) status(error.message, true);
      return null;
    } finally {
      if (prepareRequest === request) {
        prepareRequest = null;
        pending = false;
        refreshDeckUI();
      }
    }
  }

  function addEcho(voice, run, tempo, tail) {
    const length = clamp(60 / (tempo || 120) * .75, .12, .55);
    const delay = context.createDelay(1);
    const feedback = context.createGain();
    const wet = context.createGain();
    delay.delayTime.value = length;
    feedback.gain.value = .32;
    wet.gain.value = .43;
    wet.gain.setValueAtTime(.43, tail);
    wet.gain.exponentialRampToValueAtTime(.0001, tail + clamp(length * 7, .5, 3));
    voice.connect(delay);
    delay.connect(wet);
    delay.connect(feedback);
    feedback.connect(delay);
    wet.connect(run.volume);
    run.nodes.push(delay, feedback, wet);
  }

  function startDeck(deck, clip, when, offset, options = {}) {
    stopDeck(deck);
    const voice = context.createBufferSource();
    const envelope = context.createGain();
    const level = context.createGain();
    const available = Math.max(0, clip.buffer.duration - offset);
    const time = options.length ?? available;
    if (available < .005 || time < .005) return;
    voice.buffer = clip.buffer;
    voice.connect(envelope);
    envelope.connect(level);
    level.connect(gainMaster);
    if (options.loop) {
      voice.loop = true;
      voice.loopStart = options.loop.start;
      voice.loopEnd = options.loop.end;
    }
    const run = {
      source: voice, volume: level, envelope, clip, start: when, length: time,
      loop: options.loop ?? null, offset, nodes: [voice, envelope, level],
    };
    if (options.automation) options.automation(envelope.gain, when);
    voice.onended = () => {
      const echoEnd = options.echoUntil ?? 0;
      if (echoEnd > context.currentTime) {
        run.echoTimer = setTimeout(() => whenEnded(deck, run), (echoEnd - context.currentTime) * 1000);
      } else {
        whenEnded(deck, run);
      }
    };
    deck.run = run;
    voice.start(when, offset);
    if (options.loop || time < available - .003) voice.stop(when + time);
    return run;
  }

  function offsetAt(clip, position) {
    return clamp((position - clip.start) / Math.max(.001, clip.ratio), 0, clip.buffer.duration);
  }

  function seekDeck(deck, seconds) {
    if (!deck.track) return;
    const currentRun = deck.run;
    const clip = deck.clip;
    const wasAudition = Boolean(audition);
    if (wasAudition) stopDecks();
    stopDeck(deck);
    deck.position = clamp(seconds, 0, lengthOf(deck.track));
    if (currentRun && clipCanResume(deck) && !wasAudition) {
      startDeck(deck, clip, context.currentTime + .018, offsetAt(clip, deck.position));
      updateMix();
    } else if (currentRun && !wasAudition) {
      status(`Deck ${deck.name} paused outside the prepared clip. Play to prepare audio at the new position.`);
    }
    refreshDeckUI();
  }

  function clipCanResume(deck) {
    return deck.clip && deck.position >= deck.clip.start - .001 && deck.position < deck.clip.end - .15;
  }

  function clampCue(deck, position) {
    return clamp(position, 0, Math.max(0, lengthOf(deck.track) - .08));
  }

  async function playOne(deck) {
    if (deck.run) {
      if (audition) stopDecks();
      else stopDeck(deck);
      updateMix();
      refreshDeckUI();
      return;
    }
    if (pending || !isAvailable(deck.source)) return;
    if (audition) stopDecks();
    audio.pause();
    try {
      await ensureContext();
      if (!clipCanResume(deck)) {
        const from = clampCue(deck, deck.position >= lengthOf(deck.track) - .15 ? deck.cue : deck.position);
        const prepared = await prepare(deck, deck, from, from, 'blend', 30, [[deck, 'target']]);
        if (!prepared) return;
        deck.position = from;
      }
      startDeck(deck, deck.clip, context.currentTime + .045, offsetAt(deck.clip, deck.position));
      status(`Playing deck ${deck.name} · ${deck.mode === 'planned' ? 'Planned' : 'Original'} settings`);
      updateMix();
      refreshDeckUI();
    } catch (error) {
      status(error.message, true);
    }
  }

  async function playBoth() {
    if (pending) {
      cancelPrepare();
      refreshDeckUI();
      status('Clip preparation canceled.');
      return;
    }
    if (deckNames.some(name => decks[name].run)) {
      stopDecks();
      status('Decks paused.');
      return;
    }
    const { A, B } = decks;
    if (!isAvailable(A.source) || !isAvailable(B.source)) return;
    audio.pause();
    try {
      await ensureContext();
      if (!clipCanResume(A) || !clipCanResume(B)) {
        const startA = clampCue(A, A.position >= lengthOf(A.track) - .15 ? A.cue : A.position);
        const startB = clampCue(B, B.position >= lengthOf(B.track) - .15 ? B.cue : B.position);
        const prepared = await prepare(A, B, startA, startB, 'blend', 30, [[A, 'source'], [B, 'target']]);
        if (!prepared) return;
        A.position = startA;
        B.position = startB;
      }
      const when = context.currentTime + .07;
      startDeck(A, A.clip, when, offsetAt(A.clip, A.position));
      startDeck(B, B.clip, when, offsetAt(B.clip, B.position));
      status('Playing both decks · crossfader active');
      updateMix();
      refreshDeckUI();
    } catch (error) {
      status(error.message, true);
    }
  }

  function gains(up, start, length) {
    return (parameter, when) => {
      parameter.setValueAtTime(up ? 0 : 1, when);
      if (length > .015) {
        const curve = Float32Array.from({ length: 32 }, (_, index) => {
          const phase = index / 31 * Math.PI / 2;
          return up ? Math.sin(phase) : Math.cos(phase);
        });
        parameter.setValueCurveAtTime(curve, start, length);
      } else {
        parameter.setValueAtTime(up ? 1 : 0, start);
      }
    };
  }

  async function rehearseTransition() {
    if (audition) {
      stopDecks();
      status('Rehearsal stopped.');
      return;
    }
    const { A, B } = decks;
    if (pending || !isAvailable(A.source) || !isAvailable(B.source)) return;
    stopDecks();
    audio.pause();
    const method = findRehearsal('[data-method]').value;
    const requested = clamp(numeric(findRehearsal('[data-handoff]').value, 8), 0, overlapLimit);
    try {
      await ensureContext();
      const prepared = await prepare(A, B, A.cue, B.cue, method, requested, [[A, 'source'], [B, 'target']], true);
      if (!prepared) return;
      const clipA = A.clip;
      const clipB = B.clip;
      const when = context.currentTime + .085;
      const crossing = when + clipA.offset;
      const overlap = method === 'hard_cut' ? 0 : Math.max(0, prepared.overlap ?? 0);
      const availableA = Math.max(0, clipA.buffer.duration - clipA.offset);
      const fadeLength = Math.min(overlap, availableA, clipB.buffer.duration);
      const cut = method === 'hard_cut' || fadeLength < .025;
      A.position = clipA.start;
      B.position = B.cue;
      solo = null;
      audition = { method, manualMix: false };
      let optionsA;
      let optionsB;
      if (cut) {
        optionsA = { length: Math.min(clipA.buffer.duration, clipA.offset) };
      } else if (method === 'echo_out') {
        const feed = Math.min(fadeLength, 60 / (clipA.bpm || 120));
        optionsA = {
          length: clipA.offset + feed,
          automation: gains(false, crossing, Math.max(.02, feed * .72)),
          echoUntil: crossing + feed + Math.min(3, fadeLength),
        };
        optionsB = { automation: gains(true, crossing, Math.min(.35, fadeLength)) };
      } else {
        if (method === 'loop_transition') {
          const beats = Math.min(4 * 60 / (clipA.bpm || 120), fadeLength / 2);
          const end = Math.min(clipA.buffer.duration, clipA.offset + beats);
          if (end - clipA.offset > .06) optionsA = { loop: { start: clipA.offset, end } };
        }
        optionsA = { ...optionsA, length: clipA.offset + fadeLength, automation: gains(false, crossing, fadeLength) };
        optionsB = { automation: gains(true, crossing, fadeLength) };
      }
      const outgoing = startDeck(A, clipA, when, 0, optionsA);
      if (method === 'echo_out' && !cut && outgoing) {
        const echoSend = context.createGain();
        echoSend.gain.setValueAtTime(0, when);
        echoSend.gain.setValueAtTime(1, crossing);
        outgoing.source.connect(echoSend);
        outgoing.nodes.push(echoSend);
        addEcho(echoSend, outgoing, clipA.bpm, crossing + (optionsA.length - clipA.offset));
      }
      startDeck(B, clipB, crossing, clipB.offset, optionsB);
      const targetSetting = wantedSettings(B, 'target', method, true);
      const settingsLabel = B.mode === 'planned' && targetSetting.bpm
        ? `Deck B preview at ${Number(targetSetting.bpm.toFixed(2))} BPM`
        : A.mode === 'planned' || B.mode === 'planned' ? 'Planned settings' : 'Original audio';
      status(`${METHODS[method]} · ${cut ? 'Cue handoff' : `${fadeLength.toFixed(1)}s overlap`} · ${settingsLabel}`);
      updateMix();
      refreshDeckUI();
    } catch (error) {
      stopDecks();
      status(error.message, true);
    }
  }

  function ensureFrame() {
    if (!frame && (!audio.paused || deckNames.some(name => decks[name].run))) {
      frame = requestAnimationFrame(tick);
    }
  }

  function tick() {
    frame = 0;
    if (root.isConnected && !root.hidden) {
      const position = trackPosition();
      if (selected?.id === streamId && !audio.paused &&
          (position < detailStart || position > detailStart + detailSize())) {
        centerDetail(position);
      }
      updateClock();
    }
    if (rehearsal.isConnected && !rehearsal.hidden) updateDeckClocks();
    ensureFrame();
  }

  function positionFrom(event, surface, start = 0, extent = lengthOf(selected)) {
    const bounds = surface.getBoundingClientRect();
    return start + clamp((event.clientX - bounds.left) / (bounds.width || 1), 0, 1) * extent;
  }

  function startBoundary(event) {
    const handle = event.target.closest('[data-boundary]');
    if (!handle || !selected || sectionChange) return;
    event.preventDefault();
    const { boundary, model } = handle.dataset;
    const before = sectionsIn(selected, model);
    const bar = handle.parentElement.getBoundingClientRect();
    drag = {
      id: selected.id, model, index: Number(boundary), before, next: before,
      wasCorrected: isCorrected(selected, model), bar, pointer: event.pointerId,
    };
    root.setPointerCapture?.(event.pointerId);
  }

  function moveBoundary(event) {
    if (!drag || event.pointerId !== drag.pointer) return;
    const { bar, before, index } = drag;
    const time = clamp((event.clientX - bar.left) / (bar.width || 1), 0, 1) * lengthOf(selected);
    drag.next = adjustBoundary(before, index, time);
    const barNode = find(`[data-lane="${drag.model}"]`);
    const left = drag.next[index];
    const right = drag.next[index + 1];
    const duration = lengthOf(selected);
    barNode.querySelector(`[data-boundary="${index}"]`).style.left = `${left.end / duration * 100}%`;
    const leftButton = barNode.querySelector(`[data-section="${index}"]`);
    const rightButton = barNode.querySelector(`[data-section="${index + 1}"]`);
    leftButton.style.width = `${(left.end - left.start) / duration * 100}%`;
    rightButton.style.left = `${right.start / duration * 100}%`;
    rightButton.style.width = `${(right.end - right.start) / duration * 100}%`;
  }

  function endBoundary(event) {
    if (!drag || event.pointerId !== drag.pointer) return;
    const edit = drag;
    drag = null;
    if (event.type !== 'pointercancel' && Math.abs(edit.before[edit.index].end - edit.next[edit.index].end) > .001) {
      saveBoundary(edit);
    } else {
      renderLanes();
    }
  }

  const listenOptions = { signal: bound.signal };
  root.addEventListener('pointerdown', startBoundary, listenOptions);
  root.addEventListener('pointermove', moveBoundary, listenOptions);
  root.addEventListener('pointerup', endBoundary, listenOptions);
  root.addEventListener('pointercancel', endBoundary, listenOptions);

  root.addEventListener('click', async event => {
    const action = event.target.closest('[data-player]')?.dataset.player;
    if (action === 'track-play') return playTrack();
    if (action === 'stop-other') return audio.pause();
    if (action === 'retry') return setTrack(selected, true);
    if (action === 'center') return centerDetail();
    if (action === 'zoom-in' || action === 'zoom-out') {
      zoomIndex = clamp(zoomIndex + (action === 'zoom-in' ? -1 : 1), 0, ZOOM.length - 1);
      centerDetail(trackPosition());
      return;
    }
    if (action === 'undo-boundary' && undo) return saveBoundary(undo, true);
    if (action === 'relink' && selected) {
      const track = selected;
      try {
        const linked = await onRelink?.(track);
        if (selected?.id === track.id && linked !== false) setTrack(linked?.id ? linked : selected, true);
      } catch (error) {
        onStatus?.(error.message, true);
      }
      return;
    }
    if (action === 'save-cue' && selected && onCueChange) {
      const track = selected;
      try {
        const saved = await onCueChange(track, Math.min(lengthOf(track), Math.round(trackPosition() * 100) / 100));
        if (selected?.id === track.id && saved?.id === track.id) setTrack(saved);
      } catch (error) {
        onStatus?.(error.message, true);
      }
      return;
    }
    const canvas = event.target.closest('[data-wave]');
    const section = event.target.closest('[data-section]');
    const cue = event.target.closest('[data-cue-time]');
    if (canvas?.dataset.wave === 'overview') seekTrack(positionFrom(event, canvas), true);
    if (canvas?.dataset.wave === 'detail') seekTrack(positionFrom(event, canvas, detailStart, detailSize()));
    if (section) {
      const part = sectionsIn(selected, section.dataset.model)[Number(section.dataset.section)];
      if (part) seekTrack(part.start, true);
    }
    if (cue) seekTrack(Number(cue.dataset.cueTime), true);
  }, listenOptions);

  root.addEventListener('keydown', event => {
    const wave = event.target.closest('[data-wave]');
    const handle = event.target.closest('[data-boundary]');
    const arrows = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 };
    const direction = arrows[event.key];
    const increment = event.shiftKey ? .1 : 1;
    if (wave && (direction || event.key === 'Home' || event.key === 'End')) {
      event.preventDefault();
      const detail = wave.dataset.wave === 'detail';
      const start = detail ? detailStart : 0;
      const end = start + (detail ? detailSize() : lengthOf(selected));
      const next = event.key === 'Home' ? start : event.key === 'End' ? end : trackPosition() + direction * increment;
      seekTrack(clamp(next, start, end), !detail);
    }
    if (handle && direction && !sectionChange) {
      event.preventDefault();
      const model = handle.dataset.model;
      const index = Number(handle.dataset.boundary);
      const before = sectionsIn(selected, model);
      const next = adjustBoundary(before, index, before[index].end + direction * increment);
      saveBoundary({ id: selected.id, model, before, next, wasCorrected: isCorrected(selected, model) });
    }
  }, listenOptions);

  find('[data-wave-tint]').addEventListener('change', event => {
    tint = event.target.value;
    paint();
  }, listenOptions);

  rehearsal.addEventListener('click', event => {
    const button = event.target.closest('[data-player]');
    if (!button) return;
    const { player: action, side } = button.dataset;
    const deck = decks[side];
    if (side) activeDeck = side;
    if (action === 'deck-play') playOne(deck);
    if (action === 'both') playBoth();
    if (action === 'audition') rehearseTransition();
    if (action === 'unload') unloadDeck(deck);
    if (action === 'deck-cue') {
      if (deck.clip && (deck.cue < deck.clip.start || deck.cue >= deck.clip.end)) deck.clip = null;
      seekDeck(deck, deck.cue);
    }
    if (action === 'cue-here') {
      deck.cue = clampCue(deck, clipPosition(deck));
      onPlanChange?.({ [side === 'A' ? 'source_cue' : 'target_cue']: deck.cue });
    }
    if (action === 'solo') {
      solo = solo === side ? null : side;
      updateMix();
    }
    refreshDeckUI();
  }, listenOptions);

  rehearsal.addEventListener('input', event => {
    const deck = decks[event.target.closest('[data-deck]')?.dataset.deck];
    if ('fader' in event.target.dataset) {
      if (audition) audition.manualMix = true;
      updateMix();
    }
    if ('volume' in event.target.dataset) updateMix();
    if ('deckSeek' in event.target.dataset && deck) {
      activeDeck = deck.name;
      seekDeck(deck, Number(event.target.value));
    }
  }, listenOptions);

  rehearsal.addEventListener('change', event => {
    const deck = decks[event.target.closest('[data-deck]')?.dataset.deck];
    if ('deckZoom' in event.target.dataset) {
      deckZoom = Number(event.target.value);
      for (const item of Object.values(decks)) item.waveStart = 0;
    }
    if ('mode' in event.target.dataset && deck) {
      const position = clipPosition(deck);
      cancelPrepare();
      stopDecks();
      deck.clip = null;
      deck.position = position;
      deck.mode = event.target.value;
      activeDeck = deck.name;
      onPlanChange?.({ [deck.name === 'A' ? 'source_mode' : 'target_mode']: deck.mode });
      status(`Deck ${deck.name} set to ${deck.mode === 'planned' ? 'Planned' : 'Original'} playback.`);
    }
    if ('method' in event.target.dataset || 'handoff' in event.target.dataset) {
      cancelPrepare();
      updateMethodUI();
      onPlanChange?.({
        method: findRehearsal('[data-method]').value,
        overlap: clamp(numeric(findRehearsal('[data-handoff]').value, 8), 0, overlapLimit),
      });
    }
    refreshDeckUI();
  }, listenOptions);

  rehearsal.addEventListener('keydown', event => {
    if (!deckZoom || !event.target.matches('[data-deck-seek]') || !['PageUp', 'PageDown'].includes(event.key)) return;
    const deck = decks[event.target.closest('[data-deck]').dataset.deck];
    event.preventDefault();
    activeDeck = deck.name;
    seekDeck(deck, clipPosition(deck) + (event.key === 'PageUp' ? -deckZoom : deckZoom));
    event.target.value = String(deck.position);
  }, listenOptions);

  document.addEventListener('keydown', event => {
    if (event.code !== 'Space' || event.repeat || event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey) return;
    if (event.target.closest?.('button, input, textarea, select, a, [contenteditable], [role="slider"], [role="button"]')) return;
    const deck = decks[activeDeck];
    if (event.shiftKey && (pending || Object.values(decks).some(item => item.run) || deckNames.every(name => isAvailable(decks[name].source)))) {
      event.preventDefault();
      playBoth();
    } else if (!event.shiftKey && isAvailable(deck.source)) {
      event.preventDefault();
      playOne(deck);
    } else if (!event.shiftKey && (canStream(source) || !audio.paused)) {
      event.preventDefault();
      if (!audio.paused) audio.pause();
      else playTrack();
    }
  }, listenOptions);

  audio.addEventListener('loadedmetadata', () => {
    if (streamPosition > 0) audio.currentTime = clamp(streamPosition, 0, audio.duration || streamPosition);
    updateClock();
  }, listenOptions);
  for (const event of ['play', 'pause', 'ended', 'seeked']) {
    audio.addEventListener(event, () => {
      if (streamId && audio.readyState > 0) savedPositions.set(streamId, audio.currentTime);
      refreshTrackUI();
      ensureFrame();
    }, listenOptions);
  }
  audio.addEventListener('error', () => {
    if (selected?.id !== streamId) return;
    source = { ...source, playback_status: 'failed', message: 'Audio could not be opened. Refresh the source to try again.', retry: true };
    refreshTrackUI();
  }, listenOptions);

  const resize = new ResizeObserver(entries => {
    if (entries.some(entry => root.contains(entry.target))) paint();
    for (const deck of Object.values(decks)) {
      if (entries.some(entry => deck.view.contains(entry.target))) paintDeck(deck);
    }
  });
  for (const canvas of root.querySelectorAll('canvas')) resize.observe(canvas);
  for (const canvas of rehearsal.querySelectorAll('canvas')) resize.observe(canvas);

  function refreshUI() {
    refreshTrackUI();
    refreshDeckUI();
  }

  function dispose() {
    if (disposed) return;
    disposed = true;
    cancelPrepare();
    mediaRequest?.abort();
    for (const controller of mediaControllers.values()) controller.abort();
    bound.abort();
    resize.disconnect();
    audio.pause();
    audio.removeAttribute('src');
    audio.load();
    stopDecks();
    for (const deck of Object.values(decks)) deck.clip = null;
    if (context) context.close().catch(() => {});
    cancelAnimationFrame(frame);
    savedPositions = new Map();
    root.remove();
    rehearsal.remove();
  }

  mount(host, rehearsalHost);
  return { mount, setTrack, loadDeck, setPlan, dispose };
}

function initialWaveform(track) {
  const raw = track?.analysis?.waveform;
  if (!raw?.length || !lengthOf(track)) return null;
  return { levels: [{ data: Float32Array.from(raw, value => clamp(Number(value) || 0, 0, 1)),
    count: raw.length, duration: lengthOf(track), packed: false }] };
}

function normaliseWaveform(result, track) {
  if (!result) return null;
  const levels = (result.levels ?? [result]).flatMap(level => {
    const peaks = level.peaks;
    if (!Array.isArray(peaks) || !peaks.length || !Array.isArray(peaks[0])) return [];
    const data = new Float32Array(peaks.length * 2);
    for (let index = 0; index < peaks.length; index++) {
      data[index * 2] = Number(peaks[index][0]) || 0;
      data[index * 2 + 1] = Number(peaks[index][1]) || 0;
    }
    const duration = Number(level.duration ?? result.duration) || lengthOf(track);
    const spacing = Number(level.seconds_per_peak) || duration / peaks.length;
    return duration ? [{ data, count: peaks.length, duration, spacing, packed: true }] : [];
  });
  return levels.length ? { levels } : null;
}

function chooseLevel(waveform, seconds, pixels) {
  if (!waveform?.levels.length) return null;
  const density = pixels / seconds;
  return waveform.levels.reduce((best, level) => {
    const distance = entry => Math.abs(Math.log((entry.count / entry.duration) / density));
    return distance(level) < distance(best) ? level : best;
  });
}

function peakRange({ data, count, packed }, spacing, start, end) {
  const first = clamp(Math.floor(start / spacing), 0, count - 1);
  const last = clamp(Math.ceil(end / spacing), first + 1, count);
  let low = 0;
  let high = 0;
  for (let index = first; index < last; index++) {
    low = Math.min(low, packed ? data[index * 2] : -data[index]);
    high = Math.max(high, packed ? data[index * 2 + 1] : data[index]);
  }
  return [low, high];
}

function deckGrid(track) {
  const grid = track?.musical_evidence?.beatgrid ?? track?.analysis?.musical_evidence?.beatgrid;
  return grid?.bpm >= 20 && grid.bpm <= 350 && Number.isFinite(grid.phase_seconds) ? grid : null;
}

function drawDeckWave({ brush, width, height, scale }, deck, extent, marks, detailed) {
  brush.clearRect(0, 0, width, height);
  const start = deck.waveStart;
  const end = start + extent;
  const xAt = time => (time - start) * width / extent;
  const center = height * .55;
  brush.fillStyle = '#333740';
  brush.fillRect(0, center, width, scale);
  const level = extent && chooseLevel(deck.waveform, extent, width / scale);
  if (!level) return;

  const grid = detailed ? deckGrid(deck.track) : null;
  const interval = grid ? 60 / grid.bpm : extent / (detailed ? 6 : 12);
  const phase = grid?.phase_seconds ?? 0;
  const firstTick = Math.ceil((start - phase) / interval);
  for (let time = phase + firstTick * interval; time < end; time += interval) {
    brush.fillRect(xAt(time), 0, scale, height);
  }

  const colors = deck.name === 'A' ? ['#d99549', '#ffcf94'] : ['#3b9ab5', '#98e5f4'];
  const spacing = level.spacing || level.duration / level.count;
  const amplitude = height * .42;
  const magnitude = value => Math.pow(clamp(value, 0, 1), .67) * amplitude;
  for (let pixel = 0; pixel < width; pixel += scale) {
    const time = start + pixel / width * extent;
    const [low, high] = peakRange(level, spacing, time, time + scale / width * extent);
    const upper = magnitude(high);
    const lower = magnitude(-low);
    brush.fillStyle = colors[0];
    brush.fillRect(pixel, center - upper, scale, upper + lower);
    brush.fillStyle = colors[1];
    brush.fillRect(pixel, center - upper * .44, scale, (upper + lower) * .44);
  }

  brush.font = `700 ${9 * scale}px system-ui`;
  brush.textBaseline = 'top';
  const cueMarks = [{ seconds: deck.cue, color: colors[1], name: 'Cue' }, ...marks];
  for (const mark of cueMarks) {
    if (mark.seconds < start || mark.seconds > end) continue;
    const x = clamp(xAt(mark.seconds), 0, width - scale);
    brush.fillStyle = mark.color;
    brush.fillRect(x, 0, scale, height);
    if (!mark.slot) continue;
    const labelWidth = 14 * scale;
    const labelX = Math.min(x, width - labelWidth);
    brush.fillRect(labelX, 0, labelWidth, 12 * scale);
    brush.fillStyle = '#12151a';
    brush.fillText(mark.slot, labelX + 3.5 * scale, 1.5 * scale);
  }
}
