"""صقر — a falcon flying up a slot canyon.

Built here, not a copy of a ready game: a real cut-out falcon, a real rock photograph for
the canyon walls, a real canyon photograph behind it, the same hud and difficulty curve the
owner approved for the dinosaur, and gifts that steer the bird.

The canyon is a corridor: its centre meanders with a smooth curve of the distance flown and
its half width shrinks as the level climbs, so the walls close in the longer the run lasts.
The bird holds a fixed height on the screen and the canyon scrolls down past it.

The picture is built for depth rather than flatness: the opening narrows towards the top of
the screen (perspective), the rock is lit from the inside of the corridor and falls into a
soft shadow at each edge, the texture scrolls faster low down than high up, the far canyon
layer is darker and softer than the near one, and a thin haze gathers in the distance.
"""
import json
import math
import os
import random

import numpy as np
import pygame

import live_scene as L

ASSETS = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets"))
BEST_FILE = os.path.join(ASSETS, "..", "logs", "best_score.json")

WORLD_W = 760.0
BIRD_Y = 0.66                 # where the bird sits, as a share of the height
BIRD_W = 250.0                # about a third of the screen wide
BIRD_SPEED = 430.0            # how fast it slides sideways, world units a second

BASE_SPEED = 250.0            # canyon scroll, world units a second
MAX_SPEED = 480.0
HALF_START = 290.0            # half the width of the opening
HALF_MIN = 158.0
DIST_PER_POINT = 800.0        # world units flown for one score step
DIST_PER_LEVEL = 7500.0
MAX_LEVEL = 12

NEON = (231, 76, 60)
NEON_DARK = (192, 57, 43)
WHITE = (255, 255, 255)
ORANGE = (230, 126, 34)
SKY_TOP = (122, 148, 176)
SHADOW = (14, 11, 9)


def _img(name):
    try:
        surf = pygame.image.load(os.path.join(ASSETS, name))
        try:
            return surf.convert_alpha()
        except Exception:
            return surf
    except Exception:
        return None


