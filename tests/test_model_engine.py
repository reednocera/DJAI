from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
from shlex import quote
import sys
from textwrap import dedent
from threading import Event
from time import monotonic, sleep

import pytest

from backend.model_engine import ModelEngine, ModelEngineCancelled, ModelEngineError
from tests.audio_factory import make_wav


def install_fake_models(data_dir, *, timeout_seconds=10, cpu_only=False):
    data_dir.mkdir(parents=True, exist_ok=True)
    models_dir = data_dir / "weights"
    models_dir.mkdir()
    for name in ("musicfm-f16.gguf", "muq-f16.gguf", "songformer-f32.gguf", "edmformer-f32.gguf"):
        (models_dir / name).write_bytes(b"test weights")
    executable = data_dir / "fake-songformer"
    fake_cli = data_dir / "fake-songformer.py"
    fake_cli.write_text(
        dedent('''\
            import argparse
            import json
            import os
            from pathlib import Path
            import time
            import wave

            parser = argparse.ArgumentParser()
            parser.add_argument("-m", type=Path, required=True)
            parser.add_argument("-V", choices=("songformer", "edmformer"), required=True)
            parser.add_argument("-o", type=Path, required=True)
            parser.add_argument("-q", action="store_true")
            parser.add_argument("-c", action="store_true")
            parser.add_argument("audio", type=Path)
            args = parser.parse_args()
            with (args.m / "calls.jsonl").open("a") as log:
                log.write(json.dumps({
                    "mode": args.V, "audio": args.audio.name, "cpu_only": args.c,
                    "pid": os.getpid(), "scratch": str(args.o.parent),
                }) + "\\n")
            with wave.open(str(args.audio), "rb") as audio:
                duration = audio.getnframes() / audio.getframerate()
            behavior_file = args.m / "behavior.json"
            behavior = json.loads(behavior_file.read_text()) if behavior_file.exists() else {}
            if behavior.get("wait_for_release"):
                while not (args.m / "release").exists():
                    time.sleep(0.025)
            time.sleep(behavior.get("seconds", 0))
            midpoint, label = (duration / 2, "chorus") if args.V == "songformer" else (duration / 3, "drop")
            sections = [
                {"start": 0, "end": midpoint, "label": "intro"},
                {"start": midpoint, "end": duration, "label": label},
            ]
            raw = behavior.get("output", json.dumps(sections))
            Path(str(args.o) + ".json").write_text(raw)
        '''),
        encoding="utf-8",
    )
    executable.write_text(f'#!/bin/sh\nexec {quote(sys.executable)} {quote(str(fake_cli))} "$@"\n', encoding="utf-8")
    executable.chmod(0o755)
    (data_dir / "local-models.json").write_text(json.dumps({
        "executable": executable.name,
        "models_dir": models_dir.name,
        "timeout_seconds": timeout_seconds,
        "cpu_only": cpu_only,
    }))
    return models_dir


@pytest.fixture
def local_models(tmp_path):
    data_dir = tmp_path / "app data"
    models_dir = install_fake_models(data_dir)
    wav = tmp_path / "local track.wav"
    wav.write_bytes(make_wav(duration=6))
    return ModelEngine(data_dir), models_dir, wav


def test_engine_runs_explicit_distinct_variants(local_models):
    engine, models_dir, wav = local_models
    song = engine.analyze(wav, "songformer", duration=6)
    edm = engine.analyze(wav, "edmformer", duration=6)

    assert song["segments"] == [
        {"start": 0, "end": 3, "label": "intro"},
        {"start": 3, "end": 6, "label": "chorus"},
    ]
    assert edm["segments"] == [
        {"start": 0, "end": 2, "label": "intro"},
        {"start": 2, "end": 6, "label": "drop"},
    ]
    assert song["engine_identity"] == engine.identity("songformer")
    assert edm["engine_identity"] == engine.identity("edmformer")
    assert song["engine_identity"] != edm["engine_identity"]
    calls = [json.loads(line) for line in (models_dir / "calls.jsonl").read_text().splitlines()]
    assert [call["mode"] for call in calls] == ["songformer", "edmformer"]


def test_missing_weights_disable_only_the_affected_mode(local_models):
    engine, models_dir, wav = local_models
    (models_dir / "edmformer-f32.gguf").unlink()

    statuses = engine.status()
    assert statuses["songformer"]["available"]
    assert not statuses["edmformer"]["available"]
    assert engine.identity("edmformer") is None
    with pytest.raises(ModelEngineError):
        engine.analyze(wav, "edmformer", duration=6)
    assert not (models_dir / "calls.jsonl").exists()


@pytest.mark.parametrize("output", [
    "broken JSON",
    '[{"start":0,"end":NaN,"label":"intro"}]',
    '[{"start":-3,"end":6,"label":"intro"}]',
    '[{"start":0,"end":2,"label":"intro"},{"start":3,"end":6,"label":"chorus"}]',
    '[{"start":0,"end":7,"label":"intro"}]',
    '[{"start":0,"end":6,"label":"drop"}]',
])
def test_engine_rejects_invalid_model_timelines(local_models, output):
    engine, models_dir, wav = local_models
    (models_dir / "behavior.json").write_text(json.dumps({"output": output}))

    with pytest.raises(ModelEngineError):
        engine.analyze(wav, "songformer", duration=6)


def test_engine_rejects_a_truncated_long_track(local_models):
    engine, models_dir, wav = local_models
    wav.write_bytes(make_wav(duration=360, sample_rate=1000))
    sections = [{"start": 0, "end": 280, "label": "intro"}]
    (models_dir / "behavior.json").write_text(json.dumps({"output": json.dumps(sections)}))

    with pytest.raises(ModelEngineError, match="duration"):
        engine.analyze(wav, "songformer", duration=360)


def test_engine_passes_the_cpu_option_to_the_cli(tmp_path):
    data_dir = tmp_path / "app data"
    models_dir = install_fake_models(data_dir, cpu_only=True)
    wav = tmp_path / "source.wav"
    wav.write_bytes(make_wav(duration=2))

    ModelEngine(data_dir).analyze(wav, "songformer", duration=2)

    call = json.loads((models_dir / "calls.jsonl").read_text())
    assert call["cpu_only"] is True


def test_engine_reports_subprocess_timeout(tmp_path):
    data_dir = tmp_path / "app data"
    models_dir = install_fake_models(data_dir, timeout_seconds=1)
    (models_dir / "behavior.json").write_text(json.dumps({"seconds": 15}))
    wav = tmp_path / "source.wav"
    wav.write_bytes(make_wav(duration=2))

    with pytest.raises(ModelEngineError, match="(?i)timed out|timeout"):
        ModelEngine(data_dir).analyze(wav, "songformer", duration=2)


def test_engine_cancellation_reaps_the_process_and_removes_scratch(local_models):
    engine, models_dir, wav = local_models
    (models_dir / "behavior.json").write_text(json.dumps({"seconds": 15}))
    log = models_dir / "calls.jsonl"
    cancellation = Event()

    with ThreadPoolExecutor(max_workers=1) as executor:
        run = executor.submit(engine.analyze, wav, "songformer", duration=6, cancel=cancellation)
        try:
            deadline = monotonic() + 5
            while monotonic() < deadline and (not log.exists() or not log.stat().st_size):
                sleep(0.025)
            call = json.loads(log.read_text())
            assert Path(call["scratch"]).is_dir()
        finally:
            cancellation.set()
        with pytest.raises(ModelEngineCancelled):
            run.result(timeout=5)

    assert not Path(call["scratch"]).exists()
    with pytest.raises(ProcessLookupError):
        os.kill(call["pid"], 0)
