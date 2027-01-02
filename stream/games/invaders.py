"""سبيس إنفادرز — the classic, redrawn with a real glow, on the vertical screen.

The reference is the owner's own picture: near-black space with faint stars, five rows of
aliens in red / pink / purple / green / cyan, a green ship, cyan bunkers, white shots, SCORE
in glowing green on the left and WAVE in pink on the right.

The player is an autopilot: it aims at the column with the most valuable alien left, keeps
its lane clear, and moves out of the way of a bomb that is coming down on it.
"""
import json
import math
import os
import random

import pygame

import live_scene as L

ASSETS = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets"))
BEST_FILE = os.path.join(ASSETS, "..", "logs", "best_score.json")

W_UNITS = 760.0
ROWS = 5
COLS = 8
ROW_COLORS = [(255, 78, 92), (255, 106, 176), (168, 118, 255), (150, 232, 88), (86, 210, 246)]
ROW_POINTS = [50, 40, 30, 20, 10]          # top row is worth the most

SPRITES = {
    "squid": [
        ["..####..", ".######.", "##.##.##", "########", ".#.##.#.", "#.#..#.#", "..#..#..", ".#....#."],
        ["..####..", ".######.", "##.##.##", "########", ".#.##.#.", "..#..#..", ".#.##.#.", "#......#"],
    ],
    "crab": [
        ["..#.....#..", "...#...#...", "..#######..", ".##.###.##.", "###########",
         "#.#######.#", "#.#.....#.#", "...##.##..."],
        ["..#.....#..", "#..#...#..#", "#.#######.#", "###.###.###", "###########",
         ".#########.", "..#.....#..", ".#.......#."],
    ],
    "octopus": [
        ["....####....", ".##########.", "############", "###..##..###", "############",
         "...##..##...", "..##.##.##..", "##........##"],
        ["....####....", ".##########.", "############", "###..##..###", "############",
         "..###..###..", ".##..##..##.", "..##....##.."],
    ],
}
ROW_SHAPE = ["squid", "crab", "crab", "octopus", "octopus"]

SHIP = [".......#.......", "......###......", "......###......", "....#######....",
        "..###########..", ".#############.", "###############", "##.###...###.##"]
BUNKER = ["...##########...", "..############..", ".##############.",
          "################", "################", "################",
          "################", "################", "####........####",
          "###..........###", "##............##", "##............##"]

WHITE = (255, 255, 255)
GREEN = (126, 240, 96)
PINK = (255, 96, 178)
CYAN = (86, 210, 246)
BG_TOP = (6, 8, 20)
BG_BOT = (10, 12, 28)

MAX_WAVE = 12


