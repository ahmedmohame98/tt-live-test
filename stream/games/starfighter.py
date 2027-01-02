"""حرب النجوم — a realistic space battle on the vertical screen.

Everything that is a picture is a file in assets/space/, nothing is drawn by hand: the A-Wing
the player flies, the TIE fighters and the saucers, the nebula behind them, the shields, all
of it. The look is built from those pictures plus light: an additive bloom pass over each
sprite, engine and laser glow, sparks on impact, and a clean explosion. There is no 3D on the
processor; the frame is a handful of blits so it holds 30 fps.

Every size is a fraction of the screen, so the same code is clean at 1080p, 1440p or 4K. The
drawing is split into layers (background, enemies, shots, effects, interface) so one can be
improved without touching the others. Knobs live in assets/space/gfx.json. If an image is
missing the game draws a simple shape instead of falling over.
"""
import json
import math
import os
import random

import pygame

import live_scene as L

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.normpath(os.path.join(HERE, "..", "assets"))
SPACE = os.path.join(ASSETS, "space")
BEST_FILE = os.path.join(ASSETS, "..", "logs", "best_score.json")
GFX_FILE = os.path.join(SPACE, "gfx.json")

DEFAULT_GFX = {
    "glow": 1.0,            # how strong the bloom around a ship is
    "star_density": 150,    # stars in the field
    "explosion": 1.0,       # sparks per explosion
    "trail": 1.0,           # engine trail strength
    "shake": 1.0,           # screen shake on a hit
    "bg_dim": 0.72,         # how far the nebula is pushed back
    "bullet_glow": 1.0,
}

WHITE = (255, 255, 255)
GREEN = (126, 240, 96)
PINK = (255, 96, 178)
ROW_TINT = [(255, 110, 110), (255, 150, 225), (195, 155, 255), (150, 255, 175), (145, 240, 255)]
CYAN = (120, 226, 255)
ORANGE = (255, 176, 80)

ROWS = 5
COLS = 7
ROW_POINTS = [60, 45, 35, 25, 15]
MAX_WAVE = 14

EVOLVE_AT = [0, 400, 1100, 2000, 3200]      # score that unlocks ship levels 1..5
SHIP_NAMES = ["A-Wing", "A-Wing twin", "A-Wing shielded", "A-Wing interceptor", "A-Wing nova"]


def _load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        out = dict(default)
        out.update(d or {})
        return out
    except Exception:
        return dict(default)


