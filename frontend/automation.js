const deckLabels = { source: 'A · Outgoing', target: 'B · Incoming' };
const methods = { hard_cut: 'Hard Cut', blend: 'Blend', echo_out: 'Echo Out', loop_transition: 'Active Loop' };
const templates = ['Hard Cut', 'Tempo Ramp', 'Bass Swap', 'Filter Blend', 'Echo Out', 'Active Loop', 'Extended Blend', 'Custom'];
const curves = { linear: 'Linear', step: 'Stepped', exponential: 'Exponential', logarithmic: 'Logarithmic' };
const parameters = {
  gain: { label: 'Gain', min: 0, max: 2, value: 1 },
  tempo_ratio: { label: 'Tempo ratio', min: 0.5, max: 2, value: 1 },
  pitch: { label: 'Pitch (st)', min: -12, max: 12, value: 0 },
  low_db: { label: 'Low EQ (dB)', min: -24, max: 12, value: 0 },
  mid_db: { label: 'Mid EQ (dB)', min: -24, max: 12, value: 0 },
  high_db: { label: 'High EQ (dB)', min: -24, max: 12, value: 0 },
  lowpass_hz: { label: 'Low-pass (Hz)', min: 20, max: 20_000, value: 20_000 },
  highpass_hz: { label: 'High-pass (Hz)', min: 20, max: 20_000, value: 20 },
  echo: { label: 'Echo mix', min: 0, max: 1, value: 0 },
  reverb: { label: 'Reverb mix', min: 0, max: 1, value: 0 },
};
const sides = Object.keys(deckLabels);
const colors = { source: '#e9ad67', target: '#76cdd1' };
const clone = value => JSON.parse(JSON.stringify(value));
const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
const round = value => Number(value.toFixed(5));
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
const deck = () => ({ key_lock: true, lanes: [] });
const point = (time, value, curve = 'linear') => ({ time: round(time), value, curve });
const lane = (parameter, ...points) => ({ parameter, enabled: true, hidden: false, points });
const audioSignature = recipe => JSON.stringify(recipe, (key, value) => key === 'hidden' ? undefined : value);

function makeRecipe(source, target, template = 'Hard Cut') {
  const sourceLength = Number(source.duration) || 1;
  const targetLength = Number(target.duration) || 1;
  const handoff = round(Math.min(8, sourceLength * 0.65));
  const tail = round(Math.min(6, targetLength * 0.85, 90 - handoff));
  const duration = round(handoff + tail);
  const recipe = {
    version: 1, method: 'hard_cut', duration, handoff, source_cue: handoff,
    target_start: handoff, target_cue: 0, source: deck(), target: deck(),
  };
  if (template === 'Hard Cut' || template === 'Custom') return recipe;
  if (template === 'Tempo Ramp') {
    recipe.source.lanes.push(lane('tempo_ratio', point(0, 1), point(handoff, 1.08)));
    recipe.source_cue = round(Math.min(sourceLength * 0.85, handoff * 1.04));
    return recipe;
  }
  if (template === 'Echo Out') {
    recipe.method = 'echo_out';
    const lead = round(Math.min(2, handoff * 0.7));
    recipe.source.lanes.push(
      lane('echo', point(handoff - lead, 0), point(handoff, 0.55)),
    );
    return recipe;
  }
  const extended = template === 'Extended Blend';
  const overlap = round(Math.min(extended ? 6 : 2.5, handoff * (extended ? 0.8 : 0.55), targetLength * (extended ? 0.25 : 0.1)));
  recipe.method = template === 'Active Loop' ? 'loop_transition' : 'blend';
  recipe.target_start = round(handoff - overlap);
  recipe.source.lanes.push(lane('gain', point(recipe.target_start, 1), point(handoff, 0)));
  recipe.target.lanes.push(lane('gain', point(recipe.target_start, 0), point(handoff, 1)));
  if (template === 'Bass Swap') {
    const swap = round(recipe.target_start + overlap / 2);
    recipe.source.lanes.push(lane('low_db', point(recipe.target_start, 0, 'step'), point(swap, -24)));
    recipe.target.lanes.push(lane('low_db', point(recipe.target_start, -24, 'step'), point(swap, 0)));
  } else if (template === 'Filter Blend') {
    recipe.source.lanes.push(lane('lowpass_hz', point(recipe.target_start, 20_000), point(handoff, 550, 'logarithmic')));
    recipe.target.lanes.push(lane('highpass_hz', point(recipe.target_start, 500), point(handoff, 20, 'exponential')));
  } else if (template === 'Active Loop') {
    if (overlap < 0.1) return null;
    recipe.source.loop = {
      start: round(handoff - overlap), end: round(handoff - overlap / 2),
      from_time: round(handoff - overlap), to_time: handoff,
    };
  }
  return recipe;
}

function originalSettings(recipe) {
  const baseline = clone(recipe);
  baseline.source = deck();
  baseline.target = deck();
  baseline.method = recipe.method === 'hard_cut' ? 'hard_cut' : 'blend';
  return baseline;
}

