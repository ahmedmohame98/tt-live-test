"""صقر — a falcon flying up a slot canyon.

Built here, not a copy of a ready game: a real cut-out falcon, a real rock photograph for
the canyon walls, a real canyon photograph behind it, the same hud and difficulty curve the
owner approved for the dinosaur, and gifts that steer the bird.

The canyon is a corridor: its centre meanders with a smooth curve of the distance flown and
its half width shrinks as the level climbs, so the walls close in the longer the run lasts.
The bird holds a fixed height on the screen and the canyon scrolls down past it.
"""
import json
import math
import os
import random

import pygame

import live_scene as L

ASSETS = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets"))
BEST_FILE = os.path.join(ASSETS, "..", "logs", "best_score.json")

WORLD_W = 760.0
BIRD_Y = 0.66                 # where the bird sits, as a share of the height
BIRD_W = 178.0
BIRD_SPEED = 430.0            # how fast it slides sideways, world units a second

BASE_SPEED = 250.0            # canyon scroll, world units a second
MAX_SPEED = 480.0
HALF_START = 190.0            # half the width of the opening
HALF_MIN = 108.0
DIST_PER_POINT = 800.0         # world units flown for one score step
DIST_PER_LEVEL = 7500.0
MAX_LEVEL = 12

NEON = (231, 76, 60)
NEON_DARK = (192, 57, 43)
WHITE = (255, 255, 255)
ORANGE = (230, 126, 34)
SKY_TOP = (122, 148, 176)


def _img(name):
    try:
        surf = pygame.image.load(os.path.join(ASSETS, name))
        try:
            return surf.convert_alpha()
        except Exception:
            return surf
    except Exception:
        return None