class Starfighter:
    GAME_VOICE = True          # this game's events may speak (see live_run.GAME_CLIP)
    name = "starfighter"
    title = "حرب النجوم"

    def __init__(self, w, h, rng=None):
        self.W, self.H = w, h
        self.rng = rng or random.Random(17)
        self.gfx = _load_json(GFX_FILE, DEFAULT_GFX)
        self._layout()
        self.reset()

    # ---------- assets ----------
    def _img(self, name, w=None, h=None):
        """Load a picture once and scale it; a missing or broken file returns None so the
        game falls back to a simple shape instead of crashing."""
        key = (name, w, h)
        if key in self._cache:
            return self._cache[key]
        try:
            s = pygame.image.load(os.path.join(SPACE, name)).convert_alpha()
            if w and h:
                s = pygame.transform.smoothscale(s, (max(2, int(w)), max(2, int(h))))
            elif w:
                s = pygame.transform.smoothscale(s, (max(2, int(w)), max(2, int(s.get_height() * w / s.get_width()))))
        except Exception:
            s = None
        self._cache[key] = s
        return s

    def _bloom(self, surf, pos, strength=1.0):
        """An additive halo behind a sprite: the same picture, scaled down and back up so it
        goes soft, added on top. This is where the 'glow' comes from."""
        g = self.gfx.get("glow", 1.0) * strength
        if g <= 0.01 or surf is None:
            return
        w, h = surf.get_size()
        if (w, h) not in self._glow_cache:
            # the picture is multiplied by its own transparency first, so the empty part of the
            # rectangle adds nothing; then it is shrunk and blown back up to go soft
            try:
                rgb = pygame.surfarray.array3d(surf).astype("float32")
                al = pygame.surfarray.array_alpha(surf).astype("float32") / 255.0
                rgb *= al[:, :, None]
                flat = pygame.surfarray.make_surface(rgb.astype("uint8"))
            except Exception:
                flat = surf.copy()
            small = pygame.transform.smoothscale(flat, (max(2, w // 5), max(2, h // 5)))
            big = pygame.transform.smoothscale(small, (int(w * 1.7), int(h * 1.7)))
            k = max(0.0, min(1.0, g * 0.55))
            big.fill((int(255 * k), int(255 * k), int(255 * k)), special_flags=pygame.BLEND_RGB_MULT)
            self._glow_cache[(w, h)] = big
        return self._glow_cache[(w, h)]

    def _layout(self):
        self.k = self.W / 760.0
        self.Hu = self.H / self.k
        self._cache = {}
        self._glow_cache = {}
        self._tint_cache = {}
        self.layers = {}
        fl = lambda size: pygame.font.Font(L.F_LAT, max(12, int(size * self.k)))
        fa = lambda size, bold=False: pygame.font.Font(L.F_ARB if bold else L.F_AR, max(12, int(size * self.k)))
        self.f_label = fl(26)
        self.f_big = fl(58)
        self.f_small = fl(21)
        self.f_over = fl(54)
        self.f_head = fa(30, True)
        self._build_bg()

    def _px(self, v):
        return int(round(v * self.k))

    # ---------- background ----------
    def _build_bg(self):
        """The nebula, pushed back and dimmed, plus a star field that scrolls in two layers."""
        self._bg = None
        try:
            im = pygame.image.load(os.path.join(SPACE, "bg_deep.jpg")).convert()
            sw, sh = im.get_size()
            scale = max(self.W / float(sw), self.H / float(sh))
            im = pygame.transform.smoothscale(im, (int(sw * scale), int(sh * scale)))
            dim = self.gfx.get("bg_dim", 0.72)
            im.fill((int(255 * dim), int(255 * dim), int(255 * dim)), special_flags=pygame.BLEND_RGB_MULT)
            # a dark planet far behind the battle, so the eye has depth to rest on
            try:
                if self.gfx.get("planet", 1.0) > 0:
                    cx, cy = int(self.W * 0.26), int(self.H * 0.46)
                    R = int(self.W * 0.30)
                    for i in range(48, 0, -1):
                        f = i / 48.0
                        pygame.draw.circle(self._bg_full, (int(16 + 18 * f), int(22 + 22 * f), int(38 + 30 * f)),
                                           (cx, cy), max(1, int(R * f)))
                    pygame.draw.circle(self._bg_full, (96, 126, 168), (cx, cy), R, max(2, int(R * 0.015)))
            except Exception:
                pass
            self._bg_full = im
        except Exception:
            self._bg_full = None
        rng = random.Random(99)
        n = int(self.gfx.get("star_density", 150))
        self._stars = []
        for _ in range(n):
            self._stars.append([rng.random(), rng.random(), rng.choice([1, 1, 1, 2, 2, 3]),
                                rng.uniform(0.15, 0.9), rng.randrange(60, 200)])
        self._star_off = 0.0
        self._star_off2 = 0.0

    def _draw_bg(self, surf, dt):
        if self._bg_full is not None:
            bw, bh = self._bg_full.get_size()
            surf.blit(self._bg_full, ((self.W - bw) // 2, (self.H - bh) // 2))
        else:
            surf.fill((8, 10, 26))
        self._star_off = (self._star_off + dt * 14.0) % self.H
        self._star_off2 = (self._star_off2 + dt * 40.0) % self.H
        for x, y, r, a, sp in self._stars:
            yy = (y * self.H + (self._star_off2 if sp > 130 else self._star_off)) % self.H
            px, py = int(x * self.W), int(yy)
            c = (int(180 + 70 * a), int(190 + 60 * a), 255)
            pygame.draw.circle(surf, c, (px, py), r)

    # ---------- state ----------
    def reset(self):
        self.state = "run"
        self.t = 0.0
        self.wave = 1
        self.score = 0
        self.best = self._load_best()
        self.pulse = 0.0
        self.wave_fx = 0.0
        self.flash = 0.0
        self.over_t = 0.0
        self.shake = 0.0
        self.lives = 3
        self.shield = 0
        self.rapid_t = 0.0
        self.events = []
        self.parts = []
        self.pops = []
        self.shots = []
        self.bombs = []
        self.ship = {"x": 380.0, "vx": 0.0}
        self.dodge_dir = 0
        self.dodge_t = 0.0
        self.fire_cd = 0.0
        self._said_record = False
        self._ship_lv = 1
        self._new_wave(first=True)

    def _new_wave(self, first=False):
        self.wave = 1 if first else min(MAX_WAVE, self.wave + 1)
        self.dirx = 1
        self.base_speed = 20.0 + 7.0 * (self.wave - 1)
        self.bomb_speed = 135.0 + 11.0 * (self.wave - 1)
        self.bomb_rate = 1.15 - 0.05 * (self.wave - 1)
        self.drop = 10.0 + 1.2 * (self.wave - 1)
        self.hp_max = 1 if self.wave < 4 else (2 if self.wave < 7 else 3)
        self.top = self.Hu * 0.28 + min(90.0, 8.0 * (self.wave - 1))
        self.form_x = self.W_units() * 0.10
        self.alive = [[True] * COLS for _ in range(ROWS)]
        self.hp = [[self.hp_max] * COLS for _ in range(ROWS)]
        self.hitfx = [[0.0] * COLS for _ in range(ROWS)]
        self.bomb_cd = 1.1
        self.fire_cd = 0.0
        self.bombs = []
        self.shots = []
        self._make_shields()

    def W_units(self):
        return 760.0

    def _make_shields(self):
        self.shields = []
        for i in range(4):
            cx = 760.0 * (0.155 + 0.23 * i)
            self.shields.append({"x": cx, "y": self.Hu * 0.60, "hp": 8, "fx": 0.0})

    # ---------- best ----------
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

    # ---------- evolution ----------
    def ship_level(self):
        lv = 1
        for i, need in enumerate(EVOLVE_AT):
            if self.score >= need:
                lv = i + 1
        return min(5, lv)

    def enemy_kind(self, row):
        """The fleet changes as the waves go up: saucers first, then the big discs, then the
        armoured fighters."""
        if self.wave >= 6 and row == 0:
            return "tie"
        if self.wave >= 3 and row <= 1:
            return "ufo"
        return "saucer"

    # ---------- gift hooks ----------
    def pause_for_control(self, seconds=15.0):
        self.rapid_t = max(self.rapid_t, min(6.0, seconds * 0.4))

    def pick_action(self, n):
        """1 = power, 2 = shield, 3 = nova."""
        if n == 1:
            self.rapid_t = 12.0
            self.score += 60
            self.flash = 0.3
        elif n == 2:
            self.shield = 1
        elif n == 3:
            self._nova()
        else:
            return False
        self.events.append({1: "gp", 2: "gs", 3: "gn"}.get(n, "gp"))
        return True

    def gift_drop(self):
        self.rapid_t = max(self.rapid_t, 8.0)
        self.events.append("gp")

    def gift_clear(self):
        self.shield = 1
        self._nova()
        self.events.append("gs")

    def chaos(self, seconds=30.0):
        self.rapid_t = max(self.rapid_t, min(10.0, seconds * 0.3))
        self.events.append("gn")

    def _nova(self):
        self.flash = 0.5
        self.shake = 1.0
        for c in range(COLS):
            r = self.lowest_in_col(c)
            if r is not None:
                self.alive[r][c] = False
                self.score += ROW_POINTS[r]
                x, y, w, h = self.alien_box(r, c)
                self._boom(x + w / 2, y + h / 2, 1.0)
        self._update_best()

    def _update_best(self):
        if self.score > self.best:
            if not getattr(self, "_said_record", False):
                self._said_record = True
                self.events.append("rc")
            self.best = self.score
            if int(self.score) % 200 < 30:
                self._save_best()

    # ---------- formation geometry ----------
    def col_gap(self):
        return 760.0 * 0.86 / COLS

    def row_gap(self):
        return self.Hu * 0.058

    def alien_size(self, row):
        kind = self.enemy_kind(row)
        w = {"tie": 0.105, "saucer": 0.100, "ufo": 0.105}[kind]
        return 760.0 * w

    def alien_box(self, row, col):
        w = self.alien_size(row)
        cx = self.form_x + col * self.col_gap() + self.col_gap() / 2.0
        return cx - w / 2.0, self.top + row * self.row_gap(), w, w * 0.55

    def lowest_in_col(self, c):
        for r in range(ROWS - 1, -1, -1):
            if self.alive[r][c]:
                return r
        return None

    def alive_count(self):
        return sum(1 for r in range(ROWS) for c in range(COLS) if self.alive[r][c])

    # ---------- effects ----------
    def _boom(self, x, y, scale=1.0):
        n = int(10 * scale * self.gfx.get("explosion", 1.0))
        for _ in range(n):
            a = self.rng.uniform(0, math.tau)
            sp = self.rng.uniform(40, 260) * scale
            self.parts.append({"x": x, "y": y, "vx": math.cos(a) * sp, "vy": math.sin(a) * sp,
                               "t": self.rng.uniform(0.25, 0.6), "life": 0.6,
                               "c": self.rng.choice([(255, 230, 160), (255, 170, 90), (255, 120, 60), (255, 255, 255)])})
        self.parts.append({"x": x, "y": y, "vx": 0, "vy": 0, "t": 0.28, "life": 0.28,
                           "c": (255, 240, 200), "flash": True})

    # ---------- update ----------
    def update(self, dt):
        ev = self.events
        self.events = []
        self.t += dt
        for key, rate in (("pulse", 3.2), ("wave_fx", 1.6), ("flash", 2.6), ("shake", 3.0)):
            if getattr(self, key) > 0:
                setattr(self, key, max(0.0, getattr(self, key) - dt * rate))
        if self.rapid_t > 0:
            self.rapid_t = max(0.0, self.rapid_t - dt)
        for p in self.parts:
            p["t"] -= dt
            p["x"] += p["vx"] * dt
            p["y"] += p["vy"] * dt
            p["vx"] *= 0.94
            p["vy"] *= 0.94
        self.parts = [p for p in self.parts if p["t"] > 0]
        for p in self.pops:
            p["t"] -= dt
        self.pops = [p for p in self.pops if p["t"] > 0]
        for s2 in self.shields:
            if s2.get("fx", 0.0) > 0:
                s2["fx"] = max(0.0, s2["fx"] - dt)
        for r in range(ROWS):
            for c in range(COLS):
                if self.hitfx[r][c] > 0:
                    self.hitfx[r][c] = max(0.0, self.hitfx[r][c] - dt * 4.0)

        if self.state == "over":
            self.over_t += dt
            if self.over_t > 2.6:
                self.reset()
            return ev

        n = self.alive_count()
        if n == 0:
            self._new_wave()
            self.wave_fx = 1.0
            ev.append("lvl")
            return ev

        # the formation
        speed = self.base_speed * (1.0 + 1.8 * (1.0 - n / float(ROWS * COLS)))
        self.form_x += self.dirx * speed * dt
        fw = (COLS - 1) * self.col_gap() + self.alien_size(0)
        if self.form_x + fw > 760.0 * 0.97:
            self.form_x = 760.0 * 0.97 - fw
            self.dirx = -1
            self.top += self.drop
        elif self.form_x < 760.0 * 0.03:
            self.form_x = 760.0 * 0.03
            self.dirx = 1
            self.top += self.drop
        self.top += dt * (0.5 + 0.16 * self.wave)

        # the ship
        threat = self._threat()
        target = self._target()
        if self.dodge_t > 0:
            self.dodge_t -= dt
        if threat is not None:
            _, tb = threat
            side = 1.0 if tb["x"] <= self.ship["x"] else -1.0
            if self.ship["x"] < 760.0 * 0.12:
                side = 1.0
            elif self.ship["x"] > 760.0 * 0.88:
                side = -1.0
            want = tb["x"] + side * 200.0
        elif target is not None:
            want = target
        else:
            want = self.ship["x"]
        want = max(760.0 * 0.06, min(760.0 * 0.94, want))
        d = want - self.ship["x"]
        step = max(-1.0, min(1.0, d / 24.0)) * (400.0 + 12.0 * self.wave)
        self.ship["vx"] += (step - self.ship["vx"]) * min(1.0, dt * 12.0)
        self.ship["x"] += self.ship["vx"] * dt
        self.ship["x"] = max(760.0 * 0.06, min(760.0 * 0.94, self.ship["x"]))

        # fire
        self.fire_cd -= dt
        if self.fire_cd <= 0 and target is not None and abs(target - self.ship["x"]) < 30:
            lv = self.ship_level()
            y = self._ship_y() - 26
            self.shots.append({"x": self.ship["x"], "y": y})
            if lv >= 2:
                self.shots.append({"x": self.ship["x"] - 13, "y": y + 4})
                self.shots.append({"x": self.ship["x"] + 13, "y": y + 4})
            if lv >= 5:
                self.shots.append({"x": self.ship["x"] - 24, "y": y + 8})
                self.shots.append({"x": self.ship["x"] + 24, "y": y + 8})
            self.fire_cd = (0.13 if self.rapid_t > 0 else 0.26) - 0.012 * lv
            ev.append("tick")

        # enemy fire
        self.bomb_cd -= dt
        if self.bomb_cd <= 0:
            self.bomb_cd = max(0.22, self.bomb_rate - 0.35 * (1.0 - n / float(ROWS * COLS)))
            cols = [c for c in range(COLS) if self.lowest_in_col(c) is not None]
            if cols:
                c = self.rng.choice(cols)
                r = self.lowest_in_col(c)
                x, y, w, h = self.alien_box(r, c)
                self.bombs.append({"x": x + w / 2, "y": y + h, "v": self.bomb_speed})

        # shots
        keep = []
        for s in self.shots:
            s["y"] -= 1000.0 * dt
            if s["y"] < -20:
                continue
            if not self._shot_hit(s):
                keep.append(s)
        self.shots = keep

        # bombs
        sy = self._ship_y()
        keep = []
        for b in self.bombs:
            b["y"] += b["v"] * dt
            if b["y"] > self.Hu + 20:
                continue
            if self._bomb_blocked(b):
                continue
            if abs(b["x"] - self.ship["x"]) < 18 and abs(b["y"] - sy) < 20:
                if self.shield > 0:
                    self.shield = 0
                    self.flash = 0.3
                    self._boom(b["x"], b["y"], 0.6)
                    continue
                self.lives -= 1
                self._boom(self.ship["x"], sy, 1.4)
                self.shake = 1.0
                if self.lives <= 0:
                    self.state = "over"
                    self.over_t = 0.0
                    ev.append("over")
                    return ev
                self.flash = 0.4
                continue
            keep.append(b)
        self.bombs = keep

        # the formation reached the bottom: it takes the ship
        low = self.top + (ROWS - 1) * self.row_gap()
        if low > self._ship_y() - 40:
            self.state = "over"
            self.over_t = 0.0
            self.shake = 1.0
            ev.append("over")
            return ev

        lv_now = self.ship_level()
        if lv_now > getattr(self, "_ship_lv", 1):
            self._ship_lv = lv_now
            ev.append("su")
        self._update_best()
        return ev

    def _ship_y(self):
        return self.Hu * 0.85

    def _threat(self):
        """The soonest bomb that will come down through the ship's lane."""
        sy = self._ship_y()
        worst = None
        for b in self.bombs:
            dy = sy - b["y"]
            if dy < 0:
                continue
            eta = dy / max(1.0, b["v"])
            if abs(b["x"] - self.ship["x"]) < 90 and eta < 2.2:
                if worst is None or eta < worst[0]:
                    worst = (eta, b)
        return worst

    def _target(self):
        best, bestv = None, -1e9
        for c in range(COLS):
            r = self.lowest_in_col(c)
            if r is None:
                continue
            x, y, w, h = self.alien_box(r, c)
            cx = x + w / 2
            v = r * 6.0 + ROW_POINTS[r] * 0.12 - abs(cx - self.ship["x"]) / 70.0
            if v > bestv:
                bestv, best = v, cx
        return best

    def _bomb_blocked(self, bomb):
        for s in self.shields:
            if s["hp"] <= 0:
                continue
            if abs(bomb["x"] - s["x"]) < 34 and abs(bomb["y"] - s["y"]) < 26:
                s["hp"] -= 1
                s["fx"] = 0.35
                self._boom(bomb["x"], bomb["y"], 0.4)
                for _ in range(7):
                    a = self.rng.uniform(0, math.tau)
                    sp2 = self.rng.uniform(60, 220)
                    self.parts.append({"x": bomb["x"], "y": bomb["y"],
                                       "vx": math.cos(a) * sp2, "vy": math.sin(a) * sp2,
                                       "t": 0.3, "life": 0.3, "c": (150, 235, 255)})
                return True
        return False

    def _shot_hit(self, s):
        for r in range(ROWS):
            for c in range(COLS):
                if not self.alive[r][c]:
                    continue
                x, y, w, h = self.alien_box(r, c)
                if x - 6 <= s["x"] <= x + w + 6 and y <= s["y"] <= y + h:
                    self.hp[r][c] -= 1
                    if self.hp[r][c] > 0:
                        self.hitfx[r][c] = 1.0
                        self.parts.append({"x": s["x"], "y": s["y"], "vx": 0, "vy": 0, "t": 0.2,
                                           "life": 0.2, "c": (180, 240, 255), "flash": True})
                        return True
                    self.alive[r][c] = False
                    self.score += ROW_POINTS[r]
                    self.pulse = 1.0
                    self._boom(x + w / 2, y + h / 2, 1.0)
                    self.pops.append({"x": x + w / 2, "y": y, "txt": "+%d" % ROW_POINTS[r], "t": 0.7})
                    self._update_best()
                    return True
        return False

    # ---------- drawing ----------
    def draw(self, surf):
        dt = 1.0 / 30.0
        ox = oy = 0
        if self.shake > 0:
            amp = self.gfx.get("shake", 1.0) * self._px(9) * self.shake
            ox = int(self.rng.uniform(-amp, amp))
            oy = int(self.rng.uniform(-amp, amp))
        target = surf
        if ox or oy:
            target = self.layers.get("scene")
            if target is None or target.get_size() != surf.get_size():
                target = self.layers["scene"] = pygame.Surface(surf.get_size())
        # layer 1: background
        self._draw_bg(target, dt)
        # layer 2: the battle
        self._draw_shields(target)
        self._draw_enemies(target)
        self._draw_ship(target)
        self._draw_shots(target)
        # layer 3: effects, additive
        self._draw_fx(target)
        if target is not surf:
            surf.blit(target, (ox, oy))
        # layer 4: interface, never shaken
        self._hud(surf)
        if self.state == "over":
            self._game_over(surf)

    def _draw_shields(self, surf):
        """A field of light: a bright rim, faint scan lines, and it wears away as it is hit."""
        for s in self.shields:
            if s["hp"] <= 0:
                continue
            w = self._px(76)
            h = self._px(48)
            frac = max(0.0, min(1.0, s["hp"] / 8.0))
            lvl = int(frac * 3.99)
            hot = s.get("fx", 0.0) > 0
            key = ("sh", w, h, lvl, hot)
            sp = self._cache.get(key)
            if sp is None:
                sp = pygame.Surface((w, h), pygame.SRCALPHA)
                a = int(50 + 90 * frac)
                pulse = 0.85 + 0.15 * math.sin(self.t * 3.0 + s["x"])
                # a sheet of light, not an outline: filled, brightest at the skin
                pygame.draw.ellipse(sp, (46, 150, 225, int((70 + 55 * frac) * pulse)), (0, 0, w, h))
                pygame.draw.ellipse(sp, (70, 180, 240, int((45 + 40 * frac) * pulse)),
                                    (max(1, w // 12), max(1, h // 12), w - w // 6, h - h // 6))
                for k in range(1, 4):               # faint rings inside the field
                    pygame.draw.ellipse(sp, (140, 225, 255, int(a * 0.30)),
                                        (k * w // 9, k * h // 9, w - 2 * k * w // 9, h - 2 * k * h // 9), 1)
                rim = (240, 253, 255, 255) if hot else (140, 232, 255, 235)
                pygame.draw.ellipse(sp, rim, (0, 0, w, h), 3)
                if hot:                              # the whole skin lights up for a moment
                    pygame.draw.ellipse(sp, (255, 255, 255, 90), (0, 0, w, h))
                if frac < 0.85:                      # it is eaten from the rim, never the middle
                    rr = random.Random(int(s["x"]) * 7 + 3)
                    for _ in range(int((1.0 - frac) * 12)):
                        side = rr.choice((-1, 1))
                        ex = 2 if side < 0 else max(2, w - 2)
                        ey = rr.randrange(0, max(1, h))
                        pygame.draw.circle(sp, (0, 0, 0, 0), (ex, ey), rr.randrange(4, 10))
                self._cache[key] = sp
            surf.blit(sp, (self._px(s["x"]) - w // 2, self._px(s["y"]) - h // 2))

    def _draw_enemies(self, surf):
        for r in range(ROWS):
            kind = self.enemy_kind(r)
            name = {"tie": "enemy_tie.png", "saucer": "enemy_saucer.png", "ufo": "enemy_ufo.png"}[kind]
            tint = ROW_TINT[r % len(ROW_TINT)]
            for c in range(COLS):
                if not self.alive[r][c]:
                    continue
                x, y, w, h = self.alien_box(r, c)
                px = self._px(x)
                py = self._px(y)
                pw = self._px(w)
                ph = max(2, self._px(h))
                base = self._img(name, pw)          # width only: the ship keeps its own shape
                key = (name, pw, r)
                sp = self._tint_cache.get(key)
                if sp is None:
                    if base is not None:
                        sp = base.copy()
                        sp.fill(tint, special_flags=pygame.BLEND_RGB_MULT)
                    self._tint_cache[key] = sp
                if sp is not None:
                    py = py + (ph - sp.get_height()) // 2
                if sp is not None:
                    g = self._bloom(sp, (px, py), 0.8)
                    if g is not None:
                        surf.blit(g, (px - (g.get_width() - sp.get_width()) // 2,
                                      py - (g.get_height() - sp.get_height()) // 2),
                                  special_flags=pygame.BLEND_RGB_ADD)
                    if self.hitfx[r][c] > 0:
                        sp = sp.copy()
                        sp.fill((90, 60, 60), special_flags=pygame.BLEND_RGB_ADD)
                    surf.blit(sp, (px, py))
                else:
                    pygame.draw.polygon(surf, (220, 90, 90),
                                        [(px, py + ph), (px + pw // 2, py), (px + pw, py + ph)])
                if self.hp[r][c] > 1:
                    for i in range(self.hp[r][c]):
                        pygame.draw.circle(surf, CYAN, (px + 4 + i * 7, py - 6), 2)

    def _draw_ship(self, surf):
        if self.state == "over" and self.over_t > 0.25:
            return
        lv = self.ship_level()
        x = self._px(self.ship["x"])
        y = self._px(self._ship_y())
        w = self._px(760.0 * 0.125 + 760.0 * 0.005 * lv)
        h = int(w * 3.1)
        sp = self._img("player.png", w, h)
        if sp is None:
            pygame.draw.polygon(surf, (200, 220, 255), [(x, y - h // 2), (x - w // 2, y + h // 2), (x + w // 2, y + h // 2)])
            return
        # engine trail
        tr = self.gfx.get("trail", 1.0)
        if tr > 0:
            for i in range(3):
                len_ = self._px(26 + 10 * i + (10 if self.rapid_t > 0 else 0))
                a = int((60 - 12 * i) * tr)
                if a <= 0:
                    continue
                col = (120 + 40 * i, 190 + 20 * i, 255)
                pygame.draw.ellipse(surf, col, (x - self._px(6 - i), y + h // 2 - self._px(6), self._px(12 - 2 * i), len_))
        g = self._bloom(sp, (x, y), 1.0)
        if g is not None:
            surf.blit(g, (x - g.get_width() // 2, y - g.get_height() // 2), special_flags=pygame.BLEND_RGB_ADD)
        surf.blit(sp, (x - sp.get_width() // 2, y - sp.get_height() // 2))
        # the evolution is visible on the hull
        if lv >= 2:
            for dx in (-1, 1):
                bx = x + dx * self._px(10)
                pygame.draw.circle(surf, (255, 240, 190), (bx, y - self._px(10)), max(2, self._px(3)))
                pygame.draw.circle(surf, (255, 200, 120), (bx, y - self._px(10)), max(1, self._px(1)))
        if lv >= 3:
            rad = self._px(34 + 3 * math.sin(self.t * 4))
            pygame.draw.ellipse(surf, (90, 200, 255), (x - rad, y - rad, rad * 2, int(rad * 1.6)), max(2, self._px(2)))
        if lv >= 5:
            pygame.draw.circle(surf, (200, 140, 255), (x, y), self._px(10))
        if self.shield > 0:
            rad = self._px(46 + 4 * math.sin(self.t * 6))
            pygame.draw.circle(surf, (120, 230, 255), (x, y), rad, max(2, self._px(3)))

    def _draw_shots(self, surf):
        for s in self.shots:
            x, y = self._px(s["x"]), self._px(s["y"])
            col = (200, 240, 255)
            pygame.draw.rect(surf, col, (x - self._px(2), y - self._px(14), self._px(4), self._px(20)))
            pygame.draw.rect(surf, WHITE, (x - self._px(1), y - self._px(10), self._px(2), self._px(12)))
        for b in self.bombs:
            x, y = self._px(b["x"]), self._px(b["y"])
            pygame.draw.ellipse(surf, (255, 120, 90), (x - self._px(3), y - self._px(3), self._px(6), self._px(14)))
            pygame.draw.ellipse(surf, (255, 220, 160), (x - self._px(1), y, self._px(2), self._px(8)))

    def _draw_fx(self, surf):
        for p in self.parts:
            a = max(0.0, min(1.0, p["t"] / max(0.01, p["life"])))
            x, y = self._px(p["x"]), self._px(p["y"])
            if p.get("flash"):
                r = self._px(10 + 16 * (1 - a))
                g = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
                pygame.draw.circle(g, (255, 230, 180, int(110 * a)), (r, r), r)
                surf.blit(g, (x - r, y - r), special_flags=pygame.BLEND_RGB_ADD)
            else:
                r = max(1, int(self._px(3) * a) + 1)
                pygame.draw.circle(surf, p["c"], (x, y), r)
        for p in self.pops:
            a = max(0.0, min(1.0, p["t"]))
            su = self.f_small.render(p["txt"], True, (220, 240, 255))
            su.set_alpha(int(255 * a))
            surf.blit(su, (self._px(p["x"]) - su.get_width() // 2,
                           self._px(p["y"]) - int((1.0 - p["t"]) * self._px(30))))
        if self.flash > 0:
            f = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
            f.fill((255, 240, 210, int(80 * self.flash)))
            surf.blit(f, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
        if self.wave_fx > 0:
            f = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
            f.fill((60, 130, 255, int(40 * self.wave_fx)))
            surf.blit(f, (0, 0))

    def _glow_text(self, surf, txt, font, color, x, y):
        base = font.render(txt, True, color)
        try:
            base = base.convert_alpha()
        except Exception:
            pass
        w, h = base.get_size()
        small = pygame.transform.smoothscale(base, (max(1, w // 5), max(1, h // 5)))
        glow = pygame.transform.smoothscale(small, (w, h))
        glow2 = pygame.transform.smoothscale(glow, (int(w * 1.5), int(h * 1.5)))
        surf.blit(glow2, (x - (glow2.get_width() - w) // 2, y - (glow2.get_height() - h) // 2))
        surf.blit(base, (x, y))
        return w

    def _hud(self, surf):
        m = self._px(26)
        y0 = self._px(20)
        lab = self.f_label.render("SCORE", True, (226, 232, 248))
        surf.blit(lab, (m, y0))
        col = (150, 255, 190) if self.pulse > 0.5 else GREEN
        self._glow_text(surf, "{:,}".format(self.score), self.f_big, col, m, y0 + lab.get_height() + self._px(30))
        best = self.f_small.render("BEST {:,}".format(self.best), True, (140, 200, 150))
        surf.blit(best, (m, y0 + lab.get_height() + self._px(58) + self.f_big.get_height()))
        lab2 = self.f_label.render("WAVE", True, (226, 232, 248))
        surf.blit(lab2, (self.W - m - lab2.get_width(), y0))
        wv = str(self.wave)
        self._glow_text(surf, wv, self.f_big, PINK, self.W - m - self.f_big.size(wv)[0],
                        y0 + lab2.get_height() + self._px(2))
        # the evolution, on screen where it can be seen
        lv = self.ship_level()
        tag = self.f_small.render(SHIP_NAMES[lv - 1], True, (150, 210, 250))
        surf.blit(tag, (self.W - m - tag.get_width(), y0 + lab2.get_height() + self._px(6) + self.f_big.get_height()))
        for i in range(lv):
            pygame.draw.circle(surf, (120, 230, 255), (m + 5 + i * 13, self.H - self._px(16)), self._px(4))
        lives = self.f_small.render("x%d" % max(0, self.lives), True, (220, 230, 250))
        surf.blit(lives, (m + self._px(6) + lv * 13, self.H - self._px(24)))

    def _game_over(self, surf):
        veil = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
        veil.fill((0, 0, 0, 200))
        surf.blit(veil, (0, 0))
        t1 = self.f_over.render("Game Over!", True, (255, 96, 120))
        surf.blit(t1, (self.W // 2 - t1.get_width() // 2, int(self.H * 0.40)))
        t2 = self.f_head.render(L.ar("نقاطك: %d" % self.score), True, WHITE)
        surf.blit(t2, (self.W // 2 - t2.get_width() // 2,
                       int(self.H * 0.40) + t1.get_height() + self._px(30)))