function fallbackWave(track) {
  const samples = track.analysis?.waveform;
  if (!Array.isArray(samples) || !samples.length || !track.duration) return null;
  return {
    width: track.duration / samples.length,
    peaks: samples.map(value => [-Math.abs(value), Math.abs(value)]),
  };
}

function drawCanvas(canvas, painter) {
  const { width, height } = canvas.getBoundingClientRect();
  if (!width || !height) return;
  const scale = window.devicePixelRatio || 1;
  const targetWidth = Math.round(width * scale);
  const targetHeight = Math.round(height * scale);
  if (canvas.width !== targetWidth || canvas.height !== targetHeight) {
    canvas.width = targetWidth;
    canvas.height = targetHeight;
  }
  const context = canvas.getContext('2d');
  context.setTransform(scale, 0, 0, scale, 0, 0);
  context.globalAlpha = 1;
  context.clearRect(0, 0, width, height);
  painter(context, width, height);
}

function axisMarks(duration) {
  const step = [0.5, 1, 2, 5, 10, 15].find(increment => duration / increment <= 9) ?? 20;
  const labels = [];
  for (let time = 0; time < duration - 0.25; time += step) labels.push(time);
  return [...labels, duration];
}

function interpolateCurve(curve, progress) {
  if (curve === 'step') return progress === 1 ? 1 : 0;
  if (curve === 'exponential') return progress ** 2;
  if (curve === 'logarithmic') return Math.log1p(9 * progress) / Math.log(10);
  return progress;
}

function nominalSourceTime(recipe, side, time) {
  return side === 'source'
    ? recipe.source_cue + time - recipe.handoff
    : recipe.target_cue + time - recipe.target_start;
}

