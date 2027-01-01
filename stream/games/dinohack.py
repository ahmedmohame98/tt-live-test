"""DINO HACK — the owner's own game, rebuilt in the stream engine.

The owner sent a small HTML game ("لعبه ديناصور مهكره") and said that is the look he
wants: a dark neon-red hacker skin over a simple canvas runner. This module keeps that
file's palette, proportions, hud, start screen and hack menu, and plays it on our own
pygame surface so it can run for hours in the job and take gifts as the arrow controls.

World units are the file's: a 760 wide canvas with the ground at 89.5% of the height.
Everything is scaled by self.k = W / 760, so the stream is the same picture, wider.
"""
import json
import math
import os
import random

import pygame

import live_scene as L

SKY_TOP = (135, 206, 235)
SKY_BOT = (224, 246, 255)
GROUND = (139, 115, 85)
GROUND_DETAIL = (160, 82, 45)
GROUND_LINE = (74, 55, 40)
CACTUS = (39, 174, 96)
BIRD = (127, 140, 141)
DINO = (44, 62, 80)
NEON = (231, 76, 60)
NEON_DARK = (192, 57, 43)
MENU_TOP = (26, 26, 46)
MENU_BOT = (22, 33, 62)
BLUE = (52, 152, 219)
PURPLE = (155, 89, 182)
GREEN = (39, 174, 96)
ORANGE = (230, 126, 34)
WHITE = (255, 255, 255)

ASSETS = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets"))

WORLD_W = 760.0
GROUND_RATIO = 680.0 / 760.0
BASE_SPEED = 5.0
MAX_SPEED = 8.2          # capped: the world is only 760 wide, faster and the
                         # runner cannot land between two obstacles
SPEED_FACTOR = 60.0

# id, arabic name, short latin tag for the icon box, arabic description
HACKS = [
    ("godMode", "وضع الخلود", "GOD", "مش بتموت"),
    ("infinityJump", "قفز لا نهائي", "JMP", "اقفز في الهوا"),
    ("slowMotion", "تصوير بطيء", "SLOW", "الوقت يبطأ"),
    ("invisibility", "اختفاء", "INV", "الديناصور يختفي"),
    ("xRay", "الأشعة السينية", "XRAY", "شوف العوائق"),
    ("speedNormal", "سرعة عادية", "5", "سرعة ٥"),
    ("speedFast", "سرعة سريعة", "8", "سرعة ٨"),
    ("speedInsane", "سرعة جنونية", "15", "سرعة ١٥"),
    ("speedReverse", "سرعة عكسية", "REV", "العوائق ترجع"),
    ("speedRandom", "سرعة عشوائية", "RND", "بتتغير كل ثانية"),
    ("scoreDouble", "ضعف النقاط", "2X", "كل عائق ٢٠"),
    ("scoreTriple", "ثلاث أضعاف", "3X", "كل عائق ٣٠"),
    ("scoreAutoAdd", "نقاط تلقائية", "AUTO", "النقاط تزيد لوحدها"),
    ("scoreMultiplier", "مضاعف النقاط", "5X", "مضاعف ٥"),
    ("scoreFreeze", "تجميد النقاط", "FRZ", "النقاط تثبت"),
    ("noObstacles", "لا عوائق", "NONE", "مفيش عوائق"),
    ("obstaclesSlow", "عوائق بطيئة", "OSLW", "العوائق بنص السرعة"),
    ("obstaclesSmall", "عوائق صغيرة", "OSML", "العوائق بنص الحجم"),
    ("obstaclesInvisible", "عوائق خفية", "OHID", "العوائق مستخبية"),
    ("obstaclesCollect", "جمع العوائق", "GEM", "العوائق بنقاط"),
    ("dinoBig", "ديناصور كبير", "BIG", "حجم كبير"),
    ("dinoSmall", "ديناصور صغير", "SML", "حجم صغير"),
    ("dinoFly", "طيران", "FLY", "يطير"),
    ("dinoGhost", "شبح", "GHST", "يمر من العوائق"),
    ("dinoRainbow", "قوس قزح", "RBW", "ألوان متغيرة"),
]
SPEED_KEYS = ("speedNormal", "speedFast", "speedInsane", "speedReverse", "speedRandom")
OBSTACLE_TYPES = [(48, 96), (61, 118), (70, 141), (93, 74), (93, 74)]
JUMP_V = 22.0
GRAVITY = 0.6
AIR_TIME = 2.0 * JUMP_V / GRAVITY / 60.0     # seconds from take-off to landing
LEVEL_OBSTACLES = 12     # cleared obstacles per level
MAX_LEVEL = 12
BEST_FILE = os.path.join(ASSETS, "..", "logs", "best_score.json")
BIRD_LOW = 3          # flies low: jump over it
BIRD_HIGH = 4         # flies at head height: duck under it


