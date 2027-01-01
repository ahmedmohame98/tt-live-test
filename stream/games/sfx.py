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
    # the runner: very light, so they sit under the voice and never nag
    _cache["hop"] = _tone(300, 0.055, "tri", 0.11, decay=6.0)
    _cache["tick"] = _tone(900, 0.028, "sine", 0.075, decay=9.0)
    _cache["lvl"] = _seq([523, 659, 784], 0.07, "sine", 0.13)


def get(name):
    if not _cache:
        _build()
    return _cache.get(name)


def names():
    if not _cache:
        _build()
    return sorted(_cache)


class Bed:
    """Continuous low hum that plays under the game sounds, so a viewer never reads the
    stream as dead air between beeps. Very low: about -30 dBFS RMS."""

    F = (55.0, 82.5, 110.0, 165.0)
    A = (0.55, 0.30, 0.16, 0.07)

    def __init__(self, level_db=-30.0, sr=SR):
        self.sr = sr
        self.t = 0.0
        self.lp = 0.0
        self.rng = np.random.RandomState(7)
        # measured once so the level is exact whatever the mix of partials
        probe = self._gen(np.arange(int(sr * 4.0)) / sr, 0.0)
        rms = float(np.sqrt(np.mean(probe.astype(np.float64) ** 2))) or 1.0
        self.gain = (10.0 ** (level_db / 20.0)) / rms

    def _gen(self, t, t0):
        out = np.zeros(len(t), dtype=np.float32)
        for f, a in zip(self.F, self.A):
            wob = 0.80 + 0.20 * np.sin(2 * np.pi * 0.06 * (t0 + t) + f)
            out += (a * wob * np.sin(2 * np.pi * f * (t0 + t))).astype(np.float32)
        # soft filtered noise floor, very quiet
        n = self.rng.randn(len(t)).astype(np.float32)
        y = np.empty(len(t), np.float32)
        acc = self.lp
        for i in range(len(t)):
            acc += 0.02 * (n[i] - acc)
            y[i] = acc
        self.lp = acc
        out += 0.9 * y
        return out

    def read(self, n):
        t = np.arange(n) / self.sr
        out = self._gen(t, self.t) * self.gain
        start = self.t
        self.t += n / self.sr
        # 0.3 s fade-in at the very start so the bed does not begin with a click
        if start < 0.3:
            k = min(n, max(0, int(round((0.3 - start) * self.sr))))
            if k > 0:
                out[:k] *= np.linspace(0.0, 1.0, k, dtype=np.float32)
        return out.astype(np.float32)
