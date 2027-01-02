"""Dry trial: the game and the real clip bank together, with no room and no rtmp.

Run it before a game goes near the live. It answers one question - does the voice pick
the right line at the right moment, and does it keep to one a minute - without opening
a room or touching the broadcast.

    python3 stream/trial_game.py
"""
import os, sys, random, time
os.environ["SDL_VIDEODRIVER"] = "dummy"; os.environ["SDL_AUDIODRIVER"] = "dummy"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pygame; pygame.init(); pygame.display.set_mode((1080, 1920))
import live_run
from live_run import Bank, GAME_CLIP, GAME_CLIP_GAP, GAME_CLIP_HOLD, GAME_GIFTS
from games.starfighter import Starfighter

W, H = 1080, 1640
bank = Bank(); bank.refresh()
print("bank game clips:", {k: len(bank.clips.get(k, [])) for k in ("gp","gs","gn","lv","dv","rc","su")})

g = Starfighter(W, H, random.Random(9))
last = -999.0; t = 0.0; played = []; events = []; pending = None
# a gift at 20s, 25s, 30s; a real viewer the whole time
gift_at = {20: 1, 25: 2, 30: 3}
for i in range(30 * 120):
    if int(t) in gift_at and abs(t - int(t)) < 1/30.0:
        g.pick_action(gift_at[int(t)])
    for ev in g.update(1/30.0):
        events.append(ev)
        cat = GAME_CLIP.get(ev)
        if cat:
            if t - last < GAME_CLIP_GAP:
                if ev in GAME_GIFTS:
                    pending = (cat, ev, t)
            else:
                c = bank.pick(cat, t)
                if c:
                    last = t
                    played.append((round(t, 1), ev, cat, c[0]))
                    bank.recent[c[0]] = t
    if pending is not None and t - last >= GAME_CLIP_GAP and t - pending[2] <= 60.0:
        c = bank.pick(pending[0], t)
        if c:
            last = t; played.append((round(t, 1), pending[1], pending[0], c[0])); bank.recent[c[0]] = t
            pending = None
    t += 1/30.0
print("events:", {k: events.count(k) for k in set(events)})
print("clips that would play:", played)
print("total played in 120s:", len(played))
