"""Sound conversion, and that the wake model loads and stays quiet for noise."""
import numpy as np
from simba.config import MODELS
from simba.voice.audio import Resampler
from simba.voice.training import refit
from simba.voice.vad import Detector
from simba.voice.wake import HeySimba


def test_resampling_keeps_every_sample_and_blocks_high_sounds():
    wave = np.sin(2 * np.pi * 440 * np.arange(48000) / 48000)
    convert = Resampler(48000)
    out = np.concatenate([convert(wave[i:i + 3333]) for i in range(0, 48000, 3333)])
    assert len(out) == 16000
    expected = np.sin(2 * np.pi * 440 * (np.arange(16000) * 3 - 48) / 48000)
    assert np.abs(out[200:-5] - np.interp(np.arange(200, 15995), np.arange(16000), expected)).max() < .08
    high = Resampler(48000)(np.sin(2 * np.pi * 11000 * np.arange(48000) / 48000))
    assert np.abs(high[500:]).max() < .01
    assert abs(len(Resampler(44100)(np.zeros(44100))) - 16000) <= 1 and len(Resampler(16000)(np.zeros(7))) == 7


def test_wake_ignores_noise_and_silence():
    engine, rng = HeySimba(["hey simba"], .5), np.random.default_rng(0)
    for sound in (np.zeros(16000 * 4), rng.normal(0, .05, 16000 * 8), np.sin(np.arange(16000 * 4) * .1) * .3):
        assert not any(engine.feed(sound[i:i + 1280].astype(np.float32)) for i in range(0, len(sound), 1280))


def test_extra_phrases_and_detectors_load():
    assert HeySimba(["hey simba", "hey leo"], .5).extra
    for kind in ("silero", "ten", "webrtc"):
        assert Detector(kind).feed(np.zeros(4096, np.float32)) is False
    assert (MODELS / "wake" / "background.npz").exists()


def test_refit_stays_close_without_evidence():
    weights, bias = np.ones((4, 1), np.float32), np.zeros(1, np.float32)
    hidden = np.random.default_rng(0).normal(0, 1, (50, 4))
    labels = (hidden.sum(1) > 0).astype(float)
    new, _ = refit(hidden, labels, np.ones(50), weights, bias)
    assert np.abs(new - weights).max() < 1.5
