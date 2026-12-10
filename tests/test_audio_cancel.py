import sys
from threading import Event, Timer
from time import monotonic

import pytest
from backend.audio import AudioCancelled, _run_audio_tool


def test_audio_subprocess_cancels_promptly_without_waiting_for_track_timeout():
    cancel = Event()
    timer = Timer(0.2, cancel.set)
    started = monotonic()
    timer.start()
    try:
        with pytest.raises(AudioCancelled):
            _run_audio_tool([sys.executable, '-c', 'import time; time.sleep(30)'], 90, cancel)
    finally:
        timer.cancel()
    assert monotonic() - started < 3


def test_captured_audio_bytes_survive_multiple_poll_intervals():
    output = _run_audio_tool([sys.executable, '-c', 'import sys,time; sys.stdout.buffer.write(b"a"*100000); sys.stdout.flush(); time.sleep(.2); sys.stdout.buffer.write(b"b")'], 3)
    assert output == b'a'*100000 + b'b'
