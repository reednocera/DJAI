export function createHistory({ update, notify }) {
  const undo = [];
  const redo = [];
  let pending = false;

  function record(label, revert, apply) {
    undo.push({ label, revert, apply });
    redo.length = 0;
    update();
  }

  async function change(direction) {
    const from = direction === 'undo' ? undo : redo;
    const to = direction === 'undo' ? redo : undo;
    const edit = from.at(-1);
    if (!edit || pending) return;
    pending = true;
    update();
    try {
      await (direction === 'undo' ? edit.revert() : edit.apply());
      from.pop();
      to.push(edit);
      notify(direction === 'undo' ? `Undid ${edit.label}.` : `Redid ${edit.label}.`);
    } catch (error) {
      notify(error.message, true);
    } finally {
      pending = false;
      update();
    }
  }

  return {
    record, change,
    get pending() { return pending; },
    next: direction => (direction === 'undo' ? undo : redo).at(-1)?.label,
  };
}