class Invaders:
    name = "invaders"
    title = "سبيس إنفادرز"

    def __init__(self, w, h, rng=None):
        self.W, self.H = w, h
        self.rng = rng or random.Random(11)
        self._layout()
        self.reset()

    # ---------- setup ----------
    def resize(self, w, h):
        if (w, h) == (self.W, self.H):
            return
        self.W, self.H = w, h
        self._layout()

    def _px(self, v):
        return int(round(v * self.k))

    def _layout(self):
        self.k = self.W / W_UNITS
        self.Hu = self.H / self.k
        self._spr = {}
        self._bg = None
        self.alien_px = max(2, int(self._px(4.2)))
        self.unit = self.alien_px
        self._build_bg()
        self._build_sprites()
        fl = lambda size: pygame.font.Font(L.F_LAT, max(12, int(size * self.k)))
        fa = lambda size, bold=False: pygame.font.Font(L.F_ARB if bold else L.F_AR, max(12, int(size * self.k)))
        self.f_label = fl(21)
        self.f_big = fl(52)
        self.f_small = fl(17)
        self.f_over = fl(54)
        self.f_head = fa(30, True)

    def _build_bg(self):
        """Near-black space: a faint grid, small stars, and a slow twinkle."""
        w, h = self.W, self.H
        s = pygame.Surface((w, h))
        for y in range(h):
            t = y / max(1, h - 1)
            col = (int(BG_TOP[0] + (BG_BOT[0] - BG_TOP[0]) * t),
                   int(BG_TOP[1] + (BG_BOT[1] - BG_TOP[1]) * t),
                   int(BG_TOP[2] + (BG_BOT[2] - BG_TOP[2]) * t))
            pygame.draw.line(s, col, (0, y), (w, y))
        g = pygame.Surface((w, h), pygame.SRCALPHA)
        step = max(24, self._px(46))
        for x in range(0, w, step):
            pygame.draw.line(g, (28, 34, 64, 60), (x, 0), (x, h), 1)
        for y in range(0, h, step):
            pygame.draw.line(g, (28, 34, 64, 60), (0, y), (w, y), 1)
        s.blit(g, (0, 0))
        rng = random.Random(4242)
        stars = pygame.Surface((w, h), pygame.SRCALPHA)
        for _ in range(150):
            x = rng.randrange(w)
            y = rng.randrange(h)
            r = rng.choice([1, 1, 1, 2, 2, 3])
            a = rng.randrange(70, 190)
            pygame.draw.circle(stars, (255, 255, 255, a), (x, y), r)
        s.blit(stars, (0, 0))
        self._bg = s
        self._stars = stars

    def _build_sprites(self):
        """Every alien shape at two frames, in its row colour, with a glow behind it."""
        self._alien = {}
        for shape_name, frames in SPRITES.items():
            for fi, rows in enumerate(frames):
                for ri, col in enumerate(ROW_COLORS):
                    key = (shape_name, fi, ri)
                    self._alien[key] = self._make_sprite(rows, col, glow=True)
        self._ship_spr = self._make_sprite(SHIP, GREEN, glow=True)
        self._bunker_spr = self._make_sprite(BUNKER, CYAN, glow=True, px=None)

    def _make_sprite(self, rows, color, glow=False, px=None):
        u = px or self.unit
        h = len(rows)
        w = max(len(r) for r in rows)
        core = pygame.Surface((w * u, h * u), pygame.SRCALPHA)
        for y, line in enumerate(rows):
            for x, ch in enumerate(line):
                if ch in "#o":
                    core.fill(color + (255,), (x * u, y * u, u, u))
        if not glow:
            return core
        out = pygame.Surface((w * u + u * 4, h * u + u * 4), pygame.SRCALPHA)
        g = pygame.transform.smoothscale(core, (max(1, core.get_width() // 3), max(1, core.get_height() // 3)))
        g = pygame.transform.smoothscale(g, (core.get_width(), core.get_height()))
        g2 = pygame.transform.smoothscale(g, (int(core.get_width() * 1.35), int(core.get_height() * 1.35)))
        out.blit(g2, ((out.get_width() - g2.get_width()) // 2, (out.get_height() - g2.get_height()) // 2))
        out.blit(g, ((out.get_width() - g.get_width()) // 2, (out.get_height() - g.get_height()) // 2))
        out.blit(core, ((out.get_width() - core.get_width()) // 2, (out.get_height() - core.get_height()) // 2))
        return out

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
        self.shield_hits = 0
        self.rapid_t = 0.0
        self.twin_t = 0.0
        self.events = []
        self.frame = 0
        self.pops = []
        self._new_wave(first=True)

    def _new_wave(self, first=False):
        self.wave = 1 if first else min(MAX_WAVE, self.wave + 1)
        self.dirx = 1
        self.alien_speed = 16.0 + 5.2 * (self.wave - 1)
        self.bomb_speed = 128.0 + 14.0 * (self.wave - 1)
        self.bomb_rate = 1.15 - 0.05 * (self.wave - 1)
        self.alien_drop = 14.0 + 1.2 * (self.wave - 1)
        self.top = self.Hu * 0.235 + min(90.0, 12.0 * (self.wave - 1))
        self.alive = [[True] * COLS for _ in range(ROWS)]
        self.form_x = W_UNITS * 0.05
        self.bombs = []
        self.shots = []
        self.ufo = None
        self.ufo_t = 14.0 + self.rng.random() * 10.0
        self.fire_cd = 0.0
        self.bomb_cd = 1.2
        self.ship = {"x": W_UNITS / 2, "vx": 0.0, "alive": True}
        self.dodge_dir = 0
        self.dodge_t = 0.0
        self.bunkers = []
        self._make_bunkers()
        self.alien_anim = 0

    def _make_bunkers(self):
        bw = 16
        for i in range(4):
            cx = W_UNITS * (0.16 + 0.226 * i)
            self.bunkers.append({"x": cx - bw / 2, "y": self._bunker_y(), "grid": [list(row) for row in BUNKER],
                                 "w": len(BUNKER[0]), "h": len(BUNKER)})

    def _bunker_y(self):
        return self.Hu * 0.795

    def _ship_y(self):
        return self.Hu * 0.90

    # ---------- best score ----------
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

    # ---------- gift hooks ----------
    def pause_for_control(self, seconds=15.0):
        self.rapid_t = max(self.rapid_t, min(4.0, seconds * 0.3))

    def pick_action(self, n):
        """1 = rapid fire, 2 = twin shots, 3 = shield."""
        if n == 1:
            self.rapid_t = 9.0
        elif n == 2:
            self.twin_t = 9.0
        elif n == 3:
            self.shield_hits = 1
        else:
            return False
        self.events.append("hack")
        return True

    def gift_drop(self):
        self.rapid_t = max(self.rapid_t, 6.0)
        self.events.append("tick")

    def gift_clear(self):
        self.shield_hits = 1
        self.flash = 0.35
        self.score += 100
        self.pops.append({"x": self.ship["x"], "y": self._ship_y() - 40, "txt": "+100", "t": 1.0})

    def chaos(self, seconds=30.0):
        self.rapid_t = max(self.rapid_t, min(8.0, seconds * 0.25))

    # ---------- helpers ----------
    def sprite_dims(self, row):
        rows = SPRITES[ROW_SHAPE[row]][0]
        return max(len(r) for r in rows) * self.unit / self.k, len(rows) * self.unit / self.k

    def alien_box(self, row, col):
        """Top left and size of one alien, in world units."""
        w, h = self.sprite_dims(row)
        cx = self.form_x + col * self.col_gap() + self.col_gap() / 2.0
        return cx - w / 2.0, self.top + row * self.row_gap(), w, h

    def col_gap(self):
        return (W_UNITS * 0.88) / COLS

    def row_gap(self):
        return 64.0

    def formation_width(self):
        widest = max(self.sprite_dims(r)[0] for r in range(ROWS))
        return (COLS - 1) * self.col_gap() + widest

    def alive_count(self):
        return sum(1 for r in range(ROWS) for c in range(COLS) if self.alive[r][c])

    def lowest_in_col(self, c):
        for r in range(ROWS - 1, -1, -1):
            if self.alive[r][c]:
                return r
        return None

    # ---------- autopilot ----------
    def _pick_target(self):
        """The column whose lowest alien is worth the most, and where the lane is clear."""
        best, bestv = None, -1e9
        for c in range(COLS):
            r = self.lowest_in_col(c)
            if r is None:
                continue
            x, _, w, _ = self.alien_box(r, c)
            cx = x + w / 2
            # the row nearest the ship is the one that can end the run, so it goes first;
            # the higher rows are worth more and get taken as they are exposed
            v = r * 6.0 + ROW_POINTS[r] * 0.12
            v -= abs(cx - self.ship["x"]) / 70.0
            # do not shoot through a bunker that is still standing
            for b in self.bunkers:
                bx = b["x"] + b["w"] * self.unit / self.k / 2
                if abs(bx - cx) < 30 and b["grid"][0][b["w"] // 2] == "#":
                    v -= 12.0
            if v > bestv:
                bestv, best = v, cx
        return best

    def _bomb_threat(self):
        """The bomb that is closest to the ship, if any."""
        sy = self._ship_y()
        worst = None
        for b in self.bombs:
            dy = sy - b["y"]
            if dy < 0:
                continue
            t_hit = dy / max(1.0, b["v"])
            if abs(b["x"] - self.ship["x"]) < 46 and t_hit < 1.7:
                if worst is None or dy < worst[0]:
                    worst = (dy, b)
        return worst

    # ---------- update ----------
    def update(self, dt):
        ev = self.events
        self.events = []
        self.t += dt
        self.frame = int(self.t * 2.4) % 2
        for key, rate in (("pulse", 3.2), ("wave_fx", 1.6), ("flash", 3.0)):
            if getattr(self, key) > 0:
                setattr(self, key, max(0.0, getattr(self, key) - dt * rate))
        for key in ("rapid_t", "twin_t"):
            if getattr(self, key) > 0:
                setattr(self, key, max(0.0, getattr(self, key) - dt))
        for p in self.pops:
            p["t"] -= dt
        self.pops = [p for p in self.pops if p["t"] > 0]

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

        # the formation: faster as it thins out, steps down at the edges
        speed = self.alien_speed * (1.0 + 1.6 * (1.0 - n / float(ROWS * COLS)))
        self.form_x += self.dirx * speed * dt
        fw = self.formation_width()
        if self.form_x + fw > W_UNITS * 0.97:
            self.form_x = W_UNITS * 0.97 - fw
            self.dirx = -1
            self.top += self.alien_drop
        elif self.form_x < W_UNITS * 0.03:
            self.form_x = W_UNITS * 0.03
            self.dirx = 1
            self.top += self.alien_drop

        # the ship: the autopilot drives it
        threat = self._bomb_threat()
        target = self._pick_target()
        if self.dodge_t > 0:
            self.dodge_t -= dt
        if threat is not None:
            if self.dodge_t <= 0:
                # pick the side that puts the most room between us and every live bomb
                left = right = 0.0
                for b in self.bombs:
                    dy = self._ship_y() - b["y"]
                    if dy < -40 or dy > 520:
                        continue
                    left += max(0.0, b["x"] - self.ship["x"])
                    right += max(0.0, self.ship["x"] - b["x"])
                self.dodge_dir = -1 if left >= right else 1
                self.dodge_t = 0.55
            want = self.ship["x"] + self.dodge_dir * 420
        elif target is not None:
            want = target
        else:
            want = self.ship["x"]
        want = max(W_UNITS * 0.06, min(W_UNITS * 0.94, want))
        d = want - self.ship["x"]
        step = max(-1.0, min(1.0, d / 26.0)) * (430.0 + 10.0 * self.wave)
        self.ship["vx"] += (step - self.ship["vx"]) * min(1.0, dt * 12.0)
        self.ship["x"] += self.ship["vx"] * dt
        self.ship["x"] = max(W_UNITS * 0.06, min(W_UNITS * 0.94, self.ship["x"]))

        # fire: aligned with the target column and nothing of ours in the way
        self.fire_cd -= dt
        if self.fire_cd <= 0 and target is not None and abs(target - self.ship["x"]) < 30:
            self.shots.append({"x": self.ship["x"], "y": self._ship_y() - 26})
            if self.twin_t > 0:
                self.shots.append({"x": self.ship["x"] - 26, "y": self._ship_y() - 26})
                self.shots.append({"x": self.ship["x"] + 26, "y": self._ship_y() - 26})
            self.fire_cd = 0.14 if self.rapid_t > 0 else 0.28
            ev.append("tick")

        # aliens drop bombs
        self.bomb_cd -= dt
        if self.bomb_cd <= 0:
            self.bomb_cd = max(0.30, self.bomb_rate - 0.30 * (1.0 - n / float(ROWS * COLS)))
            cols = [c for c in range(COLS) if self.lowest_in_col(c) is not None]
            if cols:
                c = self.rng.choice(cols)
                r = self.lowest_in_col(c)
                x, y, w, h = self.alien_box(r, c)
                self.bombs.append({"x": x + w / 2, "y": y + h, "v": self.bomb_speed})

        # move shots
        keep = []
        for s in self.shots:
            s["y"] -= 900.0 * dt
            if s["y"] < -20:
                continue
            hit = self._shot_hit(s)
            if not hit:
                keep.append(s)
        self.shots = keep

        # move bombs
        keep = []
        sy = self._ship_y()
        for b in self.bombs:
            b["y"] += b["v"] * dt
            if b["y"] > self.Hu + 20:
                continue
            if self._bomb_hits_bunker(b):
                continue
            if abs(b["x"] - self.ship["x"]) < 22 and abs(b["y"] - sy) < 24:
                if self.shield_hits > 0:
                    self.shield_hits = 0
                    self.flash = 0.3
                    continue
                self.state = "over"
                self.over_t = 0.0
                ev.append("over")
                return ev
            keep.append(b)
        self.bombs = keep

        # the mystery ship
        if self.ufo is None:
            self.ufo_t -= dt
            if self.ufo_t <= 0:
                side = self.rng.choice([-1, 1])
                self.ufo = {"x": -40 if side > 0 else W_UNITS + 40, "v": side * 120.0}
        else:
            self.ufo["x"] += self.ufo["v"] * dt
            if self.ufo["x"] < -80 or self.ufo["x"] > W_UNITS + 80:
                self.ufo = None
                self.ufo_t = 18.0 + self.rng.random() * 14.0
            else:
                for s in list(self.shots):
                    if abs(s["x"] - self.ufo["x"]) < 30 and abs(s["y"] - self.top - 40) < 30:
                        self.shots.remove(s)
                        self.score += 150
                        self.pulse = 1.0
                        self.pops.append({"x": self.ufo["x"], "y": self.top + 40, "txt": "+150", "t": 1.0})
                        self.ufo = None
                        self.ufo_t = 20.0
                        if self.score > self.best:
                            self.best = self.score
                        break

        if self.score > self.best:
            self.best = self.score
            if int(self.score) % 200 < 20:
                self._save_best()
        return ev

    def _bomb_hits_bunker(self, bomb):
        ux = self.unit / self.k
        for b in self.bunkers:
            if not (b["x"] - ux <= bomb["x"] <= b["x"] + b["w"] * ux):
                continue
            ry = int((bomb["y"] - b["y"]) / ux)
            if ry < 0 or ry >= b["h"]:
                continue
            rx = int((bomb["x"] - b["x"]) / ux)
            if 0 <= rx < b["w"] and b["grid"][ry][rx] == "#":
                for dy in (0, 1):
                    for dx in (-1, 0, 1):
                        yy, xx = ry + dy, rx + dx
                        if 0 <= yy < b["h"] and 0 <= xx < b["w"] and self.rng.random() < 0.75:
                            b["grid"][yy][xx] = " "
                return True
        return False

    def _shot_hit(self, s):
        # aliens
        for r in range(ROWS):
            for c in range(COLS):
                if not self.alive[r][c]:
                    continue
                x, y, w, h = self.alien_box(r, c)
                if x - 6 <= s["x"] <= x + w + 6 and y <= s["y"] <= y + h:
                    self.alive[r][c] = False
                    self.score += ROW_POINTS[r]
                    self.pulse = 1.0
                    self.pops.append({"x": x + w / 2, "y": y, "txt": "+%d" % ROW_POINTS[r], "t": 0.7})
                    return True
        return False

    # ---------- drawing ----------
    def draw(self, surf):
        surf.blit(self._bg, (0, 0))
        k = self.k
        # the mystery ship
        if self.ufo is not None:
            x = self._px(self.ufo["x"])
            y = self._px(self.top - 46)
            w = self._px(64)
            h = self._px(24)
            pygame.draw.ellipse(surf, (255, 120, 200), (x - w // 2, y, w, h))
            pygame.draw.ellipse(surf, (255, 210, 240), (x - w // 3, y - h // 2, w * 2 // 3, h))
            pygame.draw.ellipse(surf, (255, 120, 200), (x - w // 2, y + h // 3, w, h // 2))
        # aliens
        for r in range(ROWS):
            shape = ROW_SHAPE[r]
            spr = self._alien[(shape, self.frame, r)]
            for c in range(COLS):
                if not self.alive[r][c]:
                    continue
                x, y, w, h = self.alien_box(r, c)
                surf.blit(spr, (self._px(x) - 2 * self.unit, self._px(y) - 2 * self.unit))
        # bunkers
        ux = self.unit / self.k
        for b in self.bunkers:
            for ry in range(b["h"]):
                for rx in range(b["w"]):
                    if b["grid"][ry][rx] != "#":
                        continue
                    pygame.draw.rect(surf, CYAN,
                                     (self._px(b["x"] + rx * ux), self._px(b["y"] + ry * ux),
                                      max(1, self._px(ux)), max(1, self._px(ux))))
        # the ship
        if self.state != "over" or self.over_t < 0.4:
            sp = self._ship_spr
            surf.blit(sp, (self._px(self.ship["x"]) - sp.get_width() // 2,
                           self._px(self._ship_y()) - sp.get_height() // 2))
            if self.shield_hits > 0:
                rad = self._px(40 + 4 * math.sin(self.t * 6))
                pygame.draw.circle(surf, (120, 230, 255), (self._px(self.ship["x"]), self._px(self._ship_y())),
                                   rad, max(2, self._px(3)))
        # shots and bombs
        for s in self.shots:
            x, y = self._px(s["x"]), self._px(s["y"])
            pygame.draw.rect(surf, WHITE, (x - self._px(2), y - self._px(12), self._px(4), self._px(18)))
        for b in self.bombs:
            x, y = self._px(b["x"]), self._px(b["y"])
            pygame.draw.rect(surf, (255, 150, 210), (x - self._px(2), y, self._px(4), self._px(14)))
        for p in self.pops:
            a = max(0.0, min(1.0, p["t"]))
            su = self.f_small.render(p["txt"], True, (255, 255, 210))
            su.set_alpha(int(255 * a))
            surf.blit(su, (self._px(p["x"]) - su.get_width() // 2,
                           self._px(p["y"]) - int((1.0 - p["t"]) * self._px(30))))
        if self.wave_fx > 0:
            tint = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
            tint.fill((90, 160, 255, int(34 * self.wave_fx)))
            surf.blit(tint, (0, 0))
        if self.flash > 0:
            tint = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
            tint.fill((255, 240, 200, int(64 * self.flash / 0.35)))
            surf.blit(tint, (0, 0))
        self._hud(surf)
        if self.state == "over":
            self._game_over(surf)

    def _glow_text(self, surf, txt, font, color, x, y, anchor="left"):
        base = font.render(txt, True, color)
        try:
            base = base.convert_alpha()
        except Exception:
            pass
        w, h = base.get_size()
        small = pygame.transform.smoothscale(base, (max(1, w // 5), max(1, h // 5)))
        glow = pygame.transform.smoothscale(small, (w, h))
        glow2 = pygame.transform.smoothscale(glow, (int(w * 1.5), int(h * 1.5)))
        gx = x - (glow2.get_width() - w) // 2
        gy = y - (glow2.get_height() - h) // 2
        surf.blit(glow2, (gx, gy))
        surf.blit(base, (x, y))
        return w

    def _hud(self, surf):
        m = self._px(26)
        y0 = self._px(22)
        # SCORE on the left, WAVE on the right, the way the owner drew it
        lab = self.f_label.render("SCORE", True, (226, 232, 248))
        surf.blit(lab, (m, y0))
        fv = self.f_big if self.pulse > 0.5 else self.f_label
        self._glow_text(surf, "{:,}".format(self.score), fv, GREEN, m, y0 + lab.get_height() + self._px(2))
        best = self.f_small.render("BEST {:,}".format(self.best), True, (140, 200, 150))
        surf.blit(best, (m, y0 + lab.get_height() + self._px(4) + self.f_big.get_height()))
        lab2 = self.f_label.render("WAVE", True, (226, 232, 248))
        surf.blit(lab2, (self.W - m - lab2.get_width(), y0))
        wv = str(self.wave)
        self._glow_text(surf, wv, self.f_big, PINK,
                        self.W - m - self.f_big.size(wv)[0], y0 + lab2.get_height() + self._px(2))
        spd = self.f_small.render("%.1f" % (self.alien_speed / 10.0), True, (150, 210, 250))
        surf.blit(spd, (self.W - m - spd.get_width(),
                        y0 + lab2.get_height() + self._px(4) + self.f_big.get_height()))

    def _game_over(self, surf):
        veil = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
        veil.fill((0, 0, 0, 200))
        surf.blit(veil, (0, 0))
        t1 = self.f_over.render("Game Over!", True, (255, 96, 120))
        surf.blit(t1, (self.W // 2 - t1.get_width() // 2, int(self.H * 0.40)))
        t2 = self.f_head.render(L.ar("نقاطك: %d" % self.score), True, WHITE)
        surf.blit(t2, (self.W // 2 - t2.get_width() // 2,
                       int(self.H * 0.40) + t1.get_height() + self._px(30)))
