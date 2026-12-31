#!/usr/bin/env python3
"""Decode every clip once and cache the PCM, and warm pygame/fonts, so the
stream process can start in a couple of seconds after the room is created."""
import os, sys, time, json
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
t0 = time.time()

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import live_run as L   # loads pygame, fonts, the clip bank, the scene

bank = L.Bank()
pcm = {cid for cat in bank.clips.values() for cid, _ in cat}
sc = L.Scene()
sc.frame(0.0)
try:
    sc.frame(1.0)
except Exception:
    pass
n = sum(len(v) for v in bank.clips.values())
print("prewarm ok: %d clip entries, %d files decoded in %.1fs" % (n, len(pcm), time.time() - t0), flush=True)