export function createAutomation({ api, notify }) {
  const dialog = document.createElement('dialog');
  dialog.className = 'automation-editor';
  dialog.setAttribute('aria-labelledby', 'automation-heading');
  dialog.innerHTML = `
    <header class="automation-header">
      <div><h2 id="automation-heading">Edit Automation</h2><p data-automation-pair></p></div>
      <button class="button ghost" type="button" data-auto="close" aria-label="Close automation editor">Close</button>
    </header>
    <div class="automation-body">
      <section aria-label="Transition overview" class="automation-overview">
        <label>Template<select data-auto-template>${templates.map(name => `<option>${name}</option>`).join('')}</select></label>
        <button class="button" type="button" data-auto="template">Apply template</button>
        <label>Method<select data-auto-field="method">${Object.entries(methods).map(([id, name]) => `<option value="${id}">${name}</option>`).join('')}</select></label>
        ${Object.entries({
          source_cue: 'A · source cue (s)', target_cue: 'B · source cue (s)',
          handoff: 'Handoff (s)', target_start: 'B · starts (s)', duration: 'Duration (s)',
        }).map(([id, label]) => `<label>${label}<input type="number" inputmode="decimal" step="any" min="0" data-auto-field="${id}" required></label>`).join('')}
      </section>
      <section aria-label="Shared rehearsal timeline" class="automation-timeline">
        <div class="automation-heading"><h3>Rehearsal timeline</h3><p data-wave-warning hidden>Source waveform alignment is approximate when tempo or loops are active.</p></div>
        <div class="automation-axis" data-automation-axis aria-hidden="true"></div>
        ${sides.map(side => `<div class="automation-wave" data-auto-deck="${side}">
          <div><strong>${deckLabels[side]}</strong><span data-track-title="${side}"></span><span data-wave-status="${side}"></span></div>
          <canvas data-auto-wave="${side}" role="img" aria-label="${deckLabels[side]} waveform" title="Click to seek in the loaded rehearsal"></canvas>
        </div>`).join('')}
        <p class="automation-legend"><span>Handoff</span><span>B starts</span><span>Estimated beat grid</span></p>
      </section>
      <section aria-label="Automation lanes" class="automation-lanes">
        ${sides.map(side => `<div class="automation-deck" data-auto-deck="${side}"></div>`).join('')}
      </section>
      <details class="automation-advanced">
        <summary>Advanced</summary>
        <div class="automation-lanes" data-auto-advanced></div>
      </details>
    </div>
    <footer class="automation-footer">
      <audio controls preload="none" data-auto-audio aria-label="Rendered transition rehearsal" hidden></audio>
      <p role="status" aria-live="polite" data-auto-status></p>
      <div class="automation-actions">
        <button class="button" type="button" data-auto="preview">Rehearse</button>
        <button class="button ghost" type="button" data-auto="compare">Original settings</button>
        <button class="button" type="button" data-auto="cancel-render" hidden>Cancel render</button>
        <div class="automation-spacer"></div>
        <button class="button ghost" type="button" data-auto="undo">Undo</button>
        <button class="button ghost" type="button" data-auto="redo">Redo</button>
        <button class="button primary" type="button" data-auto="save">Save draft</button>
      </div>
    </footer>`;
  document.body.append(dialog);

  const element = selector => dialog.querySelector(selector);
  const audio = element('[data-auto-audio]');
  const status = element('[data-auto-status]');
  const waveElements = Object.fromEntries(sides.map(side => [side, element(`[data-auto-wave="${side}"]`)]));
  const laneHosts = Object.fromEntries(sides.map(side => [side, element(`.automation-deck[data-auto-deck="${side}"]`)]));
  const numberField = (label, value, min, max, dataset) =>
    `<label>${label}<input type="number" inputmode="decimal" min="${min}" max="${max}" step="any" value="${value}" ${dataset} required></label>`;
  let state = null;
  let paintFrame = 0;
  let drag = null;
  let pendingCancellation = Promise.resolve();

  const setStatus = (message = '', error = false) => {
    status.textContent = message;
    status.classList.toggle('automation-error', error);
  };

  function drawWave(ctx, width, height, side) {
    const recipe = state.recipe;
    const track = state[side];
    const wave = state.waves[side];
    const x = time => time / recipe.duration * width;
    const timeAt = column => column / width * recipe.duration;
    const starts = side === 'source' ? 0 : recipe.target_start;
    const handoff = recipe.handoff;
    const cue = side === 'source' ? recipe.source_cue : recipe.target_cue;
    const anchor = side === 'source' ? handoff : starts;
    ctx.fillStyle = '#131519';
    ctx.fillRect(0, 0, width, height);
    const loop = recipe[side].loop;
    if (loop) {
      ctx.fillStyle = 'rgba(190, 164, 255, 0.13)';
      ctx.fillRect(x(loop.from_time), 0, x(loop.to_time - loop.from_time), height);
    }
    const bpm = Number(track.bpm);
    if (bpm > 0) {
      const period = 60 / bpm;
      const firstBeat = anchor - cue;
      for (let beat = Math.ceil(-firstBeat / period); beat <= Math.floor((recipe.duration - firstBeat) / period); beat++) {
        const tick = firstBeat + beat * period;
        if (tick < starts || tick > recipe.duration || x(period) < 4) continue;
        ctx.fillStyle = beat % 4 === 0 ? '#424146' : '#282a30';
        ctx.fillRect(x(tick), 0, 1, height);
      }
    }
    if (wave) {
      ctx.strokeStyle = colors[side];
      ctx.beginPath();
      for (let column = 0; column < width; column += 1) {
        const time = timeAt(column);
        const sourceTime = nominalSourceTime(recipe, side, time);
        if (time < starts || sourceTime < 0 || sourceTime >= track.duration) continue;
        if (side === 'source' && time > handoff) continue;
        const sample = wave.peaks[Math.floor(sourceTime / wave.width)];
        if (!sample) continue;
        const middle = height / 2;
        ctx.moveTo(column + 0.5, middle - sample[1] * middle * 0.84);
        ctx.lineTo(column + 0.5, middle - sample[0] * middle * 0.84);
      }
      ctx.stroke();
    }
    for (const [time, color] of [[recipe.target_start, '#79cfd3'], [handoff, '#f2b96b']]) {
      ctx.fillStyle = color;
      ctx.fillRect(clamp(x(time) - 0.5, 0, width - 1), 0, 1, height);
    }
    if (!audio.hidden) {
      ctx.fillStyle = '#fff4e4';
      ctx.fillRect(clamp(x(audio.currentTime) - 0.5, 0, width - 2), 0, 2, height);
    }
  }

  function paintLane(canvas, side, index) {
    const active = state.recipe[side].lanes[index];
    const attribute = parameters[active.parameter];
    drawCanvas(canvas, (ctx, width, height) => {
      const y = value => 5 + (attribute.max - value) / (attribute.max - attribute.min) * (height - 10);
      const x = time => 5 + (width - 10) * time / state.recipe.duration;
      ctx.fillStyle = '#131519';
      ctx.fillRect(0, 0, width, height);
      ctx.fillStyle = '#303137';
      ctx.fillRect(0, y(attribute.value), width, 1);
      const points = active.points;
      if (!points.length) return;
      ctx.strokeStyle = colors[side];
      ctx.lineWidth = 1.5;
      ctx.globalAlpha = active.enabled ? 1 : 0.42;
      ctx.beginPath();
      ctx.moveTo(0, y(points[0].value));
      ctx.lineTo(x(points[0].time), y(points[0].value));
      for (let index = 1; index < points.length; index++) {
        const before = points[index - 1];
        const after = points[index];
        for (let subdivision = 1; subdivision <= 24; subdivision++) {
          const ratio = subdivision / 24;
          const time = before.time + ratio * (after.time - before.time);
          const value = before.value + (after.value - before.value) * interpolateCurve(before.curve, ratio);
          ctx.lineTo(x(time), y(value));
        }
      }
      ctx.lineTo(width, y(points.at(-1).value));
      ctx.stroke();
      ctx.fillStyle = colors[side];
      for (const item of points) {
        ctx.beginPath();
        ctx.arc(x(item.time), y(item.value), 3, 0, Math.PI * 2);
        ctx.fill();
      }
    });
  }

  function repaint() {
    if (paintFrame) return;
    paintFrame = requestAnimationFrame(() => {
      paintFrame = 0;
      if (!state || !dialog.open) return;
      for (const side of sides) drawCanvas(waveElements[side], (ctx, width, height) => drawWave(ctx, width, height, side));
      for (const item of dialog.querySelectorAll('canvas[data-auto-curve]')) {
        paintLane(item, item.dataset.side, Number(item.dataset.autoCurve));
      }
    });
  }

  function renderControls() {
    const recipe = state.recipe;
    const limits = {
      source_cue: state.source.duration, target_cue: state.target.duration,
      handoff: recipe.duration, target_start: recipe.handoff, duration: 90,
    };
    for (const input of dialog.querySelectorAll('[data-auto-field]')) {
      const field = input.dataset.autoField;
      input.value = recipe[field];
      if (limits[field] != null) input.max = limits[field];
      if (field === 'duration') input.min = 0.05;
      input.disabled = field === 'target_start' && recipe.method === 'hard_cut';
    }
    const marks = axisMarks(recipe.duration);
    element('[data-automation-axis]').innerHTML = marks.map((time, index) =>
      `<span style="left:${time / recipe.duration * 100}%" data-axis-position="${index === 0 ? 'first' : time === recipe.duration ? 'last' : 'middle'}">${round(time)} s</span>`).join('');
    element('[data-wave-warning]').hidden = !sides.some(side =>
      recipe[side].loop || recipe[side].lanes.some(item => item.parameter === 'tempo_ratio' && item.enabled));
    for (const side of sides) {
      const track = state[side];
      const tempo = recipe[side].lanes.find(item => item.parameter === 'tempo_ratio' && item.enabled);
      const original = track.bpm ? ` · ${track.bpm} BPM original` : '';
      const planned = track.bpm && tempo?.points.length
        ? ` · ${(track.bpm * tempo.points[0].value).toFixed(1)}→${(track.bpm * tempo.points.at(-1).value).toFixed(1)} BPM planned` : '';
      element(`[data-track-title="${side}"]`).textContent = `${track.title}${original}${planned}${track.key ? ` · ${track.key}` : ''}`;
    }
    element('[data-auto="undo"]').disabled = !state.undo.length || state.saving;
    element('[data-auto="redo"]').disabled = !state.redo.length || state.saving;
    element('[data-auto="save"]').disabled = state.saving;
    element('[data-auto="save"]').textContent = state.saving ? 'Saving…' : 'Save draft';
  }

  function pointRows(item, side, index) {
    const attr = parameters[item.parameter];
    const limit = state.recipe.duration;
    return item.points.map((current, pointIndex) => {
      const attrs = `data-side="${side}" data-lane="${index}" data-point="${pointIndex}"`;
      return `<div class="automation-point">
        ${numberField('Time (s)', current.time, 0, limit, `${attrs} data-point-field="time"`)}
        ${numberField('Value', current.value, attr.min, attr.max, `${attrs} data-point-field="value"`)}
        <label>Curve<select ${attrs} data-point-field="curve">${Object.entries(curves).map(([id, name]) => `<option value="${id}" ${current.curve === id ? 'selected' : ''}>${name}</option>`).join('')}</select></label>
        <button type="button" class="button ghost" data-auto="remove-point" ${attrs} aria-label="Remove point ${pointIndex + 1}" ${item.points.length === 1 ? 'disabled' : ''}>Remove</button>
      </div>`;
    }).join('');
  }

  function renderLanes() {
    for (const side of sides) {
      const { lanes } = state.recipe[side];
      const available = Object.entries(parameters).filter(([parameter]) => !lanes.some(item => item.parameter === parameter));
      const visible = lanes.map((item, index) => {
        const attrs = `data-side="${side}" data-lane="${index}"`;
        const attr = parameters[item.parameter];
        if (!attr) return '';
        return `<article class="automation-lane">
          <div class="automation-lane-header">
            <h4>${attr.label}</h4>
            <label><input type="checkbox" data-lane-enabled ${attrs} ${item.enabled ? 'checked' : ''}> Apply</label>
            <button type="button" class="button ghost" data-auto="visibility" ${attrs}>${item.hidden ? 'Show' : 'Hide'}</button>
            <button type="button" class="button ghost" data-auto="remove-lane" ${attrs} aria-label="Remove ${attr.label} lane">Remove</button>
          </div>
          ${item.hidden ? '' : `<canvas data-auto-curve="${index}" data-side="${side}" role="img" aria-label="${attr.label} automation curve"></canvas>
            <div class="automation-points">${pointRows(item, side, index)}</div>
            <button type="button" class="button ghost" data-auto="add-point" ${attrs} ${item.points.length >= 256 ? 'disabled' : ''}>Add point</button>`}
        </article>`;
      });
      laneHosts[side].innerHTML = `<div class="automation-heading"><h3>${deckLabels[side]} lanes</h3></div>
        ${visible.join('')}
        ${available.length ? `<div class="automation-add">
          <label><span class="sr-only">Choose ${deckLabels[side]} parameter</span><select data-lane-picker="${side}">
          ${available.map(([id, attr]) => `<option value="${id}">${attr.label}</option>`).join('')}</select></label>
          <button type="button" class="button" data-auto="add-lane" data-side="${side}">Add lane</button>
        </div>` : ''}`;
    }
  }

  function renderAdvanced() {
    const recipe = state.recipe;
    element('[data-auto-advanced]').innerHTML = sides.map(side => {
      const active = recipe[side];
      const display = {
        start: ['Loop source start (s)', state[side].duration],
        end: ['Loop source end (s)', state[side].duration],
        from_time: ['Loop engages (timeline s)', recipe.duration],
        to_time: ['Loop releases (timeline s)', recipe.duration],
      };
      return `<fieldset class="automation-loop"><legend>${deckLabels[side]}</legend>
        <label class="automation-checkbox"><input type="checkbox" data-key-lock data-side="${side}" ${active.key_lock ? 'checked' : ''}> Preserve pitch when tempo changes</label>
        <label class="automation-checkbox"><input type="checkbox" data-enable-loop data-side="${side}" ${active.loop ? 'checked' : ''}> Enable loop</label>
        ${active.loop ? `<div class="automation-loop-times">${Object.entries(display).map(([id, [label, limit]]) => numberField(label, active.loop[id], 0, limit, `data-side="${side}" data-loop-field="${id}"`)).join('')}</div>` : ''}
      </fieldset>`;
    }).join('');
  }

  function updatePreviewControls() {
    const rendering = Boolean(state?.preview);
    element('[data-auto="cancel-render"]').hidden = !rendering;
    for (const action of ['preview', 'compare']) element(`[data-auto="${action}"]`).disabled = rendering;
  }

  function render() {
    renderControls();
    renderLanes();
    renderAdvanced();
    updatePreviewControls();
    repaint();
  }

  function clearAudio() {
    if (state) state.audition = null;
    if (!audio.hidden || audio.hasAttribute('src')) {
      audio.pause();
      audio.hidden = true;
      audio.removeAttribute('src');
      audio.load();
    }
  }

  function cancelRender(session = state) {
    const preview = session?.preview;
    if (preview) {
      session.preview = null;
      if (preview.creation) {
        pendingCancellation = preview.creation
          .then(job => api(`/automation/rehearsals/${encodeURIComponent(job.id)}`, { method: 'DELETE' }))
          .catch(() => {});
      }
    }
    clearAudio();
    if (state) updatePreviewControls();
  }

  function update(next, before = state.recipe) {
    if (JSON.stringify(before) === JSON.stringify(next)) {
      render();
      return;
    }
    state.undo.push(before);
    if (state.undo.length > 50) state.undo.shift();
    state.redo = [];
    state.recipe = next;
    if (audioSignature(before) !== audioSignature(next)) {
      cancelRender();
      setStatus('');
    }
    render();
  }

  function moveHistory(direction) {
    const from = state[direction];
    if (state.saving || !from.length) return;
    const opposite = direction === 'undo' ? 'redo' : 'undo';
    const prior = state.recipe;
    state[opposite].push(prior);
    state.recipe = from.pop();
    if (audioSignature(prior) !== audioSignature(state.recipe)) {
      cancelRender();
      setStatus('');
    }
    render();
  }

  function getItem(target) {
    const side = target.dataset.side;
    const index = Number(target.dataset.lane);
    const pointIndex = Number(target.dataset.point);
    return { side, index, pointIndex };
  }

  function setLaneAction(action, target) {
    const { side, index, pointIndex } = getItem(target);
    const next = clone(state.recipe);
    const lanes = next[side].lanes;
    const active = lanes[index];
    if (action === 'add-lane') {
      const parameter = laneHosts[side].querySelector('[data-lane-picker]').value;
      lanes.push(lane(parameter, point(side === 'source' ? 0 : next.target_start, parameters[parameter].value)));
    } else if (action === 'visibility') {
      active.hidden = !active.hidden;
    } else if (action === 'remove-lane') {
      lanes.splice(index, 1);
    } else if (action === 'remove-point') {
      if (active.points.length === 1) return;
      active.points.splice(pointIndex, 1);
    } else if (action === 'add-point') {
      if (active.points.length >= 256) return;
      const values = [0, ...active.points.map(item => item.time), next.duration].sort((left, right) => left - right);
      let start = values[0];
      let width = 0;
      for (let index = 1; index < values.length; index++) {
        if (values[index] - values[index - 1] > width) {
          start = values[index - 1];
          width = values[index] - start;
        }
      }
      active.points.push(point(start + width / 2, parameters[active.parameter].value));
      active.points.sort((left, right) => left.time - right.time);
    }
    update(next);
    if (action === 'add-lane') laneHosts[side].querySelector('.automation-lane:last-of-type input')?.focus();
    else laneHosts[side].querySelector(`.automation-lane:nth-of-type(${index + 1}) [data-auto="${action}"]`)?.focus();
  }

  function keepFocus(target) {
    if (target.isConnected) return;
    const { side, lane, point } = target.dataset;
    const node = Array.from(dialog.querySelectorAll('input,select')).find(item =>
      item.getAttributeNames().filter(name => name.startsWith('data-')).length &&
      item.dataset.side === side && item.dataset.lane === lane && item.dataset.point === point &&
      Object.keys(target.dataset).every(key => item.dataset[key] === target.dataset[key]));
    node?.focus({ preventScroll: true });
  }

  function formValid() {
    const invalid = dialog.querySelector('input:invalid');
    if (invalid) {
      invalid.reportValidity();
      return false;
    }
    return true;
  }

  async function rehearse(compare) {
    if (!formValid() || state.preview) return;
    const session = state;
    const recipe = compare ? originalSettings(session.recipe) : session.recipe;
    const audition = !compare && session.onAudition && session.revision != null &&
      audioSignature(recipe) === session.savedAudio
      ? { revision: session.revision, handoff: recipe.handoff, previous: 0 } : null;
    const preview = {};
    clearAudio();
    session.preview = preview;
    updatePreviewControls();
    setStatus(compare ? 'Rendering original tempo, pitch and mix settings…' : 'Rendering transition audio…');
    const path = '/automation/rehearsals';
    try {
      await pendingCancellation;
      if (session.preview !== preview || state !== session) return;
      preview.creation = api(path, {
        method: 'POST',
        body: { source_id: session.source.id, target_id: session.target.id, recipe },
      });
      let job = await preview.creation;
      const jobPath = `${path}/${encodeURIComponent(job.id)}`;
      if (session.preview !== preview || state !== session) return;
      for (let poll = 0; poll < 225 && ['pending', 'rendering', 'queued'].includes(job.status); poll++) {
        await wait(400);
        if (session.preview !== preview || state !== session) return;
        job = await api(jobPath);
      }
      if (session.preview !== preview || state !== session) return;
      if (job.status !== 'ready' || !job.audio_url) throw new Error(job.error || 'The audio render did not complete.');
      audio.src = job.audio_url;
      if (audition) audition.rehearsalId = job.id;
      session.audition = audition;
      audio.hidden = false;
      setStatus(compare ? 'Original settings rehearsal ready.' : 'Automation rehearsal ready.');
      void audio.play().catch(() => {
        if (state === session && !audio.hidden && audio.getAttribute('src') === job.audio_url) {
          setStatus('Rehearsal ready. Press Play to listen.');
        }
      });
      repaint();
    } catch (error) {
      if (session.preview === preview && state === session) setStatus(error.message, true);
    } finally {
      if (session.preview === preview && state === session) {
        session.preview = null;
        updatePreviewControls();
      }
    }
  }

  async function save() {
    if (!formValid() || state.saving) return;
    const session = state;
    const recipe = clone(session.recipe);
    session.saving = true;
    renderControls();
    try {
      const saved = await session.save(recipe, session.revision);
      if (state !== session) return;
      session.revision = saved.revision;
      session.savedAudio = audioSignature(saved.recipe ?? recipe);
      if (JSON.stringify(recipe) === JSON.stringify(session.recipe)) {
        session.recipe = clone(saved.recipe ?? recipe);
        render();
      }
      setStatus('Transition draft saved.');
      notify?.('Transition draft saved.');
    } catch (error) {
      if (state === session) setStatus(error.message, true);
    } finally {
      session.saving = false;
      if (state === session) renderControls();
    }
  }

  async function fetchWave(session, side) {
    if (session[side].is_demo) return;
    const signal = session.waveRequests.signal;
    const label = element(`[data-wave-status="${side}"]`);
    const path = `/media/${encodeURIComponent(session[side].id)}/waveform?level=detail`;
    try {
      let result = await api(path, { signal });
      for (let count = 0; count < 125 && result?.status === 'pending'; count++) {
        await wait(600);
        if (signal.aborted) return;
        result = await api(path, { signal });
      }
      if (signal.aborted) return;
      if (!Array.isArray(result?.peaks) || !(result.seconds_per_peak > 0)) {
        throw new Error(result?.error || 'Waveform unavailable');
      }
      session.waves[side] = { peaks: result.peaks, width: result.seconds_per_peak };
      label.textContent = '';
      repaint();
    } catch (error) {
      if (!signal.aborted) label.textContent = session.waves[side] ? 'Overview resolution' : error.message;
    }
  }

  function discardSession() {
    if (!state) return;
    state.waveRequests.abort();
    cancelRender();
    state = null;
    drag = null;
  }

  function close() {
    discardSession();
    if (dialog.open) dialog.close();
  }

  function open({ source, target, recipe, revision, save, onAudition, previewOnOpen = false }) {
    discardSession();
    state = {
      source, target, recipe: recipe ? clone(recipe) : makeRecipe(source, target),
      revision, save, onAudition, savedAudio: recipe ? audioSignature(recipe) : null,
      waves: { source: fallbackWave(source), target: fallbackWave(target) },
      waveRequests: new AbortController(), undo: [], redo: [], saving: false, preview: null,
    };
    element('[data-automation-pair]').textContent = `${source.title} → ${target.title}`;
    element('[data-auto-template]').value = recipe ? 'Custom' : 'Hard Cut';
    element('.automation-advanced').open = false;
    for (const side of sides) {
      const track = state[side];
      element(`[data-wave-status="${side}"]`).textContent = state.waves[side] ? '' : track.is_demo ? 'Waveform unavailable' : 'Loading waveform…';
    }
    setStatus('');
    render();
    if (!dialog.open) dialog.showModal();
    for (const side of sides) void fetchWave(state, side);
    repaint();
    if (previewOnOpen && recipe) void rehearse(false);
  }

  dialog.addEventListener('cancel', event => {
    event.preventDefault();
    close();
  });
  dialog.addEventListener('click', event => {
    const control = event.target.closest('[data-auto]');
    if (!state || !control) return;
    const action = control.dataset.auto;
    if (action === 'close') close();
    else if (action === 'save') void save();
    else if (action === 'preview' || action === 'compare') void rehearse(action === 'compare');
    else if (action === 'cancel-render') {
      cancelRender();
      setStatus('Render cancelled.');
    } else if (action === 'undo' || action === 'redo') moveHistory(action);
    else if (action === 'template') {
      const template = element('[data-auto-template]').value;
      const recipe = makeRecipe(state.source, state.target, template);
      if (recipe) update(recipe);
      else setStatus('The selected recordings are too short for this template.', true);
    } else setLaneAction(action, control);
  });
  dialog.addEventListener('change', event => {
    if (!state) return;
    const target = event.target;
    const next = clone(state.recipe);
    let hint = '';
    if (target.matches('[data-auto-field]')) {
      if (!target.checkValidity()) return;
      const field = target.dataset.autoField;
      next[field] = field === 'method' ? target.value : target.valueAsNumber;
      if (field === 'handoff' && (next.handoff >= next.duration || next.handoff < next.target_start && next.method !== 'hard_cut')) {
        target.value = state.recipe.handoff;
        setStatus('The handoff must follow the incoming start and leave time on the timeline.', true);
        return;
      }
      if (field === 'duration') {
        if (next.handoff > next.duration || next.target_start >= next.duration ||
            sides.some(side => next[side].loop?.to_time > next.duration || next[side].lanes.some(item => item.points.at(-1).time > next.duration))) {
          target.value = state.recipe.duration;
          setStatus('Move the handoff, starts, loops and points inside the new duration first.', true);
          return;
        }
      }
      if (next.method === 'hard_cut') next.target_start = next.handoff;
      if (field === 'method' && next.method === 'loop_transition' && !next.source.loop && !next.target.loop) {
        element('.automation-advanced').open = true;
        hint = 'Enable a loop on either deck to use the Active Loop method.';
      }
    } else if (target.matches('[data-lane-enabled]')) {
      const { side, index } = getItem(target);
      next[side].lanes[index].enabled = target.checked;
    } else if (target.matches('[data-point-field]')) {
      if (!target.checkValidity()) return;
      const { side, index, pointIndex } = getItem(target);
      const points = next[side].lanes[index].points;
      const field = target.dataset.pointField;
      if (field === 'time' && points.some((item, itemIndex) => itemIndex !== pointIndex && item.time === target.valueAsNumber)) {
        target.value = points[pointIndex].time;
        setStatus('Each point in a lane needs a distinct time.', true);
        return;
      }
      const edited = points[pointIndex];
      edited[field] = field === 'curve' ? target.value : target.valueAsNumber;
      points.sort((left, right) => left.time - right.time);
      target.dataset.point = String(points.indexOf(edited));
    } else if (target.matches('[data-key-lock]')) {
      next[target.dataset.side].key_lock = target.checked;
    } else if (target.matches('[data-enable-loop]')) {
      const side = target.dataset.side;
      if (target.checked) {
        const anchor = side === 'source' ? Math.max(0, next.handoff - 1) : next.target_start;
        const cue = Math.max(0, nominalSourceTime(next, side, anchor));
        const limit = side === 'source' ? next.handoff : next.duration;
        const available = Math.min(1, state[side].duration - cue, limit - anchor);
        if (available < 0.1) {
          target.checked = false;
          setStatus('Leave some playable audio after the cue before enabling a loop.', true);
          return;
        }
        next[side].loop = { start: cue, end: round(cue + available / 2), from_time: anchor, to_time: round(anchor + available) };
      } else {
        delete next[side].loop;
        if (next.method === 'loop_transition' && !next.source.loop && !next.target.loop) {
          next.method = 'blend';
          hint = 'Switched to Blend because no loop remains.';
        }
      }
    } else if (target.matches('[data-loop-field]')) {
      if (!target.checkValidity()) return;
      next[target.dataset.side].loop[target.dataset.loopField] = target.valueAsNumber;
    } else return;
    update(next);
    if (hint) setStatus(hint);
    keepFocus(target);
  });
  dialog.addEventListener('keydown', event => {
    if (!state || !(event.metaKey || event.ctrlKey) || event.target.matches('input,select') || event.key.toLowerCase() !== 'z') return;
    event.preventDefault();
    moveHistory(event.shiftKey ? 'redo' : 'undo');
  });
  dialog.addEventListener('pointerdown', event => {
    const canvas = event.target.closest('[data-auto-curve]');
    if (!state || !canvas || event.button !== 0) return;
    const side = canvas.dataset.side;
    const index = Number(canvas.dataset.autoCurve);
    const active = state.recipe[side].lanes[index];
    const attr = parameters[active.parameter];
    const bounds = canvas.getBoundingClientRect();
    const pointIndex = active.points.findIndex(item => {
      const x = 5 + item.time / state.recipe.duration * (bounds.width - 10);
      const y = 5 + (attr.max - item.value) / (attr.max - attr.min) * (bounds.height - 10);
      return Math.hypot(event.clientX - bounds.left - x, event.clientY - bounds.top - y) < 10;
    });
    if (pointIndex < 0) return;
    canvas.setPointerCapture(event.pointerId);
    drag = { canvas, side, index, pointIndex, before: clone(state.recipe), pointerId: event.pointerId, bounds };
  });
  dialog.addEventListener('pointermove', event => {
    if (!drag || event.pointerId !== drag.pointerId) return;
    const { canvas, side, index, pointIndex, bounds } = drag;
    const item = state.recipe[side].lanes[index];
    const attr = parameters[item.parameter];
    const maxTime = item.points[pointIndex + 1]?.time ?? state.recipe.duration;
    const minTime = item.points[pointIndex - 1]?.time ?? 0;
    const time = (event.clientX - bounds.left - 5) / Math.max(1, bounds.width - 10) * state.recipe.duration;
    const value = attr.max - (event.clientY - bounds.top - 5) / Math.max(1, bounds.height - 10) * (attr.max - attr.min);
    const current = item.points[pointIndex];
    const lower = pointIndex ? minTime + 0.00001 : minTime;
    const upper = pointIndex < item.points.length - 1 ? maxTime - 0.00001 : maxTime;
    if (lower <= upper) current.time = round(clamp(time, lower, upper));
    current.value = round(clamp(value, attr.min, attr.max));
    paintLane(canvas, side, index);
  });
  dialog.addEventListener('pointerup', event => {
    if (!drag || event.pointerId !== drag.pointerId) return;
    const { before } = drag;
    drag = null;
    update(state.recipe, before);
  });
  dialog.addEventListener('pointercancel', event => {
    if (!drag || event.pointerId !== drag.pointerId) return;
    state.recipe = drag.before;
    drag = null;
    render();
  });
  for (const canvas of Object.values(waveElements)) {
    canvas.addEventListener('click', event => {
      if (!state || audio.hidden || !Number.isFinite(audio.duration)) return;
      const bounds = canvas.getBoundingClientRect();
      audio.currentTime = clamp((event.clientX - bounds.left) / bounds.width * state.recipe.duration, 0, audio.duration);
      repaint();
    });
  }
  for (const name of ['play', 'pause', 'timeupdate', 'seeked', 'ended']) audio.addEventListener(name, repaint);
  audio.addEventListener('seeking', () => {
    if (state?.audition) state.audition.previous = audio.currentTime;
  });
  audio.addEventListener('timeupdate', async () => {
    const session = state;
    const audition = session?.audition;
    if (!audition || audio.paused || audio.seeking) return;
    const heardHandoff = audition.previous <= audition.handoff && audio.currentTime > audition.handoff;
    audition.previous = audio.currentTime;
    if (!heardHandoff) return;
    session.audition = null;
    try {
      await session.onAudition(audition.revision, audition.rehearsalId);
      if (state === session) setStatus('Rehearsed through the handoff. You can now mark this revision tested by ear.');
    } catch (error) {
      if (state === session) setStatus(error.message, true);
    }
  });
  audio.addEventListener('error', () => {
    if (!audio.hidden) setStatus('This window could not play the rendered audio.', true);
  });
  new ResizeObserver(repaint).observe(dialog);

  return { open, close };
}
