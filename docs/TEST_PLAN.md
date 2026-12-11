# Validation plan

Run from the repo root.

```bash
DJAI_DATA_DIR=/path/to/isolated-data python -m pytest -q
for path in frontend/*.js; do node --input-type=module --check < "$path" || exit; done
python -m compileall -q backend desktop scripts
git diff --check
```

Capture data with `python scripts/library-integrity.py capture DATABASE OUTPUT.json` and compare manifests with `python scripts/library-integrity.py compare BEFORE.json AFTER.json`. The files contain library details and belong in private evidence. Run against the same original library and an isolated restore before and after migration. Separate actual media validation from fixture cases.

Synthetic WAV fixtures cover source cue alignment within 10 ms, gain within 0.5 dB, sample counts, silence and source hashes. Check tempo and pitch separately with pulse and tone fixtures. Measure DSP rather than comparing against a duplicate implementation. Use Chromium at 1280 px for graph, editor and transfer interactions. Keep native audio playback, Apple Silicon processing, actual-library judgments and Rekordbox import in their respective native verification gates.