def _tint(surf, rgb):
    out = surf.copy()
    over = pygame.Surface(out.get_size(), pygame.SRCALPHA)
    over.fill((max(0, min(255, int(255 * rgb[0]))), max(0, min(255, int(255 * rgb[1]))),
               max(0, min(255, int(255 * rgb[2]))), 255))
    out.blit(over, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    return out


def _blur(surf, div=8):
    w, h = surf.get_size()
    small = pygame.transform.smoothscale(surf, (max(2, w // div), max(2, h // div)))
    return pygame.transform.smoothscale(small, (w, h))


def _field(H, W, comps):
    """A smooth random field that tiles: a sum of whole-number waves."""
    y = np.arange(H)[:, None] / float(H)
    x = np.arange(W)[None, :] / float(W)
    f = np.zeros((H, W), dtype=np.float32)
    for fx, fy, ph, a in comps:
        f += a * np.sin(2 * np.pi * (fx * x + fy * y) + ph)
    return f


def _sandstone(W, H, seed, tint=(1.0, 1.0, 1.0)):
    """A tileable sandstone wall: big rounded forms, bedding planes, hairline cracks, and the
    light baked in so the stone is bright next to the opening and dark at the screen edge."""
    rng = np.random.default_rng(seed)
    yy = np.arange(H)[:, None] / float(H)
    xx = np.arange(W)[None, :] / float(W)
    comps = lambda n, lo, hi, amp: [(int(rng.integers(lo, hi)), int(rng.integers(lo, hi)),
                                     float(rng.uniform(0, 6.3)), float(rng.uniform(0.5, 1.0)))
                                    for _ in range(n)]
    big = _field(H, W, comps(7, 1, 3, 1))
    mid = _field(H, W, comps(11, 3, 8, 1))
    fine = _field(H, W, comps(16, 8, 22, 1))
    big = big / max(1e-6, float(np.abs(big).max()))
    mid = mid / max(1e-6, float(np.abs(mid).max()))
    fine = fine / max(1e-6, float(np.abs(fine).max()))
    # bedding planes: broad horizontal strata, bent so they are not rulers
    bend = 0.030 * np.sin(2 * np.pi * xx + 0.7) + 0.016 * np.sin(2 * np.pi * 2 * xx + 2.1)
    strata = np.zeros((H, W), dtype=np.float32)
    for k, amp, ph in ((5, 1.00, 0.0), (9, 0.42, 1.9), (17, 0.20, 4.4)):
        strata += amp * np.tanh(1.7 * np.sin(2 * np.pi * k * (yy + bend) + ph))
    strata /= 1.62
    # hairline cracks running up the wall
    crack = np.zeros((H, W), dtype=np.float32)
    for _ in range(5):
        x0 = float(rng.uniform(0, 1))
        wob = float(rng.uniform(0.004, 0.014))
        ph = float(rng.uniform(0, 6.3))
        cx = x0 + wob * np.sin(2 * np.pi * (yy * 2.0) + ph)
        d = np.abs(xx - cx)
        d = np.minimum(d, 1.0 - d)
        crack = np.maximum(crack, np.clip(1.0 - d / 0.0035, 0, 1))
    crack = np.clip(crack, 0, 1) * 0.30
    # the light: dark at the screen edges, bright towards the opening
    light = 0.52 + 0.62 * (np.sin(np.pi * np.clip((xx - 0.02) / 0.96, 0, 1)) ** 0.40)
    light = light * (1.0 + 0.10 * np.cos(4 * np.pi * (xx - 0.5)))
    tone = 0.5 + 0.44 * big + 0.24 * mid + 0.10 * fine + 0.42 * strata
    tone = np.clip(tone, 0.08, 1.35) * light
    tone = tone * (1.0 - crack * 0.75)
    warm = np.array([0.40, 0.21, 0.14], dtype=np.float32)
    pale = np.array([0.66, 0.42, 0.29], dtype=np.float32)
    mix = np.clip(0.45 + 0.55 * big, 0, 1)[..., None]
    col = warm[None, None, :] * (1 - mix) + pale[None, None, :] * mix
    out = col * tone[..., None]
    # cool the deepest shadow a little, the way shade in a slot canyon looks
    shade = np.clip(0.34 - tone, 0, 1)[..., None]
    out = out * (1 - shade * np.array([0.20, 0.10, 0.0], dtype=np.float32))
    out = np.clip(out * np.array(tint, dtype=np.float32), 0, 1)
    arr = (out * 255).astype(np.uint8)
    arr = np.transpose(arr, (1, 0, 2))
    return pygame.surfarray.make_surface(arr).convert()


class Falcon:
    name = "falcon"
    title = "صقر"

    def __init__(self, w, h, rng=None):
        self.W, self.H = w, h
        self.rng = rng or random.Random()
        self._layout()
        self.reset()

    # ---------- setup ----------
    def resize(self, w, h):
        if (w, h) == (self.W, self.H):
            return
        self.W, self.H = w, h
        self._layout()

    def _layout(self):
        self.k = self.W / WORLD_W
        self.Hw = self.H / self.k
        self._spr_cache = {}
        self.img_bird = _img("falcon.png")
        self._build_bg()
        self._build_rock()
        self._build_shadow()
        self._build_bird_shadow()
        f = lambda size, bold=False: pygame.font.Font(L.F_ARB if bold else L.F_AR, max(12, int(size * self.k)))
        fl = lambda size: pygame.font.Font(L.F_LAT, max(12, int(size * self.k)))
        self.f_score = fl(26)
        self.f_score_big = fl(32)
        self.f_speed = fl(19)
        self.f_lat_small = fl(17)
        self.f_small = f(14)
        self.f_over = fl(56)
        self.f_head = f(30, True)

    def _px(self, v):
        return int(round(v * self.k))

    def _build_bg(self):
        """The canyon behind the corridor: a soft dark far layer, a sharp near layer low
        down, and a thin haze that gathers towards the distance."""
        W, H = self.W, self.H
        self._bg = None
        far = _img("canyon_far.jpg")
        near = _img("canyon_bg.jpg")
        try:
            if far is None:
                raise IOError("no far layer")
            far = _blur(pygame.transform.smoothscale(far, (W, H)), 6)
            far = _tint(far, (0.52, 0.50, 0.58))          # darker and cooler than the near rock
            comp = far.copy()
            if near is not None:
                near = pygame.transform.smoothscale(near, (W, H))
                near = _tint(near, (0.74, 0.70, 0.68))
                mask = pygame.Surface((W, H), pygame.SRCALPHA)
                for y in range(H):
                    t = y / max(1, H - 1)
                    a = int(255 * max(0.0, min(1.0, (t - 0.55) / 0.35)) ** 1.4)
                    mask.fill((255, 255, 255, a), (0, y, W, 1))
                near.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
                comp.blit(near, (0, 0))
            # fog in the distance, so the far canyon sits behind the near rock
            fog = pygame.Surface((W, H), pygame.SRCALPHA)
            for y in range(H):
                t = y / max(1, H - 1)
                a = int(104 * max(0.0, 1.0 - t / 0.66) ** 1.5)
                fog.fill((198, 196, 190, a), (0, y, W, 1))
            comp.blit(fog, (0, 0))
            # a vignette so the corridor edges sit against a darker canyon
            for x in range(W):
                t = abs(x / max(1, W - 1) - 0.5) * 2.0
                a = int(150 * max(0.0, t - 0.35) / 0.65)
                if a <= 0:
                    continue
                band = pygame.Surface((1, H), pygame.SRCALPHA)
                band.fill((10, 9, 8, a))
                comp.blit(band, (x, 0))
            self._bg = comp
        except Exception:
            self._bg = None
        # haze: clear at the bottom of the screen, thick in the distance at the top
        self._haze = pygame.Surface((1, H), pygame.SRCALPHA)
        for y in range(H):
            t = y / max(1, H - 1)
            a = int(52 * max(0.0, 1.0 - t) ** 1.4)
            self._haze.set_at((0, y), (206, 200, 190, a))
        self._haze = pygame.transform.scale(self._haze, (W, H))

    def _build_rock(self):
        """Two sandstone walls, each with its own strata, the light baked in so the stone is
        bright next to the opening and falls away at the screen edge, tileable in the
        vertical so it scrolls without a seam."""
        self._band = max(4, self._px(5))
        th = max(self._band * 4, self._px(1000))
        th -= th % self._band
        try:
            def wrap(tex, band):
                out = pygame.Surface((tex.get_width(), th + band))
                out.blit(tex, (0, 0))
                out.blit(tex, (0, th), pygame.Rect(0, 0, tex.get_width(), band))
                return out
            self._rock_L = wrap(_sandstone(self.W, th, 7, (1.04, 0.98, 0.92)), self._band)
            self._rock_R = pygame.transform.flip(
                wrap(_sandstone(self.W, th, 19, (0.94, 0.97, 1.02)), self._band), True, False)
            self._tile_h = th
        except Exception:
            self._rock_L = self._rock_R = None
            self._tile_h = 0

    def _build_shadow(self):
        """Soft dark bands that run along each wall edge, so the edge is a shadowed rock
        lip rather than a drawn line."""
        band = getattr(self, "_band", 12)
        w = max(8, self._px(78))
        s = pygame.Surface((w, band), pygame.SRCALPHA)
        for i in range(w):
            a = int(238 * (i / max(1, w - 1)) ** 1.5)
            s.fill((SHADOW[0], SHADOW[1], SHADOW[2], a), (i, 0, 1, band))
        self._sh_in = s
        self._sh_in_r = pygame.transform.flip(s, True, False)
        wb = max(6, self._px(30))
        b = pygame.Surface((wb, band), pygame.SRCALPHA)
        for i in range(wb):
            a = int(118 * (1.0 - i / max(1, wb - 1)) ** 1.4)
            b.fill((SHADOW[0], SHADOW[1], SHADOW[2], a), (i, 0, 1, band))
        self._sh_bl = b
        self._sh_bl_r = pygame.transform.flip(b, True, False)
        wr = max(6, self._px(30))
        r = pygame.Surface((wr, band), pygame.SRCALPHA)
        for i in range(wr):
            a = int(104 * (1.0 - i / max(1, wr - 1)) ** 1.3)
            r.fill((255, 214, 168, a), (i, 0, 1, band))
        self._rim = r
        self._rim_r = pygame.transform.flip(r, True, False)

    def _build_bird_shadow(self):
        """A soft blob under the bird so it sits in the canyon instead of on the picture."""
        w = max(8, int(self._px(BIRD_W * 0.92)))
        h = max(6, int(self._px(BIRD_W * 0.26)))
        s = pygame.Surface((w, h), pygame.SRCALPHA)
        steps = 16
        for i in range(steps):
            t = i / float(steps - 1)
            rw = int(w * (1.0 - 0.92 * t))
            rh = int(h * (1.0 - 0.92 * t))
            if rw < 2 or rh < 2:
                continue
            a = int(172 * (t ** 0.7) + 10)
            pygame.draw.ellipse(s, (10, 8, 6, a),
                                pygame.Rect((w - rw) // 2, (h - rh) // 2, rw, rh))
        self._bird_shadow = s

    # ---------- state ----------
    def reset(self):
        self.k = self.W / WORLD_W
        self.Hw = self.H / self.k
        self.state = "run"
        self.t = 0.0
        self.scroll = 0.0
        self.dist = 0.0
        self.score = 0
        self.passed = 0
        self._last_level = 1
        self.pulse = 0.0
        self.level_fx = 0.0
        self.last_tick = 0.0
        self.best = self._load_best()
        self.speed = BASE_SPEED
        self.over_t = 0.0
        self.shield = 0.0
        self.control_t = 0.0
        self.chaos_t = 0.0
        self.flash = 0.0
        self.events = []
        self.bird = {"x": WORLD_W / 2, "vx": 0.0}

    # ---------- best score, shared with the other games ----------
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

    # ---------- difficulty ----------
    @property
    def level(self):
        return min(MAX_LEVEL, 1 + int(self.dist // DIST_PER_LEVEL))

    def _curve(self):
        lv = self.level - 1
        speed = min(BASE_SPEED + (MAX_SPEED - BASE_SPEED) * lv / (MAX_LEVEL - 1), MAX_SPEED)
        half = max(HALF_MIN, HALF_START - 12.3 * lv)
        points = int(round(10 * (1 + 0.25 * lv)))
        return speed, half, points

    # ---------- the canyon ----------
    def corridor(self, sy):
        """Centre and half width of the opening at a given distance up the canyon."""
        lv = self.level - 1
        _, half, _ = self._curve()
        a2 = 45.0 + 5.0 * lv
        w2 = 190.0 - 7.0 * lv
        sway = 110.0 * math.sin(sy / 430.0) + a2 * math.sin(sy / w2 + 1.7)
        room = WORLD_W / 2 - half - 26.0
        cx = WORLD_W / 2 + max(-room, min(room, sway))
        return cx, half

    def corridor_at_bird(self):
        return self.corridor(self.scroll + BIRD_Y * self.Hw)

    # ---------- gift / control hooks ----------
    def pause_for_control(self, seconds=15.0):
        self.control_t = max(self.control_t, float(seconds))

    def pick_action(self, n):
        """1 = steer left, 2 = shield, 3 = steer right."""
        if n == 1:
            self.bird["vx"] = -BIRD_SPEED
        elif n == 3:
            self.bird["vx"] = BIRD_SPEED
        elif n == 2:
            self.shield = 3.0
            self.events.append("lvl")
        else:
            return False
        self.events.append("hack")
        self.control_t = max(self.control_t, 2.5)
        return True

    def gift_drop(self):
        self.shield = max(self.shield, 2.0)

    def gift_clear(self):
        self.shield = max(self.shield, 2.5)
        self.flash = 0.35

    def chaos(self, seconds=30.0):
        self.chaos_t = max(self.chaos_t, float(seconds))

    # ---------- update ----------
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
        if self.shield > 0:
            self.shield = max(0.0, self.shield - dt)
        if self.control_t > 0:
            self.control_t = max(0.0, self.control_t - dt)

        if self.state == "over":
            self.over_t += dt
            if self.over_t > 2.6:
                self.reset()
            return ev

        speed, half, points = self._curve()
        self.speed = speed
        step = speed * dt
        self.scroll += step
        self.dist += step

        # steering: gifts win for a moment, otherwise the autopilot flies it
        if self.control_t <= 0:
            cx, half_now = self.corridor_at_bird()
            d = cx - self.bird["x"]
            want = max(-1.0, min(1.0, d / 80.0)) * BIRD_SPEED
            self.bird["vx"] += (want - self.bird["vx"]) * min(1.0, dt * 9.0)
        self.bird["x"] += self.bird["vx"] * dt
        bx_half = BIRD_W / 2 * 0.42
        self.bird["x"] = max(bx_half + 10, min(WORLD_W - bx_half - 10, self.bird["x"]))

        # the score climbs with the distance flown
        new_points = int(self.dist // DIST_PER_POINT)
        if new_points > self.passed:
            gained = new_points - self.passed
            self.passed = new_points
            self.score += points * gained
            self.pulse = 1.0
            if self.t - self.last_tick > 0.25:
                self.last_tick = self.t
                ev.append("tick")
            if self.score > self.best:
                self.best = self.score
                if self.passed % 3 == 0:
                    self._save_best()
            if self.level > self._last_level:
                self._last_level = self.level
                self.level_fx = 1.0
                ev.append("lvl")

        # the bird must stay inside the opening
        if self.shield <= 0:
            cx, half_now = self.corridor_at_bird()
            if self.bird["x"] - bx_half < cx - half_now or self.bird["x"] + bx_half > cx + half_now:
                self.state = "over"
                self.over_t = 0.0
                ev.append("over")
        return ev

    # ---------- drawing ----------
    def _persp(self, y):
        """How wide the opening looks at this height: it narrows towards the distance."""
        t = y / max(1.0, self.H - 1.0)
        tb = BIRD_Y
        if t < tb:
            return 0.34 + 0.66 * (t / tb)
        return 1.0 - 0.06 * ((t - tb) / max(1e-6, 1.0 - tb))

    def _persp_c(self, y):
        """And how much its meander converges towards the distance."""
        t = y / max(1.0, self.H - 1.0)
        tb = BIRD_Y
        if t < tb:
            return 0.30 + 0.70 * (t / tb)
        return 1.0 + 0.10 * ((t - tb) / max(1e-6, 1.0 - tb))

    def _sprite(self, img, w_px, tint=None, rot=0):
        if img is None:
            return None
        key = (id(img), int(w_px), tint, rot)
        cache = getattr(self, "_spr_cache", None)
        if cache is None:
            cache = self._spr_cache = {}
        hit = cache.get(key)
        if hit is not None:
            return hit
        w0, h0 = img.get_size()
        w1 = max(2, int(w_px))
        h1 = max(2, int(h0 * w1 / float(w0)))
        out = pygame.transform.smoothscale(img, (w1, h1))
        if rot:
            out = pygame.transform.rotozoom(out, rot, 1.0)
        if tint:
            over = pygame.Surface(out.get_size(), pygame.SRCALPHA)
            over.fill(tint)
            out.blit(over, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        if len(cache) > 90:
            cache.clear()
        cache[key] = out
        return out

    def _walls(self, surf):
        band = self._band
        rock = self._rock_L
        if rock is None:
            return
        th = max(band * 2, self._tile_h)
        off = int(self.scroll * self.k)
        for y in range(0, self.H, band):
            sy = self.scroll + (y / self.k)
            cx, half = self.corridor(sy)
            p = self._persp(y)
            pc = self._persp_c(y)
            cxs = WORLD_W / 2 + (cx - WORLD_W / 2) * pc
            hs = half * p
            lw = self._px(cxs - hs)
            rx = self._px(cxs + hs)
            src = (off + y) % th
            if lw > 0:
                surf.blit(rock, (0, y), pygame.Rect(0, src, min(lw, self.W), band))
                surf.blit(self._rim, (lw - self._sh_in.get_width() - self._rim.get_width(), y))
                surf.blit(self._sh_in, (lw - self._sh_in.get_width(), y))
                surf.blit(self._sh_bl, (lw, y))
            if rx < self.W:
                w = self.W - rx
                surf.blit(self._rock_R, (rx, y), pygame.Rect(self.W - w, (src + th // 3) % th, w, band))
                surf.blit(self._rim_r, (rx + self._sh_in_r.get_width(), y))
                surf.blit(self._sh_in_r, (rx, y))
                surf.blit(self._sh_bl_r, (rx - self._sh_bl_r.get_width(), y))

    def draw(self, surf):
        if self._bg is not None:
            surf.blit(self._bg, (0, 0))
        else:
            surf.fill(SKY_TOP)
        self._walls(surf)
        # the distance fogs over, the near canyon stays clear
        surf.blit(self._haze, (0, 0))
        # the falcon, with its own soft shadow so it reads as being inside the canyon
        gy = self._px(BIRD_Y * self.Hw)
        rot = max(-13.0, min(13.0, -self.bird["vx"] / BIRD_SPEED * 11.0))
        sp = self._sprite(self.img_bird, self._px(BIRD_W), rot=int(round(rot / 3.0)) * 3)
        if sp:
            bob = int(math.sin(self.t * 3.4) * self._px(7))
            x = self._px(self.bird["x"]) - sp.get_width() // 2
            y = gy - sp.get_height() // 2 + bob
            sh = self._bird_shadow
            if sh is not None:
                surf.blit(sh, (self._px(self.bird["x"]) - sh.get_width() // 2 + self._px(8),
                               gy + int(sp.get_height() * 0.46) + bob // 2))
            surf.blit(sp, (x, y))
            if self.shield > 0:
                g = L.make_glow((255, 210, 120), self._px(190), 0.9, 2.0)
                surf.blit(g, (self._px(self.bird["x"]) - g.get_width() // 2,
                              gy - g.get_height() // 2),
                          special_flags=pygame.BLEND_RGB_ADD)
        if self.level_fx > 0:
            tint = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
            tint.fill((255, 176, 92, int(42 * self.level_fx)))
            surf.blit(tint, (0, 0))
        if self.flash > 0:
            tint = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
            tint.fill((255, 232, 200, int(58 * self.flash / 0.35)))
            surf.blit(tint, (0, 0))
        self._hud(surf)
        if self.state == "over":
            self._game_over(surf)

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
        self._pill(surf, "%.1f" % (self.speed / 100.0), self.f_speed, ORANGE, left=True)
        self._pill(surf, "BEST {:,}".format(self.best), self.f_lat_small, (92, 72, 40),
                   left=True, top=54)

    def _game_over(self, surf):
        veil = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
        veil.fill((0, 0, 0, 200))
        surf.blit(veil, (0, 0))
        t1 = self.f_over.render("Game Over!", True, NEON)
        surf.blit(t1, (self.W // 2 - t1.get_width() // 2, int(self.H * 0.42)))
        t2 = self.f_head.render(L.ar("نقاطك: %d" % self.score), True, WHITE)
        surf.blit(t2, (self.W // 2 - t2.get_width() // 2,
                       int(self.H * 0.42) + t1.get_height() + self._px(30)))
