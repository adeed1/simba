"""Voice engines, falling back to Piper, and playing."""
import io, json, threading, wave
from http.server import BaseHTTPRequestHandler, HTTPServer
import numpy as np
import pytest
from PySide6.QtMultimedia import QAudioFormat
from PySide6.QtWidgets import QApplication
from simba.voice import engines, speaker as speaker_module
from simba.voice.engines import elevenlabs, other, piper, windows
from simba.voice.speaker import Speaker, for_device


@pytest.fixture
def service():
    """A pretend web service that remembers what it was asked."""
    seen, reply = [], {}
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self): self.answer(None)
        def do_POST(self): self.answer(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        def answer(self, body):
            seen.append((self.path, dict(self.headers), body))
            code, data = next(v for k, v in reply.items() if k in self.path)
            self.send_response(code); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
        def log_message(self, *_): pass
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v1", seen, reply
    server.shutdown()


def wav(rate=22050, channels=2):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(channels); w.setsampwidth(2); w.setframerate(rate); w.writeframes(np.full(rate * channels, 8000, np.int16).tobytes())
    return out.getvalue()


def test_all_engines_are_found():
    assert set(engines.load()) == {"piper", "windows", "elevenlabs", "other"}


def test_elevenlabs_request(service, monkeypatch):
    base, seen, reply = service
    monkeypatch.setattr(elevenlabs, "BASE", base)
    reply["/voices"] = (200, json.dumps({"voices": [{"voice_id": "a1", "name": "George", "category": "premade"},
                                                    {"voice_id": "b2", "name": "Amar", "category": "cloned"}]}).encode())
    reply["/text-to-speech"] = (200, np.full(24000, 5000, np.int16).tobytes())
    options = {"key": "secret"}
    assert elevenlabs.voices(options) == [("b2", "Amar (yours)"), ("a1", "George")]
    rate, audio = elevenlabs.speak("Hello", "b2", 1.6, 1.0, options)
    path, headers, body = seen[-1]
    assert rate == 24000 and len(audio) == 24000 and path == "/v1/text-to-speech/b2?output_format=pcm_24000"
    assert {k.lower(): v for k, v in headers.items()}["xi-api-key"] == "secret" and body["model_id"] == "eleven_flash_v2_5" and body["voice_settings"] == {"speed": 1.2}
    with pytest.raises(RuntimeError, match="key first"):
        elevenlabs.speak("Hi", "b2", 1, 1, {})


def test_other_service(service):
    base, seen, reply = service
    reply["/audio/speech"] = (200, wav())
    rate, audio = other.speak("Hello", "", 1.1, 1, {"url": base + "/", "key": "k", "model": "m", "voice": "anna"})
    assert rate == 22050 and len(audio) == 22050 and seen[-1][1]["Authorization"] == "Bearer k"
    assert seen[-1][2] == {"model": "m", "voice": "anna", "input": "Hello", "speed": 1.1, "response_format": "wav"}
    reply["/audio/speech"] = (200, b"not sound")
    with pytest.raises(RuntimeError, match="WAV"):
        other.speak("Hello", "", 1, 1, {"url": base})


def test_failure_falls_back_to_piper_and_common_lines_are_kept(service, monkeypatch, tmp_path):
    QApplication.instance() or QApplication([])
    base, seen, reply = service
    monkeypatch.setattr(elevenlabs, "BASE", base); monkeypatch.setattr(speaker_module, "CACHE", tmp_path / "c")
    monkeypatch.setattr(piper, "speak", lambda *a: (22050, np.ones(10, np.float32)))
    s, problems = Speaker(), []
    s.failed.connect(problems.append)
    s.engine, s.name, s.options = "elevenlabs", "v", {"key": "k"}
    reply["/text-to-speech"] = (401, b"bad key")
    assert len(s.make("Hello")[1]) == 10 and "ElevenLabs: error 401" in problems[0]
    reply["/text-to-speech"] = (200, np.full(2400, 900, np.int16).tobytes())
    count = len(seen)
    s.make("Welcome back", keep=True); again = s.make("Welcome back", keep=True)
    assert len(seen) == count + 1 and again[0] == 24000 and len(again[1]) == 2400
    s.make("private words"); s.make("private words")
    assert len(seen) == count + 3 and len(list((tmp_path / "c").iterdir())) == 1


def test_sound_is_shaped_for_the_speaker():
    form = QAudioFormat(); form.setSampleRate(48000); form.setChannelCount(2); form.setSampleFormat(QAudioFormat.Float)
    out = np.frombuffer(for_device(np.full(24000, .5, np.float32), 24000, form), np.float32)
    assert len(out) == 96000 and abs(out - .5).max() < 1e-6
    form.setSampleFormat(QAudioFormat.Int16); form.setChannelCount(1)
    assert np.frombuffer(for_device(np.array([2.0, -2.0]), 48000, form), np.int16).tolist() == [32767, -32767]


def test_windows_speed_scale():
    assert [windows.rate(x) for x in (.5, .8, 1, 1.5, 2, 5)] == [-10, -4, 0, 5, 10, 10]