class Falcon:
    name = "falcon"
    title = "صقر"

    def __init__(self, w, h, rng=None):
        self.W, self.H = w, h
        self.rng = rng or random.Random()
        self.k = self.W / WORLD_W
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
        self.img_bird = _img("falcon.png")
        self.img_rock = _img("rock.jpg")
        self._spr_cache = {}
        self._bg_comp = None
        try:
            bg = pygame.image.load(os.path.join(ASSETS, "canyon_bg.jpg"))
            far = pygame.image.load(os.path.join(ASSETS, "canyon_far.jpg"))
            bg = pygame.transform.smoothscale(bg, (self.W, self.H))
            far = pygame.transform.smoothscale(far, (self.W, self.H))
            comp = far.copy()
            mask = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
            for x in range(self.W):
                t = abs(x / max(1, self.W - 1) - 0.5) * 2.0
                mask.fill((255, 255, 255, int(255 * max(0.0, t - 0.30) / 0.70)), (x, 0, 1, self.H))
            bg.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            comp.blit(bg, (0, 0))
            light = pygame.Surface((1, self.H), pygame.SRCALPHA)
            for y in range(self.H):
                t = y / max(1, self.H - 1)
                a = int(120 * max(0.0, 1.0 - t / 0.55) ** 1.3)
                light.set_at((0, y), (8, 10, 20, a))
            comp.blit(pygame.transform.scale(light, (self.W, self.H)), (0, 0))
            self._bg_comp = comp
        except Exception:
            self._bg_comp = None
        # the rock, already scaled to the screen so a slice costs one blit
        if self.img_rock is not None:
            self._rock = pygame.transform.smoothscale(self.img_rock, (self.W, self.H))
            # a mirrored copy makes the texture tile without a seam when it scrolls
            band = max(8, self._px(9))
            tile_h = self.H - band
            tile = pygame.Surface((self.W, tile_h * 2))
            tile.blit(self._rock, (0, 0))
            tile.blit(pygame.transform.flip(self._rock, False, True), (0, tile_h))
            self._rock_tile = tile
            self._rock_tile_h = tile_h * 2
        else:
            self._rock = None
            self._rock_tile = None
        f = lambda size, bold=False: pygame.font.Font(L.F_ARB if bold else L.F_AR, max(12, int(size * self.k)))
        fl = lambda size: pygame.font.Font(L.F_LAT, max(12, int(size * self.k)))
        self.f_score = fl(26)
        self.f_score_big = fl(32)
        self.f_speed = fl(19)
        self.f_lat_small = fl(17)
        self.f_small = f(14)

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
        half = max(HALF_MIN, HALF_START - 7.5 * lv)
        points = int(round(10 * (1 + 0.25 * lv)))
        return speed, half, points

    # ---------- the canyon ----------
    def corridor(self, sy):
        """Centre and half width of the opening at a given distance up the canyon."""
        _, half, _ = self._curve()
        sway = 118.0 * math.sin(sy / 430.0) + 52.0 * math.sin(sy / 173.0 + 1.7)
        room = WORLD_W / 2 - half - 30.0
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
            if self.over_t > 2.2:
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
    def _px(self, v):
        return int(round(v * self.k))

    def _pill(self, surf, text, font, color, right=None, left=None, top=10):
        pad = self._px(15)
        su = font.render(text, True, color)
        w, h = su.get_width() + pad * 2, su.get_height() + self._px(8)
        x = (self.W - w - self._px(10)) if right else self._px(10)
        y = self._px(top)
        box = L.panel((w, h), (255, 255, 255, 235), (255, 255, 255, 60), self._px(20), max(1, self._px(1)))
        surf.blit(box, (x, y))
        surf.blit(su, (x + pad, y + self._px(4)))

    def _sprite(self, img, w_px, tint=None):
        if img is None:
            return None
        key = (id(img), int(w_px), tint)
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
        if tint:
            over = pygame.Surface((w1, h1), pygame.SRCALPHA)
            over.fill(tint)
            out.blit(over, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        if len(cache) > 60:
            cache.clear()
        cache[key] = out
        return out

    def draw(self, surf):
        if self._bg_comp is not None:
            surf.blit(self._bg_comp, (0, 0))
        else:
            surf.fill(SKY_TOP)
        # the canyon walls: horizontal slices of the real rock photograph, each one as wide
        # as the opening at that height, so the corridor is rock with an irregular edge
        band = max(8, self._px(9))
        rock = self._rock_tile
        if rock is not None:
            for y in range(0, self.H, band):
                sy = self.scroll + y / self.k
                cx, half = self.corridor(sy)
                lw = self._px(cx - half)
                rx = self._px(cx + half)
                src = (y + int(self.scroll * 0.35)) % max(1, self._rock_tile_h - band)
                if lw > 0:
                    surf.blit(self._rock_tile, (0, y), pygame.Rect(0, src, lw, band))
                if rx < self.W:
                    surf.blit(self._rock_tile, (rx, y), pygame.Rect(rx, (src + band) % max(1, self._rock_tile_h - band), self.W - rx, band))
            # a lit lip along each wall edge
            for y in range(0, self.H, band):
                sy = self.scroll + y / self.k
                cx, half = self.corridor(sy)
                lw = self._px(cx - half)
                rx = self._px(cx + half)
                pygame.draw.rect(surf, (236, 186, 138), (lw - max(2, self._px(4)), y, max(2, self._px(4)), band))
                pygame.draw.rect(surf, (236, 186, 138), (rx, y, max(2, self._px(4)), band))
        # the falcon
        gy = self._px(BIRD_Y * self.Hw)
        sp = self._sprite(self.img_bird, self._px(BIRD_W))
        if sp:
            x = self._px(self.bird["x"]) - sp.get_width() // 2
            y = gy - sp.get_height() // 2 + int(math.sin(self.t * 3.4) * self._px(6))
            sh = pygame.Surface((sp.get_width() // 3, self._px(12)), pygame.SRCALPHA)
            pygame.draw.ellipse(sh, (20, 12, 8, 45), sh.get_rect())
            surf.blit(sh, (self._px(self.bird["x"]) - sh.get_width() // 2, gy + sp.get_height() // 3))
            surf.blit(sp, (x, y))
            if self.shield > 0:
                g = L.make_glow((255, 210, 120), self._px(150), 0.9, 2.0)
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

    def _hud(self, surf):
        fs = self.f_score_big if self.pulse > 0.45 else self.f_score
        self._pill(surf, "{:,}".format(self.score), fs, (30, 30, 30), right=True)
        lv_col = NEON_DARK if self.level_fx <= 0 else (200, 60, 40)
        self._pill(surf, "LV %d" % self.level, self.f_speed, lv_col, right=True, top=54)
        self._pill(surf, "%.1f" % (self.speed / 100.0), self.f_speed, ORANGE, left=True)
        self._pill(surf, "BEST {:,}".format(self.best), self.f_lat_small, (92, 72, 40),
                   left=True, top=54)
