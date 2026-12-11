export function createDraftDialog({ api, escape }) {
  const dialog = document.createElement('dialog');
  dialog.className = 'preparation-dialog';
  dialog.setAttribute('aria-label', 'Draft from cue evidence');
  dialog.innerHTML = `<form>
    <div class="dialog-head"><h2>Draft from cues</h2><button class="button ghost" type="button" data-draft-close>Close</button></div>
    <p data-draft-pair></p>
    <div class="form-grid">
      <label>Outgoing cue (source seconds)<input type="number" name="source_cue" min=".001" step="any" placeholder="Use a saved exit cue"></label>
      <label>Incoming cue (source seconds)<input type="number" name="target_cue" min="0" step="any" placeholder="Use a saved entry cue"></label>
      <label class="span-two">Saved outgoing phrase marker<input name="phrase" maxlength="240" placeholder="Optional marker name"></label>
      <label>Method<select name="method"><option value="hard_cut">Hard cut</option><option value="blend">Blend</option><option value="echo_out">Echo out</option></select></label>
      <div></div>
      <label>Ending BPM<input type="number" name="target_bpm" min="20" max="350" step="any" placeholder="Optional ramp"></label>
      <label>Ramp bars<input type="number" name="ramp_bars" min="1" max="32" step="1" placeholder="Optional ramp"></label>
    </div>
    <div data-draft-result aria-live="polite"></div>
    <div class="dialog-actions">
      <button type="button" class="button" data-draft-edit hidden>Open in automation editor</button>
      <button class="button primary" type="submit">Prepare draft</button>
    </div>
  </form>`;
  document.body.append(dialog);
  const form = dialog.querySelector('form');
  const output = dialog.querySelector('[data-draft-result]');
  const edit = dialog.querySelector('[data-draft-edit]');
  const submit = form.querySelector('[type="submit"]');
  let session;

  function clear() {
    output.replaceChildren();
    edit.hidden = true;
    if (session) session.draft = null;
  }

  form.addEventListener('input', clear);
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (submit.disabled || !session) return;
    clear();
    const current = session;
    submit.disabled = true;
    const data = new FormData(form);
    const body = { source_entry_id: current.edge.source_entry_id, target_entry_id: current.edge.target_entry_id,
      method: data.get('method'), phrase: data.get('phrase') };
    for (const field of ['source_cue', 'target_cue', 'target_bpm', 'ramp_bars']) {
      if (data.get(field) !== '') body[field] = Number(data.get(field));
    }
    try {
      const draft = await api(`/sets/${encodeURIComponent(current.setId)}/automation/draft`, { method: 'POST', body });
      if (session !== current || !dialog.open) return;
      current.draft = draft.recipe;
      output.innerHTML = `<ul>${[...draft.evidence, ...draft.warnings].map(item => `<li>${escape(item)}</li>`).join('')}</ul>`;
      edit.hidden = false;
      edit.focus();
    } catch (error) {
      if (session === current && dialog.open) output.innerHTML = `<p class="error-text">${escape(error.message)}</p>`;
    } finally {
      if (session === current) submit.disabled = false;
    }
  });
  edit.addEventListener('click', () => {
    if (!session?.draft) return;
    const { onDraft, draft } = session;
    dialog.close();
    onDraft(draft);
  });
  dialog.querySelector('[data-draft-close]').addEventListener('click', () => dialog.close());

  return {
    open(options) {
      session = options;
      form.reset();
      clear();
      submit.disabled = false;
      dialog.querySelector('[data-draft-pair]').textContent = `${options.source.title} → ${options.target.title}`;
      dialog.showModal();
    },
  };
}