def _img(name):
    try:
        surf = pygame.image.load(os.path.join(ASSETS, name))
        try:
            return surf.convert_alpha()
        except Exception:
            return surf
    except Exception:
        return None


def _lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _gradient(w, h, top, bot):
    s = pygame.Surface((1, h))
    for y in range(h):
        s.set_at((0, y), _lerp(top, bot, y / max(1, h - 1)))
    return pygame.transform.scale(s, (w, h))


class DinoHack:
    name = "dinohack"
    title = "دينو هاك"

    def __init__(self, w, h, rng=None):
        self.W, self.H = w, h
        self.rng = rng or random.Random()
        self.reset()

    # ---------- setup ----------
    def resize(self, w, h):
        if (w, h) == (self.W, self.H):
            return
        self.W, self.H = w, h
        self._spr_cache = {}
        self._band_h = None
        self._layout()

    def _layout(self):
        self.k = self.W / WORLD_W
        self.img_dino = _img("dino.png")
        self.img_cactus = _img("cactus.png")
        self.img_cactus2 = _img("cactus2.png")
        self.img_bird = _img("bird.png")
        self.img_bird_l = pygame.transform.flip(self.img_bird, True, False) if self.img_bird else None
        self._bg = None
        try:
            bg = pygame.image.load(os.path.join(ASSETS, "bg.jpg"))
            far = pygame.image.load(os.path.join(ASSETS, "bg_far.jpg"))
            self._bg = pygame.transform.smoothscale(bg, (self.W, self.H))
            self._bg_far = pygame.transform.smoothscale(far, (self.W, self.H))
        except Exception:
            self._bg = None
        # a soft fade so the blurred far layer melts into the sharp one
        self._fade = pygame.Surface((1, self.H), pygame.SRCALPHA)
        for y in range(self.H):
            t = min(1.0, max(0.0, (y / max(1, self.H) - 0.42) / 0.33))
            self._fade.set_at((0, y), (255, 255, 255, int(255 * (1.0 - t))))
        self._fade = pygame.transform.scale(self._fade, (self.W, self.H))
        # lighting: darker at the top, clean in the middle
        self._light = pygame.Surface((1, self.H), pygame.SRCALPHA)
        for y in range(self.H):
            t = y / max(1, self.H - 1)
            a = int(120 * max(0.0, 1.0 - t / 0.55) ** 1.4)
            self._light.set_at((0, y), (6, 8, 16, a))
        self._light = pygame.transform.scale(self._light, (self.W, self.H))
        self.Hw = self.H / self.k
        self.groundY = int(self.Hw * GROUND_RATIO)
        self._sky = _gradient(self.W, self._px(self.groundY), SKY_TOP, SKY_BOT)
        f = lambda size, bold=False: pygame.font.Font(L.F_ARB if bold else L.F_AR, max(12, int(size * self.k)))
        fl = lambda size: pygame.font.Font(L.F_LAT, max(12, int(size * self.k)))
        self.f_title = fl(64)
        self.f_btn = f(34, True)
        self.f_hint = f(18)
        self.f_score = fl(26)
        self.f_score_big = fl(32)
        self.f_lat_small = fl(17)
        self.f_speed = fl(19)
        self.f_head = f(30, True)
        self.f_hack = f(26, True)
        self.f_desc = f(17)
        self.f_small = f(14)
        self.f_tag = fl(18)
        self.f_over = fl(56)
        # one pre-composited background: photo, blurred far layer, lighting and the
        # sand floor are all static, so the frame only has to blit them once
        gy = self._px(self.groundY)
        comp = pygame.Surface((self.W, self.H))
        if self._bg is not None:
            comp.blit(self._bg, (0, 0))
            far = self._bg_far.copy()
            far.blit(self._fade, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            comp.blit(far, (0, 0))
        else:
            comp.blit(self._sky, (0, 0))
        comp.blit(self._light, (0, 0))
        bh = max(4, self.H - gy)
        band = pygame.Surface((1, bh))
        for y in range(bh):
            t = y / max(1, bh - 1)
            band.set_at((0, y), _lerp((208, 172, 120), (146, 110, 70), t ** 0.7))
        comp.blit(pygame.transform.scale(band, (self.W, bh)), (0, gy))
        self._bg_comp = comp

    def reset(self):
        self.k = self.W / WORLD_W
        self.Hw = self.H / self.k
        self.groundY = int(self.Hw * GROUND_RATIO)
        self._sky = _gradient(self.W, self._px(self.groundY), SKY_TOP, SKY_BOT)
        self.hacks = {h[0]: False for h in HACKS}
        self.index = 0
        self.state = "run"             # run | menu | over (no start screen)
        self.t = 0.0
        self.start_t = 0.0
        self.speed = BASE_SPEED
        self.score = 0
        self.passed = 0
        self._last_level = 1
        self.pulse = 0.0
        self.level_fx = 0.0
        self.last_tick = 0.0
        self.best = self._load_best()
        self.obstacles = []
        self.dino = {"x": 150.0, "y": self.groundY - 190, "w": 110.0, "h": 190.0,
                     "vy": 0.0, "grounded": True}
        self.over_t = 0.0
        self.menu_t = 0.0
        self.control_t = 0.0
        self.chaos_t = 0.0
        self.ducking = False
        self.duck_t = 0.0
        self.flash = 0.0
        self.events = []
        self.menu_auto_t = 0.0
        self._layout()

    # ---------- gift / control hooks (same names the other games use) ----------
    def pause_for_control(self, seconds=15.0):
        # no menu on screen: the hack changes quietly, the game keeps running
        if self.state == "start":
            self.state = "run"
        self.control_t = max(self.control_t, float(seconds))

    def pick_action(self, n):
        """1 = arrow left, 2 = the middle button (toggle), 3 = arrow right."""
        if n == 1:
            self.index = (self.index - 1) % len(HACKS)
        elif n == 3:
            self.index = (self.index + 1) % len(HACKS)
        elif n == 2:
            self.toggle_current()
        else:
            return False
        self.events.append("hack")
        return True

    def toggle_current(self):
        hid = HACKS[self.index][0]
        if hid.startswith("speed"):
            for k in SPEED_KEYS:
                self.hacks[k] = False
            self.hacks[hid] = True
            self.speed = {"speedNormal": 5.0, "speedFast": 8.0, "speedInsane": 15.0}.get(hid, self.speed)
        else:
            self.hacks[hid] = not self.hacks[hid]

    def gift_drop(self):
        self.jump()

    def gift_clear(self):
        self.obstacles = []
        self.flash = 0.35

    def chaos(self, seconds=30.0):
        self.chaos_t = max(self.chaos_t, float(seconds))

    def jump(self):
        d = self.dino
        if self.hacks.get("infinityJump") or d["grounded"]:
            d["vy"] = -JUMP_V
            d["grounded"] = False
            if not self.hacks.get("infinityJump"):
                self.events.append("hop")

    def duck(self, on):
        d = self.dino
        if on and not d["grounded"]:
            # asking to duck in the air slams the runner down, like the browser game
            d["vy"] = max(d["vy"], 13.0)
        self.ducking = bool(on) and d["grounded"]

    def _box(self):
        """The runner's hit box, lowered while it crouches."""
        d = self.dino
        if self.ducking and d["grounded"]:
            h = d["h"] * 0.55
            return d["x"], self.groundY - h, d["w"], h
        return d["x"], d["y"], d["w"], d["h"]

    # ---------- game ----------
    @property
    def level(self):
        return min(MAX_LEVEL, 1 + self.passed // LEVEL_OBSTACLES)

    def _curve(self):
        """Speed, spawn rate and minimum gap for the current level."""
        lv = self.level - 1
        speed = min(BASE_SPEED + 0.30 * lv, MAX_SPEED)
        rate = 0.015 + 0.004 * lv
        gap = max(90.0, 170.0 - 10.0 * lv)
        points = int(round(10 * (1 + 0.25 * lv)))
        return speed, rate, gap, points

    def _load_best(self):
        try:
            with open(BEST_FILE) as f:
                return int(json.load(f).get("best", 0))
        except Exception:
            return 0

    def _save_best(self):
        try:
            d = os.path.dirname(BEST_FILE)
            if d and not os.path.isdir(d):
                os.makedirs(d, exist_ok=True)
            with open(BEST_FILE, "w") as f:
                json.dump({"best": int(self.best)}, f)
        except Exception:
            pass

    def _dino_size(self):
        if self.hacks["dinoBig"]:
            return 150.0, 255.0
        if self.hacks["dinoSmall"]:
            return 60.0, 100.0
        return 110.0, 190.0

    def _spawn(self):
        if self.hacks["noObstacles"]:
            return
        i = self.rng.randrange(len(OBSTACLE_TYPES))
        w, h = OBSTACLE_TYPES[i]
        if self.hacks["obstaclesSmall"]:
            h = h / 2.0
        y = self.groundY - h
        if i in (BIRD_LOW, BIRD_HIGH):
            # the bird comes the other way: it flies in from the left, facing the runner
            y -= 130.0 if i == BIRD_LOW else 160.0
            self.obstacles.append({"x": -float(w) - 30.0, "y": y, "w": float(w),
                                   "h": float(h), "type": i, "dir": 1})
            return
        self.obstacles.append({"x": float(WORLD_W), "y": y,
                               "w": float(w), "h": float(h), "type": i, "dir": -1})

    def _autopilot(self):
        """Jump early enough for what is coming, so the stream never sits on a dead screen."""
        nxt, gap = None, 1e9
        for o in self.obstacles:
            d = o.get("dir", -1)
            if d > 0:
                if o["x"] > self.dino["x"] + self.dino["w"] + 8:
                    continue                                 # it has flown past
                g = self.dino["x"] - (o["x"] + o["w"])       # bird flying in from the left
            else:
                g = o["x"] - (self.dino["x"] + self.dino["w"])
                if o["x"] + o["w"] < self.dino["x"] - 4:
                    continue
            if g < gap:
                nxt, gap = o, g
        if not nxt:
            return
        speed = max(1.0, self.speed) * SPEED_FACTOR          # world units per second
        if nxt["type"] == BIRD_HIGH:
            # crouch under it and stay down until it is behind the runner
            if gap < speed * 0.85:
                self.duck(True)
            else:
                self.duck(False)
            return
        self.duck(False)
        v0, g = JUMP_V * SPEED_FACTOR, 0.6 * SPEED_FACTOR * SPEED_FACTOR
        air = 2.0 * v0 / g                                   # seconds in the air
        # aim for the obstacle to reach the runner about 0.3 s after the jump: high
        # enough to clear it, early enough that it is gone before the runner lands
        lead = speed * (0.28 if nxt.get("dir", -1) > 0 else 0.20)
        if gap < lead and self.dino["grounded"]:
            self.jump()

    def update(self, dt):
        ev = self.events
        self.events = []
        self.t += dt
        if self.flash > 0:
            self.flash = max(0.0, self.flash - dt)
        if self.pulse > 0:
            self.pulse = max(0.0, self.pulse - dt * 3.2)
        if self.level_fx > 0:
            self.level_fx = max(0.0, self.level_fx - dt * 1.6)
        if self.chaos_t > 0:
            self.chaos_t = max(0.0, self.chaos_t - dt)
            if self.rng.random() < dt * 0.5:
                self.index = self.rng.randrange(len(HACKS))
                self.toggle_current()
        if self.state == "start":
            self.start_t += dt
            if self.start_t > 4.0:
                self.state = "run"
            return ev
        if self.state == "over":
            self.over_t += dt
            if self.over_t > 2.6:
                self._restart()
            return ev
        if self.state == "menu":
            self.menu_t -= dt
            if self.menu_t <= 0:
                self.state = "run"
            return ev
        # ---- running ----

        mult = 1.0
        if self.hacks["slowMotion"]:
            mult = 0.3
        if self.hacks["speedReverse"]:
            mult = -0.5
        if self.hacks["speedRandom"]:
            self.speed = 3.0 + self.rng.random() * 10.0
        d = self.dino
        w, h = self._dino_size()
        d["w"], d["h"] = w, h
        if not self.hacks["dinoFly"]:
            d["vy"] += 0.6 * dt * SPEED_FACTOR * mult
            d["y"] += d["vy"] * dt * SPEED_FACTOR * mult
        else:
            d["y"] -= 2.0 * mult
            if d["y"] < 0:
                d["y"] = 0
        if d["y"] >= self.groundY - d["h"] and not self.hacks["dinoFly"]:
            if not d["grounded"]:
                self.duck_t = 0.16          # landing squash, the crouch pose
            d["y"] = self.groundY - d["h"]
            d["vy"] = 0.0
            d["grounded"] = True
        if self.duck_t > 0:
            self.duck_t = max(0.0, self.duck_t - dt)
        for o in list(self.obstacles):
            ospeed = self.speed * (0.5 if self.hacks["obstaclesSlow"] else 1.0)
            o["x"] += o.get("dir", -1) * ospeed * dt * SPEED_FACTOR * mult
            gone = (o["x"] + o["w"] < 0) if o.get("dir", -1) < 0 else (o["x"] > WORLD_W)
            if gone:
                self.obstacles.remove(o)
                _sp, _rt, _gp, points = self._curve()
                if self.hacks["scoreDouble"]:
                    points *= 2
                if self.hacks["scoreTriple"]:
                    points *= 3
                if self.hacks["obstaclesCollect"]:
                    points = 50
                if not self.hacks["scoreFreeze"]:
                    self.score += points
                self.passed += 1
                self.pulse = 1.0
                if self.t - self.last_tick > 0.22:
                    self.last_tick = self.t
                    ev.append("tick")
                # the level drives the difficulty: speed, spawn rate and the gap
                self.speed, self.rate, self.gap_pad, _p = self._curve()
                if self.level > self._last_level:
                    self._last_level = self.level
                    self.level_fx = 1.0
                    ev.append("lvl")
                if self.score > self.best:
                    self.best = self.score
                    if self.passed % 3 == 0:
                        self._save_best()
        # never spawn a train the runner cannot clear: keep a real gap behind the last one
        last = self.obstacles[-1]["x"] if self.obstacles else -1e9
        _sp, rate, pad, _p = self._curve()
        need = AIR_TIME * max(1.0, self.speed) * SPEED_FACTOR + pad
        clear_left = all(o["x"] > 430.0 for o in self.obstacles)
        if (self.rng.random() < rate * dt * SPEED_FACTOR and len(self.obstacles) < 3
                and last < WORLD_W - need and clear_left):
            self._spawn()
        if self.hacks["scoreAutoAdd"]:
            self.score += 1
        if self.hacks["scoreMultiplier"]:
            self.score += 4
        self._autopilot()
        if not self.hacks["godMode"] and not self.hacks["dinoGhost"]:
            bx, by, bw, bh = self._box()
            for o in self.obstacles:
                if (bx + 8 < o["x"] + o["w"] - 8 and bx + bw - 8 > o["x"] + 8 and
                        by + 8 < o["y"] + o["h"] and by + bh - 8 > o["y"] + 8):
                    self.state = "over"
                    self.over_t = 0.0
                    ev.append("over")
                    break
        return ev

    def _restart(self):
        self.score = 0
        self.passed = 0
        self._last_level = 1
        self.speed = BASE_SPEED
        self.obstacles = []
        self.state = "run"
        self.dino.update({"x": 150.0, "y": self.groundY - 190, "w": 110.0, "h": 190.0,
                          "vy": 0.0, "grounded": True})

    # ---------- drawing ----------
    def _px(self, v):
        return int(round(v * self.k))

    def _shadow(self, surf, cx, cy, rw, alpha=110):
        w = max(6, int(rw))
        h = max(3, int(rw * 0.28))
        sh = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.ellipse(sh, (20, 12, 6, alpha), (0, 0, w, h))
        surf.blit(sh, (cx - w // 2, cy - h // 2))

    def _sprite(self, img, h_px, tint=None, squash=1.0):
        if img is None:
            return None
        key = (id(img), int(h_px), round(squash, 2), tint)
        cache = getattr(self, "_spr_cache", None)
        if cache is None:
            cache = self._spr_cache = {}
        hit = cache.get(key)
        if hit is not None:
            return hit
        w0, h0 = img.get_size()
        h1 = max(2, int(h_px * squash))
        w1 = max(2, int(w0 * h1 / float(h0)))
        out = pygame.transform.smoothscale(img, (w1, h1))
        if tint:
            tinted = out.copy()
            over = pygame.Surface((w1, h1), pygame.SRCALPHA)
            over.fill(tint)
            tinted.blit(over, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            out = tinted
        if len(cache) > 60:
            cache.clear()
        cache[key] = out
        return out

    def _scene(self, surf):
        k = self.k
        gy = self._px(self.groundY)
        # the photo, the depth blur, the lighting and the sand floor, already combined
        if getattr(self, "_bg_comp", None) is not None:
            surf.blit(self._bg_comp, (0, 0))
        else:
            surf.blit(self._sky, (0, 0))
        # small stones drifting past so the ground reads as moving
        for i in range(18):
            x = (i * 52 + self.t * self.speed * 0.9) % (WORLD_W + 80) - 80
            yy = gy + self._px(12 + (i * 37) % 60)
            pygame.draw.rect(surf, (128, 96, 60), (self._px(x), yy, self._px(26), self._px(4)))
        pygame.draw.line(surf, (240, 214, 168), (0, gy), (self.W, gy), max(2, self._px(5)))
        pygame.draw.line(surf, (86, 60, 34), (0, gy + self._px(6)), (self.W, gy + self._px(6)),
                         max(1, self._px(3)))
        # obstacles: real cut-outs, each with its own shadow on the ground
        for o in self.obstacles:
            if self.hacks["obstaclesInvisible"]:
                continue
            r = pygame.Rect(self._px(o["x"]), self._px(o["y"]), self._px(o["w"]), self._px(o["h"]))
            self._shadow(surf, r.centerx, gy, self._px(o["w"]) * 1.15, 90)
            if o["type"] in (BIRD_LOW, BIRD_HIGH):
                bob = int(math.sin(self.t * 6.0) * self._px(4))
                # the bird leads with its beak, in the direction it is flying
                if o.get("dir", -1) > 0:
                    sp = self._sprite(self.img_bird, self._px(o["h"]) * 1.4)
                else:
                    sp = self._sprite(self.img_bird_l, self._px(o["h"]) * 1.4)
                if sp:
                    # bottom-aligned to its box, so it never sits inside the runner
                    surf.blit(sp, (r.centerx - sp.get_width() // 2,
                                   r.bottom - sp.get_height() + bob))
                else:
                    pygame.draw.ellipse(surf, BIRD, r)
            else:
                img = self.img_cactus2 if o["type"] == 2 else self.img_cactus
                sp = self._sprite(img, self._px(o["h"]) * 1.30)
                if sp:
                    surf.blit(sp, (r.centerx - sp.get_width() // 2, gy - sp.get_height()))
                else:
                    pygame.draw.rect(surf, CACTUS, r)
        # the runner
        if not self.hacks["invisibility"]:
            d = self.dino
            air = max(0.0, (self.groundY - d["h"]) - d["y"])
            squash = 0.58 if (self.ducking or self.duck_t > 0) else 1.0
            tilt = 0.0
            if not d["grounded"]:
                tilt = max(-12.0, min(12.0, d["vy"] * 1.1))
            else:
                tilt = math.sin(self.t * 9.0) * 2.2
            # shadow shrinks as it climbs
            self._shadow(surf, self._px(d["x"] + d["w"] / 2), gy,
                         self._px(d["w"]) * (0.85 - min(0.45, air / 190.0)), int(82 - min(46, air)))
            # a soft warm glow behind the runner so it reads against the photo
            glow_r = self._px(d["w"]) * 2
            g = L.make_glow((70, 52, 30), glow_r, 0.9, 2.4)
            surf.blit(g, (self._px(d["x"] + d["w"] / 2) - g.get_width() // 2,
                          self._px(d["y"] + d["h"] / 2) - g.get_height() // 2),
                      special_flags=pygame.BLEND_RGB_ADD)
            tint = None
            if self.hacks["godMode"]:
                tint = (255, 120, 120, 255)
            elif self.hacks["dinoRainbow"]:
                hue = int((self.t * 90) % 360)
                col = pygame.Color(0)
                col.hsla = (hue, 90, 60, 100)
                tint = (col.r, col.g, col.b, 255)
            sp = self._sprite(self.img_dino, self._px(d["h"]) * 1.35, tint, squash)
            if sp is None:
                self._draw_dino(surf, pygame.Rect(self._px(d["x"]), self._px(d["y"]),
                                                  self._px(d["w"]), self._px(d["h"])), DINO)
            else:
                sp = pygame.transform.rotate(sp, tilt)
                bottom = self._px(d["y"] + d["h"]) + self._px(4)
                surf.blit(sp, (self._px(d["x"] + d["w"] / 2) - sp.get_width() // 2,
                               bottom - sp.get_height()))
        if self.hacks["xRay"]:
            tint = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
            tint.fill((0, 255, 0, 51))
            surf.blit(tint, (0, 0))
        if self.level_fx > 0:
            tint = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
            tint.fill((255, 176, 92, int(42 * self.level_fx)))
            surf.blit(tint, (0, 0))
        if self.flash > 0:
            tint = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
            tint.fill((255, 232, 200, int(58 * self.flash / 0.35)))
            surf.blit(tint, (0, 0))

    def _draw_dino(self, surf, r, color):
        """The runner as pixel art: head with a snout, eye, body, a small arm, a tail and
        two legs that trade places while it runs. Crouched shape when it is landing."""
        bg = SKY_TOP
        step = int(self.t * 10) % 2
        W_, H_ = r.width, r.height
        if self.ducking or self.duck_t > 0:
            body = pygame.Rect(r.x + int(W_ * 0.14), r.y + int(H_ * 0.30), int(W_ * 0.60), int(H_ * 0.44))
            head = pygame.Rect(r.x + int(W_ * 0.60), r.y + int(H_ * 0.16), int(W_ * 0.40), int(H_ * 0.38))
            neck = pygame.Rect(r.x + int(W_ * 0.52), r.y + int(H_ * 0.30), int(W_ * 0.20), int(H_ * 0.24))
            tail = pygame.Rect(r.x - int(W_ * 0.12), r.y + int(H_ * 0.38), int(W_ * 0.28), int(H_ * 0.16))
            for part in (tail, body, neck, head):
                pygame.draw.rect(surf, color, part)
            pygame.draw.rect(surf, bg, (head.right - int(W_ * 0.18), head.y + int(H_ * 0.22),
                                        int(W_ * 0.18), int(H_ * 0.08)))
            eye = (head.x + int(W_ * 0.24), head.y + int(H_ * 0.10))
            leg = max(2, int(H_ * 0.10))
            pygame.draw.rect(surf, color, (r.x + int(W_ * 0.26), body.bottom, leg, leg))
            pygame.draw.rect(surf, color, (r.x + int(W_ * 0.56), body.bottom, leg, leg))
        else:
            head = pygame.Rect(r.x + int(W_ * 0.42), r.y, int(W_ * 0.58), int(H_ * 0.30))
            neck = pygame.Rect(r.x + int(W_ * 0.40), r.y + int(H_ * 0.22), int(W_ * 0.28), int(H_ * 0.22))
            body = pygame.Rect(r.x + int(W_ * 0.10), r.y + int(H_ * 0.36), int(W_ * 0.62), int(H_ * 0.34))
            tail = pygame.Rect(r.x - int(W_ * 0.14), r.y + int(H_ * 0.34), int(W_ * 0.28), int(H_ * 0.13))
            arm = pygame.Rect(r.x + int(W_ * 0.50), r.y + int(H_ * 0.62), int(W_ * 0.20), int(H_ * 0.07))
            for part in (tail, body, neck, head, arm):
                pygame.draw.rect(surf, color, part)
            pygame.draw.rect(surf, bg, (head.right - int(W_ * 0.20), head.y + int(H_ * 0.20),
                                        int(W_ * 0.20), int(H_ * 0.08)))
            eye = (head.x + int(W_ * 0.34), head.y + int(H_ * 0.06))
            leg = max(2, int(H_ * 0.10))
            air = not self.dino["grounded"]
            if air:
                pygame.draw.rect(surf, color, (r.x + int(W_ * 0.22), body.bottom, leg, leg))
                pygame.draw.rect(surf, color, (r.x + int(W_ * 0.55), body.bottom, leg, leg + int(H_ * 0.06)))
            else:
                pygame.draw.rect(surf, color, (r.x + int(W_ * 0.22), body.bottom, leg,
                                               leg + (0 if step else int(H_ * 0.07))))
                pygame.draw.rect(surf, color, (r.x + int(W_ * 0.55), body.bottom, leg,
                                               leg + (int(H_ * 0.07) if step else 0)))
        # the eye, white with a dark pupil, the way the file has it
        er = max(2, int(min(W_, H_) * 0.09))
        pygame.draw.circle(surf, WHITE, eye, er)
        pygame.draw.circle(surf, (0, 0, 0), (eye[0] + max(1, er // 2), eye[1] - max(1, er // 3)), max(1, er // 2))

    def _pill(self, surf, text, font, color, right=None, left=None, top=10):
        pad = self._px(15)
        su = font.render(text, True, color)
        w, h = su.get_width() + pad * 2, su.get_height() + self._px(8)
        x = (self.W - w - self._px(10)) if right else self._px(10)
        y = self._px(top)
        box = L.panel((w, h), (255, 255, 255, 235), (255, 255, 255, 60), self._px(20), max(1, self._px(1)))
        surf.blit(box, (x, y))
        surf.blit(su, (x + pad, y + self._px(4)))

    def _hud(self, surf):
        fs = self.f_score_big if self.pulse > 0.45 else self.f_score
        self._pill(surf, "{:,}".format(self.score), fs, (30, 30, 30), right=True)
        lv_col = NEON_DARK if self.level_fx <= 0 else (200, 60, 40)
        self._pill(surf, "LV %d" % self.level, self.f_speed, lv_col, right=True, top=54)
        self._pill(surf, "%.1f" % self.speed, self.f_speed, ORANGE, left=True)
        self._pill(surf, "BEST {:,}".format(self.best), self.f_lat_small, (92, 72, 40),
                   left=True, top=54)
        return
        cx, cy = self.W - self._px(55), self.H - self._px(55)
        r = self._px(35)
        pygame.draw.circle(surf, NEON, (cx, cy), r)
        pygame.draw.circle(surf, WHITE, (cx, cy), r, max(1, self._px(3)))
        # a small skull: dome, two eyes and three teeth
        pygame.draw.circle(surf, WHITE, (cx, cy - self._px(6)), self._px(15))
        pygame.draw.rect(surf, WHITE, (cx - self._px(15), cy - self._px(6), self._px(30), self._px(14)))
        for dx in (-7, 7):
            pygame.draw.circle(surf, NEON_DARK, (cx + self._px(dx), cy - self._px(8)), self._px(5))
        for dx in (-9, 0, 9):
            pygame.draw.rect(surf, NEON_DARK, (cx + self._px(dx) - self._px(1), cy + self._px(4),
                                               self._px(3), self._px(6)))

    def _start_screen(self, surf):
        k = self.k
        veil = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
        veil.fill((0, 0, 0, 230))
        surf.blit(veil, (0, 0))
        cy = int(self.H * 0.28)
        glow = L.make_glow(NEON, self._px(90), 0.55, 2.0)
        title = self.f_title.render("DINO HACK", True, NEON)
        surf.blit(glow, (self.W // 2 - glow.get_width() // 2, cy - glow.get_height() // 2))
        surf.blit(title, (self.W // 2 - title.get_width() // 2, cy - title.get_height() // 2))
        # the little dino on the start screen: the same runner, drawn big
        dr = pygame.Rect(0, 0, self._px(120), self._px(210))
        dr.center = (self.W // 2, int(self.H * 0.45) + int(math.sin(self.t * 3.2) * self._px(18)))
        pygame.draw.rect(surf, DINO, dr)
        ex, ey = dr.right - self._px(34), dr.y + self._px(46)
        pygame.draw.circle(surf, WHITE, (ex, ey), self._px(14))
        pygame.draw.circle(surf, (0, 0, 0), (ex + self._px(5), ey - self._px(4)), self._px(7))
        # the red button
        bw, bh = self._px(420), self._px(110)
        btn = pygame.Rect(self.W // 2 - bw // 2, int(self.H * 0.60), bw, bh)
        pygame.draw.rect(surf, NEON, btn, border_radius=bh // 2)
        pygame.draw.rect(surf, NEON_DARK, btn.inflate(-self._px(10), -self._px(10)), border_radius=bh // 2)
        pygame.draw.rect(surf, WHITE, btn, width=max(2, self._px(4)), border_radius=bh // 2)
        label = self.f_btn.render(L.ar("ابدأ اللعبة"), True, WHITE)
        surf.blit(label, (btn.centerx - label.get_width() // 2, btn.centery - label.get_height() // 2))


    def _menu(self, surf):
        """The side panel: header, the three arrow buttons, the hack card."""
        k = self.k
        pw = self._px(350)
        x0 = self.W - pw
        panel = pygame.Surface((pw, self.H), pygame.SRCALPHA)
        for y in range(0, self.H, 4):
            col = _lerp(MENU_TOP, MENU_BOT, y / max(1, self.H - 1))
            pygame.draw.rect(panel, col, (0, y, pw, 4))
        surf.blit(panel, (x0, 0))
        pygame.draw.rect(surf, NEON, (x0, 0, max(2, self._px(4)), self.H))
        # header
        head = self.f_head.render(L.ar("مود منيو"), True, NEON)
        surf.blit(head, (x0 + (pw - head.get_width()) // 2, self._px(28)))
        pygame.draw.line(surf, NEON, (x0 + self._px(20), self._px(84)),
                         (self.W - self._px(20), self._px(84)), max(1, self._px(2)))
        # close mark
        close = self.f_hack.render("X", True, WHITE)
        surf.blit(close, (self.W - close.get_width() - self._px(18), self._px(18)))
        # the three arrow buttons
        cy = self._px(160)
        r = self._px(40)
        for cx, col, glyph in ((x0 + pw // 4, BLUE, "<"), (x0 + pw // 2, GREEN, "!"),
                               (x0 + pw * 3 // 4, PURPLE, ">")):
            pygame.draw.circle(surf, col, (cx, cy), r)
            pygame.draw.circle(surf, WHITE, (cx, cy), r, max(1, self._px(3)))
            g = self.f_hack.render(glyph, True, WHITE)
            surf.blit(g, (cx - g.get_width() // 2, cy - g.get_height() // 2))
        # position
        pos = self.f_small.render(L.ar("الهاك الحالي: ") + "%d/%d" % (self.index + 1, len(HACKS)),
                                  True, (220, 220, 220))
        surf.blit(pos, (x0 + (pw - pos.get_width()) // 2, self._px(220)))
        # the card
        card = pygame.Rect(x0 + self._px(20), self._px(260), pw - self._px(40), self._px(210))
        pygame.draw.rect(surf, (231, 76, 60, 40), card, border_radius=self._px(20))
        pygame.draw.rect(surf, (231, 76, 60, 120), card, width=max(1, self._px(2)), border_radius=self._px(20))
        hid, name, tag, desc = HACKS[self.index]
        on = self.hacks.get(hid, False)
        # icon box
        ib = pygame.Rect(card.x + self._px(20), card.y + self._px(24), self._px(64), self._px(64))
        pygame.draw.rect(surf, NEON if on else (90, 90, 110), ib, border_radius=self._px(14))
        tag_s = self.f_tag.render(tag, True, WHITE)
        surf.blit(tag_s, (ib.centerx - tag_s.get_width() // 2, ib.centery - tag_s.get_height() // 2))
        nm = self.f_hack.render(L.ar(name), True, WHITE)
        surf.blit(nm, (card.right - nm.get_width() - self._px(18), card.y + self._px(30)))
        ds = self.f_desc.render(L.ar(desc), True, (200, 200, 210))
        surf.blit(ds, (card.right - ds.get_width() - self._px(18), card.y + self._px(72)))
        st = self.f_small.render(L.ar("مفعل" if on else "غير مفعل"), True, GREEN if on else (170, 170, 180))
        surf.blit(st, (card.right - st.get_width() - self._px(18), card.y + self._px(120)))
        # hint at the bottom of the panel
        for i, line in enumerate(("الأسهم للتنقل بين الهاكات", "والزر الوسط للتفعيل")):
            h = self.f_small.render(L.ar(line), True, (150, 150, 165))
            surf.blit(h, (x0 + (pw - h.get_width()) // 2, self.H - self._px(110) + i * self._px(30)))

    def _game_over(self, surf):
        veil = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
        veil.fill((0, 0, 0, 200))
        surf.blit(veil, (0, 0))
        t1 = self.f_over.render("Game Over!", True, NEON)
        surf.blit(t1, (self.W // 2 - t1.get_width() // 2, int(self.H * 0.42)))
        t2 = self.f_head.render(L.ar("نقاطك: %d" % self.score), True, WHITE)
        surf.blit(t2, (self.W // 2 - t2.get_width() // 2, int(self.H * 0.42) + t1.get_height() + self._px(30)))

    def draw(self, surf):
        self._scene(surf)
        self._hud(surf)
        if self.state == "over":
            self._game_over(surf)
