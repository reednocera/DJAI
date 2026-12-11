export function createCollectionTools({ api, escape, data, reload, reloadTracks, recordHistory }) {
  const dialog = document.createElement('dialog');
  dialog.className = 'preparation-dialog';
  dialog.setAttribute('aria-label', 'Collection tools');
  document.body.append(dialog);
  let trackIds = [];
  let pending = null;

  const option = (id, label, selected = false) =>
    `<option value="${escape(id)}" ${selected ? 'selected' : ''}>${escape(label)}</option>`;
  const categoryOptions = chosen => data().categories.map(category => option(category.id, category.name, category.id === chosen)).join('');
  const states = () => data().tracks;

  function render() {
    const single = trackIds.length === 1 ? states()[trackIds[0]] : null;
    dialog.innerHTML = `
      <div class="dialog-head"><h2>Collection tools</h2><button type="button" class="button ghost" data-collection-close>Close</button></div>
      <p data-collection-status role="status" hidden></p>
      ${trackIds.length ? `<details open>
        <summary>Classify ${trackIds.length} ${trackIds.length === 1 ? 'recording' : 'recordings'}</summary>
        <form data-collection-form="classify" class="form-grid">
          <label>Primary classification<select name="primary">${option('', 'Unclassified')}${categoryOptions(single?.primary)}</select></label>
          <label>Lock<select name="locked">${option('', 'Keep current lock')}${option('true', 'Lock')}${option('false', 'Unlock')}</select></label>
          <label class="span-two">Additional classifications<select name="secondary" multiple size="5">${data().categories.map(category =>
            option(category.id, category.name, single?.secondary?.includes(category.id))).join('')}</select></label>
          <label class="span-two"><input type="checkbox" name="preserve_secondary" ${single ? '' : 'checked'}> Keep current additional classifications</label>
          <label class="span-two"><input type="checkbox" name="override_locked"> Allow changes to locked records</label>
          <button type="submit" class="button">Preview changes</button>
        </form>
      </details>` : ''}
      <details><summary>Custom classification</summary><form class="form-grid" data-collection-form="category">
        <label>Name<input name="name" maxlength="120" required></label><button type="submit" class="button">Create classification</button>
      </form></details>
      <details><summary>Smart playlist</summary><form class="form-grid" data-collection-form="playlist">
        <label>Name<input name="name" maxlength="120" required></label>
        <label>Classification<select name="category">${option('', 'Any')}${categoryOptions()}</select></label>
        <label>Minimum BPM<input type="number" name="bpm_min" min="1" max="350" step="any"></label>
        <label>Maximum BPM<input type="number" name="bpm_max" min="1" max="350" step="any"></label>
        <label>Minimum energy<input type="number" name="energy_min" min="1" max="10" step="any"></label>
        <label>Search<input name="search" maxlength="300"></label>
        <label class="span-two"><input type="checkbox" name="include"> Include chosen recordings manually</label>
        <button type="submit" class="button">Preview playlist</button>
      </form></details>
      <details><summary>Metadata CSV</summary><div class="compact-actions">
        <button type="button" class="button" data-collection-download ${trackIds.length ? '' : 'disabled'}>Export chosen recordings</button>
        <form data-collection-form="csv" class="form-grid">
          <label>Choose a CSV file <input type="file" name="file" accept=".csv,text/csv" required></label>
          <button type="submit" class="button">Preview import</button>
        </form>
      </div></details>
      <div data-collection-preview aria-live="polite"></div>`;
  }

  function message(value, error = false) {
    const node = dialog.querySelector('[data-collection-status]');
    node.hidden = !value;
    node.textContent = value;
    node.classList.toggle('error-text', error);
  }

  function previewText(copy, label) {
    dialog.querySelector('[data-collection-preview]').innerHTML = `
      <div class="dialog-actions"><p>${escape(copy)}</p><button class="button primary" type="button" data-collection-apply>${escape(label)}</button></div>`;
  }

  function currentChanges(facets) {
    return facets.map(entry => ({ ...entry, revision: (states()[entry.track_id]?.revision ?? 0) }));
  }

  function stateChanges(values) {
    return values.map(({ track_id, primary, secondary, locked }) => ({ track_id, primary, secondary, locked }));
  }

  function facet(record, track_id) {
    return { track_id, primary: record?.primary ?? null, secondary: record?.secondary ?? [], locked: record?.locked ?? false };
  }

  async function classify(fields) {
    const override = fields.has('override_locked');
    const changes = trackIds.filter(id => !states()[id]?.locked || override).map(id => {
      const old = states()[id];
      const primary = fields.get('primary') || null;
      const secondary = fields.has('preserve_secondary') ? old?.secondary ?? [] : fields.getAll('secondary');
      return { track_id: id, primary, secondary: secondary.filter(value => value !== primary),
        ...(fields.get('locked') ? { locked: fields.get('locked') === 'true' } : {}) };
    });
    if (!changes.length) throw new Error('Choose at least one unlocked recording or allow edits to locked records.');
    const preview = await api('/classifications/tracks/preview', {
      method: 'POST', body: { changes: currentChanges(changes), override_locked: override },
    });
    if (!preview.affected) { message('The chosen values already match these recordings.'); return; }
    const before = preview.changes.map(item => facet(item.before, item.track_id));
    const after = preview.changes.map(item => facet(item.after, item.track_id));
    const revisions = new Map(preview.changes.map(item => [item.track_id, item.before.revision]));
    pending = async () => {
      const apply = async values => {
        const result = await api('/classifications/tracks', {
          method: 'PUT', body: { changes: stateChanges(values).map(item => ({ ...item, revision: revisions.get(item.track_id) })), override_locked: true },
        });
        for (const [id, row] of Object.entries(result.tracks)) revisions.set(id, row.revision);
        await reload();
      };
      await apply(after);
      recordHistory('classification edit', () => apply(before), () => apply(after));
      message(`Updated ${preview.affected} recordings.`);
    };
    const skipped = trackIds.length - changes.length;
    previewText(`${preview.affected} changed${skipped ? ` · ${skipped} locked and skipped` : ''}`, 'Apply classifications');
  }

  async function playlist(fields) {
    const filters = {};
    if (fields.get('category')) filters.classification_ids = [fields.get('category')];
    for (const key of ['bpm_min', 'bpm_max', 'energy_min']) {
      if (fields.get(key)) filters[key] = Number(fields.get(key));
    }
    if (fields.get('search')?.trim()) filters.search = fields.get('search').trim();
    const body = { name: fields.get('name'), filters, manual_track_ids: fields.has('include') ? trackIds : [] };
    const result = await api('/classifications/playlists/preview', { method: 'POST', body });
    pending = async () => {
      await api('/classifications/playlists', { method: 'POST', body });
      await reload();
      message('Saved playlist.');
    };
    previewText(`${result.track_ids.length} matching recordings`, 'Save playlist');
  }

  async function previewCsv(fields) {
    const result = await api('/library/metadata/preview', { method: 'POST', body: fields });
    if (!result.affected) { message('The CSV matches the current collection metadata.'); return; }
    pending = async () => {
      fields.append('revision', result.revision);
      await api('/library/metadata/apply', { method: 'POST', body: fields });
      await reloadTracks();
      message(`Updated metadata for ${result.affected} recordings.`);
    };
    previewText(`${result.affected} recordings will have metadata changes.`, 'Apply metadata');
  }

  async function downloadCsv() {
    const response = await fetch('/api/library/metadata/export', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ track_ids: trackIds }),
    });
    if (!response.ok) throw new Error('The chosen recordings could not be exported.');
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement('a');
    link.href = url;
    link.download = 'DJAI-collection.csv';
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30_000);
  }

  dialog.addEventListener('input', () => {
    pending = null;
    dialog.querySelector('[data-collection-preview]').replaceChildren();
  });
  dialog.addEventListener('submit', async event => {
    event.preventDefault();
    const form = event.target;
    if (!form.dataset.collectionForm || !form.reportValidity()) return;
    const fields = new FormData(form);
    const submit = form.querySelector('button[type="submit"]');
    if (submit.disabled) return;
    submit.disabled = true;
    pending = null;
    dialog.querySelector('[data-collection-preview]').replaceChildren();
    message('');
    try {
      switch (form.dataset.collectionForm) {
        case 'classify': await classify(fields); break;
        case 'playlist': await playlist(fields); break;
        case 'csv': await previewCsv(fields); break;
        case 'category':
          await api('/classifications/categories', { method: 'POST', body: { name: fields.get('name') } });
          await reload();
          render();
          message('Created classification.');
          break;
      }
    } catch (error) {
      message(error.message, true);
    } finally {
      submit.disabled = false;
    }
  });
  dialog.addEventListener('click', async event => {
    if (event.target.closest('[data-collection-close]')) dialog.close();
    if (event.target.closest('[data-collection-download]')) {
      try { await downloadCsv(); } catch (error) { message(error.message, true); }
    }
    if (!event.target.closest('[data-collection-apply]') || !pending) return;
    const apply = pending;
    pending = null;
    dialog.querySelector('[data-collection-preview]').replaceChildren();
    try {
      await apply();
    } catch (error) {
      message(error.message, true);
    }
  });

  return {
    open(ids) {
      trackIds = ids;
      pending = null;
      render();
      if (!dialog.open) dialog.showModal();
    },
  };
}
