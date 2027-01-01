"""Procedural sound effects - no asset files, generated once at startup."""
import numpy as np

SR = 44100
_cache = {}


def _tone(freq, dur, kind="sine", vol=0.30, decay=3.5):
    n = int(dur * SR)
    t = np.arange(n) / SR
    if kind == "square":
        w = np.sign(np.sin(2 * np.pi * freq * t))
    elif kind == "saw":
        w = 2 * ((freq * t) % 1.0) - 1.0
    elif kind == "tri":
        w = 2 * np.abs(2 * ((freq * t) % 1.0) - 1.0) - 1.0
    else:
        w = np.sin(2 * np.pi * freq * t)
    env = np.exp(-decay * t / dur)
    a = max(1, int(0.004 * SR))
    env[:a] *= np.linspace(0.0, 1.0, a)
    return (w * env * vol).astype(np.float32)


def _noise(dur, vol=0.22, cut=0.15, decay=7.0):
    n = int(dur * SR)
    x = np.random.RandomState(11).randn(n).astype(np.float32)
    y = np.empty(n, np.float32)
    acc = 0.0
    for i in range(n):
        acc += cut * (x[i] - acc)
        y[i] = acc
    env = np.exp(-decay * np.arange(n) / n)
    return (y * env * vol).astype(np.float32)


def _seq(freqs, each, kind="tri", vol=0.30):
    return np.concatenate([_tone(f, each, kind, vol, decay=2.0) for f in freqs])


def _build():
    _cache["move"] = _tone(196, 0.045, "square", 0.10, decay=6)
    _cache["rotate"] = _tone(330, 0.055, "square", 0.11, decay=6)
    _cache["lock"] = np.concatenate([_noise(0.07, 0.20, 0.10), _tone(98, 0.09, "sine", 0.26, decay=5)])
    _cache["clear"] = _seq([523, 659, 784], 0.055, "tri", 0.30)
    _cache["tetris"] = _seq([523, 659, 784, 1047, 1319], 0.06, "tri", 0.32)
    _cache["level"] = _seq([659, 784, 988, 1319], 0.075, "sine", 0.30)
    _cache["over"] = _seq([440, 349, 262, 196], 0.13, "saw", 0.26)
    _cache["eat"] = _seq([784, 1047], 0.05, "tri", 0.30)
    _cache["shoot"] = _tone(880, 0.05, "square", 0.14, decay=9)
    _cache["boom"] = _noise(0.16, 0.28, 0.22, 5.0)
    _cache["step"] = _tone(150, 0.03, "square", 0.07, decay=8)


def get(name):
    if not _cache:
        _build()
    return _cache.get(name)


def names():
    if not _cache:
        _build()
    return sorted(_cache)
