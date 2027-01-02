"""باك مان — a clean, drawn Pac-Man for the vertical screen.

Not a port of the original: the maze is designed for 9:16, the graphics are drawn smooth
(rounded maze walls, glossy pellets, ghosts with a real body and eyes), and the same hud and
difficulty curve the owner approved for the dinosaur. The player is an autopilot that reads
the board like a player does: it keeps away from ghosts, chases pellets, goes for a power
pellet when one is worth it, and uses the tunnel when it is being chased.
"""
import json
import math
import os
import random

import pygame

import live_scene as L

ASSETS = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets"))
BEST_FILE = os.path.join(ASSETS, "..", "logs", "best_score.json")

# '#' wall, '.' pellet, 'o' power pellet, ' ' empty, '-' ghost door, 'P' pac, 'G' ghost house
MAZE = [
    "############################",
    "#............##............#",
    "#.####.#####.##.#####.####.#",
    "#o####.#####.##.#####.####o#",
    "#.####.#####.##.#####.####.#",
    "#..........................#",
    "#.####.##.########.##.####.#",
    "#.####.##.########.##.####.#",
    "#......##....##....##......#",
    "######.#####.##.#####.######",
    "######.#####.##.#####.######",
    "######.##..........##.######",
    "######.##.###--###.##.######",
    "######.##.#      #.##.######",
    "      .   #      #   .      ",
    "######.##.#      #.##.######",
    "######.##.########.##.######",
    "######.##..........##.######",
    "######.##.########.##.######",
    "######.##.########.##.######",
    "#............##............#",
    "#.####.#####.##.#####.####.#",
    "#.####.#####.##.#####.####.#",
    "#o..##................##..o#",
    "###.##.##.########.##.##.###",
    "###.##.##.########.##.##.###",
    "#......##....##....##......#",
    "#.##########.##.##########.#",
    "#.##########.##.##########.#",
    "#..........................#",
    "############################",
]

ROWS = len(MAZE)
COLS = len(MAZE[0])

FLOOR = (6, 8, 20)
WALL_FILL = (18, 34, 92)
WALL_EDGE = (86, 132, 236)
PELLET = (255, 226, 178)
POWER = (255, 196, 92)
PAC = (255, 214, 64)
GHOSTS = [(232, 62, 62), (255, 128, 186), (72, 214, 236), (255, 168, 72)]
FRIGHT = (46, 72, 214)
WHITE = (255, 255, 255)
NEON = (231, 76, 60)
NEON_DARK = (192, 57, 43)
ORANGE = (230, 126, 34)

LEVEL_PELLETS = 55          # pellets eaten per level
MAX_LEVEL = 12
PAC_BASE = 7.4              # cells a second
GHOST_BASE = 6.2
PAC_GAIN = 0.12
GHOST_GAIN = 0.42

UP, LEFT, DOWN, RIGHT = (0, -1), (-1, 0), (0, 1), (1, 0)
DIRS = [UP, LEFT, DOWN, RIGHT]


def _img(name):
    try:
        return pygame.image.load(os.path.join(ASSETS, name)).convert_alpha()
    except Exception:
        return None


class Pac:
    name = "pacman"
    title = "باك مان"

    def __init__(self, w, h, rng=None):
        self.W, self.H = w, h
        self.rng = rng or random.Random(7)
        self._layout()
        self.reset()

    # ---------- setup ----------
    def resize(self, w, h):
        if (w, h) == (self.W, self.H):
            return
        self.W, self.H = w, h
        self._layout()

    def _layout(self):
        self.k = self.W / 760.0
        self._spr = {}
        top = self._px(120)
        bot = self._px(26)
        self.cell = int(min((self.W - self._px(24)) / COLS, (self.H - top - bot) / ROWS))
        self.cell = max(10, self.cell)
        self.mw = self.cell * COLS
        self.mh = self.cell * ROWS
        self.ox = (self.W - self.mw) // 2
        self.oy = top + max(0, int((self.H - top - bot - self.mh) / 2))
        f = lambda size, bold=False: pygame.font.Font(L.F_ARB if bold else L.F_AR, max(12, int(size * self.k)))
        fl = lambda size: pygame.font.Font(L.F_LAT, max(12, int(size * self.k)))
        self.f_score = fl(26)
        self.f_score_big = fl(33)
        self.f_speed = fl(19)
        self.f_lat_small = fl(17)
        self.f_over = fl(54)
        self.f_head = f(30, True)
        self.f_pop = fl(22)
        self._build_walls()

    def _px(self, v):
        return int(round(v * self.k))

    def _build_walls(self):
        """One surface with the maze already drawn on it: dark stone with a lit edge on every
        side that faces open floor, so the maze reads as clean lines rather than blocks."""
        s = pygame.Surface((self.mw, self.mh), pygame.SRCALPHA)
        c = self.cell
        rad = max(3, c // 4)
        for r in range(ROWS):
            for col in range(COLS):
                if MAZE[r][col] != "#":
                    continue
                x, y = col * c, r * c
                pygame.draw.rect(s, WALL_FILL, (x, y, c, c), border_radius=rad)
                # bridge to a wall neighbour so a block has no inner seams
                if col + 1 < COLS and MAZE[r][col + 1] == "#":
                    pygame.draw.rect(s, WALL_FILL, (x + c // 2, y, c, c))
                if r + 1 < ROWS and MAZE[r + 1][col] == "#":
                    pygame.draw.rect(s, WALL_FILL, (x, y + c // 2, c, c))
        lw = max(2, c // 12)
        for r in range(ROWS):
            for col in range(COLS):
                if MAZE[r][col] != "#":
                    continue
                x, y = col * c, r * c
                up = r == 0 or MAZE[r - 1][col] != "#"
                dn = r == ROWS - 1 or MAZE[r + 1][col] != "#"
                lf = col == 0 or MAZE[r][col - 1] != "#"
                rt = col == COLS - 1 or MAZE[r][col + 1] != "#"
                if up:
                    pygame.draw.line(s, WALL_EDGE, (x + rad, y + lw), (x + c - rad, y + lw), lw)
                if dn:
                    pygame.draw.line(s, WALL_EDGE, (x + rad, y + c - lw), (x + c - rad, y + c - lw), lw)
                if lf:
                    pygame.draw.line(s, WALL_EDGE, (x + lw, y + rad), (x + lw, y + c - rad), lw)
                if rt:
                    pygame.draw.line(s, WALL_EDGE, (x + c - lw, y + rad), (x + c - lw, y + c - rad), lw)
        self._walls = s
        self._wall_mask = [[MAZE[r][col] == "#" for col in range(COLS)] for r in range(ROWS)]

    # ---------- state ----------
    def reset(self):
        self.state = "run"
        self.t = 0.0
        self.level = 1
        self.score = 0
        self.eaten = 0
        self.lives = 3
        self.best = self._load_best()
        self.power_t = 0.0
        self.boost_t = 0.0
        self.magnet_t = 0.0
        self.pulse = 0.0
        self.level_fx = 0.0
        self.flash = 0.0
        self.over_t = 0.0
        self.pops = []
        self.events = []
        self.grid = [[MAZE[r][col] for col in range(COLS)] for r in range(ROWS)]
        self.pellets = sum(1 for r in range(ROWS) for col in range(COLS) if self.grid[r][col] in ".o")
        self.pac = self._spawn_pac()
        self.ghosts = self._spawn_ghosts()
        self.danger = [[0.0] * COLS for _ in range(ROWS)]
        self._recompute()

    def _spawn_pac(self):
        for r in range(ROWS):
            for col in range(COLS):
                if MAZE[r][col] == "P":
                    return {"c": col, "r": r, "d": LEFT, "t": 0.0, "x": float(col), "y": float(r),
                            "want": LEFT, "mouth": 0.0}
        return {"c": 14, "r": 23, "d": LEFT, "t": 0.0, "x": 14.0, "y": 23.0, "want": LEFT, "mouth": 0.0}

    def _spawn_ghosts(self):
        spots = [(13, 13), (14, 13), (12, 14), (15, 14)]
        out = []
        for i, (c, r) in enumerate(spots):
            out.append({"c": c, "r": r, "d": UP, "t": 0.0, "x": float(c), "y": float(r),
                        "home": (c, r), "fright": 0.0, "dead": 0.0, "out": 0.0,
                        "i": i, "seed": 7 + i * 13})
        return out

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

    # ---------- maze helpers ----------
    def open_cell(self, c, r):
        if r < 0 or r >= ROWS:
            return False
        c %= COLS
        return not self._wall_mask[r][c]

    def wrap(self, c):
        return c % COLS

    def _neighbours(self, c, r):
        for d in DIRS:
            nc, nr = self.wrap(c + d[0]), r + d[1]
            if 0 <= nr < ROWS and not self._wall_mask[nr][nc]:
                yield d, nc, nr

    # ---------- difficulty ----------
    def pac_speed(self):
        return PAC_BASE + PAC_GAIN * (self.level - 1) + (1.6 if self.boost_t > 0 else 0.0)

    def ghost_speed(self, g):
        if g["dead"] > 0:
            return GHOST_BASE * 1.7
        s = GHOST_BASE + GHOST_GAIN * (self.level - 1)
        if g["fright"] > 0:
            s *= 0.62
        return min(s, 10.4)

    # ---------- gift hooks ----------
    def pause_for_control(self, seconds=15.0):
        self.boost_t = max(self.boost_t, min(3.0, seconds * 0.2))

    def pick_action(self, n):
        """1 = frighten every ghost, 2 = boost, 3 = magnet."""
        if n == 1:
            self.power_t = 7.0
            for g in self.ghosts:
                if g["dead"] <= 0:
                    g["fright"] = 7.0
            self.flash = 0.35
        elif n == 2:
            self.boost_t = 9.0
            self.events.append("lvl")
        elif n == 3:
            self.magnet_t = 8.0
        else:
            return False
        self.events.append("hack")
        return True

    def gift_drop(self):
        self.power_t = max(self.power_t, 5.0)
        for g in self.ghosts:
            if g["dead"] <= 0:
                g["fright"] = max(g["fright"], 5.0)

    def gift_clear(self):
        for g in self.ghosts:
            g["dead"] = 1.0
        self.flash = 0.35
        self.pops.append({"c": self.pac["c"], "r": self.pac["r"], "txt": "+400", "t": 1.2})

    def chaos(self, seconds=30.0):
        self.power_t = max(self.power_t, min(6.0, seconds * 0.2))

    # ---------- autopilot ----------
    def _bfs(self, start_c, start_r, limit=99):
        dist = {}
        q = [(start_c % COLS, start_r)]
        dist[(start_c % COLS, start_r)] = 0
        head = 0
        while head < len(q):
            c, r = q[head]
            head += 1
            d0 = dist[(c, r)]
            if d0 >= limit:
                continue
            for d, nc, nr in self._neighbours(c, r):
                if (nc, nr) in dist:
                    continue
                dist[(nc, nr)] = d0 + 1
                q.append((nc, nr))
        return dist

    def _recompute(self):
        """Danger on every cell: high near a hunting ghost, low behind one, and attractive
        around a frightened ghost. Plus the distance to the closest pellet."""
        self.danger = [[0.0] * COLS for _ in range(ROWS)]
        for g in self.ghosts:
            if g["dead"] > 0:
                continue
            d = self._bfs(g["c"], g["r"], 12)
            sign = -0.55 if g["fright"] > 0 else 1.0
            for (c, r), dd in d.items():
                if dd == 0:
                    v = 6.0
                else:
                    v = 2.4 / (dd ** 0.85)
                self.danger[r][c] += sign * v
        # the distance to the nearest pellet from every cell
        best = {}
        q = []
        for r in range(ROWS):
            for c in range(COLS):
                if self.grid[r][c] in ".o":
                    best[(c, r)] = 0
                    q.append((c, r))
        head = 0
        while head < len(q):
            c, r = q[head]
            head += 1
            for d, nc, nr in self._neighbours(c, r):
                if (nc, nr) in best:
                    continue
                best[(nc, nr)] = best[(c, r)] + 1
                q.append((nc, nr))
        self.pellet_dist = best

    def _legal(self, c, r, d, allow_rev=True, cur=None):
        if not allow_rev and cur is not None and d == (-cur[0], -cur[1]):
            return False
        nc, nr = self.wrap(c + d[0]), r + d[1]
        if nr < 0 or nr >= ROWS:
            return False
        return not self._wall_mask[nr][nc]

    def _choose(self, c, r, cur):
        best_d, best_v = None, -1e9
        pc, pr = self.pac["c"], self.pac["r"]
        nearest_power = None
        pd = 1e9
        for rr in range(ROWS):
            for cc in range(COLS):
                if self.grid[rr][cc] == "o":
                    dd = abs(cc - c) + abs(rr - r)
                    if dd < pd:
                        pd, nearest_power = dd, (cc, rr)
        hunted = min([self._ghost_gap(g) for g in self.ghosts if g["dead"] <= 0] or [99])
        for d in DIRS:
            if not self._legal(c, r, d, allow_rev=False, cur=cur):
                continue
            nc, nr = self.wrap(c + d[0]), r + d[1]
            # how dangerous is the corridor in that direction
            danger = 0.0
            cc, rr = c, r
            for step in range(1, 5):
                cc, rr = self.wrap(cc + d[0]), rr + d[1]
                if rr < 0 or rr >= ROWS or self._wall_mask[rr][cc]:
                    break
                danger += self.danger[rr][cc] / (1.0 + 0.35 * step)
            v = -danger * 1.0
            v -= 0.16 * min(40, self.pellet_dist.get((nc, nr), 40))
            if self.grid[nr][nc] == ".":
                v += 0.55
            if self.grid[nr][nc] == "o":
                v += 2.2 if hunted < 9 else 0.4
            if self.grid[nr][nc] in ".o":
                v += 0.9
            # the tunnel is a way out of trouble
            if nr == 14 and (nc <= 2 or nc >= COLS - 3) and hunted < 5:
                v += 1.6
            if nearest_power is not None and hunted < 7 and self.power_t <= 0:
                dd = abs(nearest_power[0] - nc) + abs(nearest_power[1] - nr)
                v += 1.4 if dd < 8 else 0.0
            if v > best_v:
                best_v, best_d = v, d
        if best_d is None:
            for d in DIRS:
                if self._legal(c, r, d):
                    return d
            return cur
        return best_d

    def _ghost_gap(self, g):
        return abs(g["c"] - self.pac["c"]) + abs(g["r"] - self.pac["r"])

    # ---------- movement ----------
    def _step(self, ent, speed, dt, chooser):
        """Move an entity along the grid with smooth interpolation, choosing a direction each
        time it arrives at the centre of a cell."""
        ent["t"] += speed * dt
        while ent["t"] >= 1.0:
            ent["t"] -= 1.0
            ent["c"] = self.wrap(ent["c"] + ent["d"][0])
            ent["r"] = ent["r"] + ent["d"][1]
            nd = chooser(ent)
            if nd is not None:
                ent["d"] = nd
            if not self._legal(ent["c"], ent["r"], ent["d"]):
                # wall in the way: stop at the cell centre this frame
                ent["t"] = 0.0
                break
        ent["x"] = ent["c"] + ent["d"][0] * ent["t"]
        ent["y"] = ent["r"] + ent["d"][1] * ent["t"]
        if ent["c"] <= 1 or ent["c"] >= COLS - 2:
            if ent["d"][0] != 0:
                ent["x"] = ent["c"] + ent["d"][0] * ent["t"]

    # ---------- update ----------
    def update(self, dt):
        ev = self.events
        self.events = []
        self.t += dt
        for key, rate in (("pulse", 3.2), ("level_fx", 1.6), ("flash", 3.0)):
            if getattr(self, key) > 0:
                setattr(self, key, max(0.0, getattr(self, key) - dt * rate))
        for key in ("power_t", "boost_t", "magnet_t"):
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
        if self.state == "dying":
            self.over_t += dt
            if self.over_t > 1.4:
                self.lives -= 1
                if self.lives <= 0:
                    self.state = "over"
                    self.over_t = 0.0
                else:
                    self.state = "run"
                    self.over_t = 0.0
                    self.pac = self._spawn_pac()
                    self.ghosts = self._spawn_ghosts()
                    self._recompute()
            return ev

        # pac: the autopilot picks the direction at every cell
        pac = self.pac
        self._step(pac, self.pac_speed(), dt, lambda e: self._choose(e["c"], e["r"], e["d"]))
        pac["mouth"] = (math.sin(self.t * 12.0) + 1.0) * 0.5
        # eat
        cell = self.grid[pac["r"]][pac["c"]]
        if cell in ".o":
            self.grid[pac["r"]][pac["c"]] = " "
            self.eaten += 1
            self.score += 10 if cell == "." else 50
            if cell == "o":
                self.power_t = 6.5
                for g in self.ghosts:
                    if g["dead"] <= 0:
                        g["fright"] = 6.5
                        g["d"] = (-g["d"][0], -g["d"][1])
                self.flash = 0.3
            self.pulse = 1.0
            if self.score > self.best:
                self.best = self.score
                if self.eaten % 4 == 0:
                    self._save_best()
            if self.eaten % LEVEL_PELLETS == 0 and self.level < MAX_LEVEL:
                self.level += 1
                self.level_fx = 1.0
                ev.append("lvl")
            if self.eaten % 3 == 0:
                ev.append("tick")
            if self.pellets - self.eaten <= 0:
                self.grid = [[MAZE[r][c] for c in range(COLS)] for r in range(ROWS)]
                self.eaten = 0
                self.level = min(MAX_LEVEL, self.level + 1)
                self.level_fx = 1.0
                ev.append("lvl")
            self._recompute()

        # magnet: pull in the pellets around the player
        if self.magnet_t > 0:
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    r, c = pac["r"] + dr, self.wrap(pac["c"] + dc)
                    if 0 <= r < ROWS and self.grid[r][c] in ".o":
                        self.grid[r][c] = " "
                        self.eaten += 1
                        self.score += 10
                        self.pulse = 1.0
                        if self.score > self.best:
                            self.best = self.score

        # ghosts
        for g in self.ghosts:
            if g["fright"] > 0:
                g["fright"] = max(0.0, g["fright"] - dt)
            if g["dead"] > 0:
                g["dead"] = max(0.0, g["dead"] - dt)
                if g["dead"] == 0:
                    g["c"], g["r"] = g["home"]
                    g["t"] = 0.0
                    g["fright"] = 0.0
                self._step(g, self.ghost_speed(g), dt, self._ghost_choice)
                continue
            self._step(g, self.ghost_speed(g), dt, self._ghost_choice)

        # a ghost on the player
        for g in self.ghosts:
            if g["dead"] > 0:
                continue
            if abs(g["x"] - pac["x"]) < 0.62 and abs(g["y"] - pac["y"]) < 0.62:
                if g["fright"] > 0:
                    g["dead"] = 2.2
                    g["fright"] = 0.0
                    self.score += 200
                    self.pops.append({"c": g["c"], "r": g["r"], "txt": "+200", "t": 1.0})
                    self.pulse = 1.0
                    if self.score > self.best:
                        self.best = self.score
                    ev.append("lvl")
                else:
                    self.state = "dying"
                    self.over_t = 0.0
                    ev.append("over")
                break
        return ev

    def _ghost_choice(self, g):
        c, r = g["c"], g["r"]
        if g["dead"] > 0:
            target = g["home"]
        elif g["fright"] > 0:
            opts = [d for d in DIRS if self._legal(c, r, d, allow_rev=False, cur=g["d"])]
            if not opts:
                opts = [d for d in DIRS if self._legal(c, r, d)]
            if not opts:
                return g["d"]
            g["seed"] = (g["seed"] * 1103515245 + 12345) & 0x7FFFFFFF
            return opts[g["seed"] % len(opts)]
        else:
            pc, pr = self.pac["c"], self.pac["r"]
            pd = self.pac["d"]
            i = g["i"]
            if i == 0:
                target = (pc, pr)
            elif i == 1:
                target = (self.wrap(pc + pd[0] * 4), pr + pd[1] * 4)
            elif i == 2:
                b = self.ghosts[0]
                tc = pc + pd[0] * 2
                tr = pr + pd[1] * 2
                target = (self.wrap(tc + (tc - b["c"])), tr + (tr - b["r"]))
            else:
                target = (pc, pr) if self._ghost_gap(g) > 7 else (1, ROWS - 2)
        best, bd = 1e9, g["d"]
        for d in DIRS:
            if not self._legal(c, r, d, allow_rev=False, cur=g["d"]):
                continue
            nc, nr = self.wrap(c + d[0]), r + d[1]
            dd = (nc - target[0]) ** 2 + (nr - target[1]) ** 2
            if dd < best:
                best, bd = dd, d
        if best == 1e9:
            for d in DIRS:
                if self._legal(c, r, d):
                    return d
        return bd

    # ---------- drawing ----------
    def _sprite(self, key, w, fn):
        k = (key, int(w))
        if k in self._spr:
            return self._spr[k]
        s = fn(int(w))
        if len(self._spr) > 40:
            self._spr.clear()
        self._spr[k] = s
        return s

    def draw(self, surf):
        surf.fill(FLOOR)
        # a soft light behind the maze so the board sits in the frame
        glow = self._sprite("glow", self.mw, lambda w: L.make_glow((40, 70, 170), w, 0.5, 2.4))
        if glow is not None:
            surf.blit(glow, (self.ox + self.mw // 2 - glow.get_width() // 2,
                             self.oy + self.mh // 2 - glow.get_height() // 2),
                      special_flags=pygame.BLEND_RGB_ADD)
        surf.blit(self._walls, (self.ox, self.oy))
        c = self.cell
        # pellets
        for r in range(ROWS):
            for col in range(COLS):
                g = self.grid[r][col]
                if g == ".":
                    x = self.ox + col * c + c // 2
                    y = self.oy + r * c + c // 2
                    rad = max(2, int(c * 0.10))
                    pygame.draw.circle(surf, PELLET, (x, y), rad)
                elif g == "o":
                    x = self.ox + col * c + c // 2
                    y = self.oy + r * c + c // 2
                    rad = int(c * (0.20 + 0.03 * math.sin(self.t * 6.0)))
                    gl = self._sprite("pglow", int(c * 1.1), lambda w: L.make_glow((255, 170, 60), w, 0.8, 2.0))
                    if gl is not None:
                        surf.blit(gl, (x - gl.get_width() // 2, y - gl.get_height() // 2),
                                  special_flags=pygame.BLEND_RGB_ADD)
                    pygame.draw.circle(surf, POWER, (x, y), rad)
                    pygame.draw.circle(surf, (255, 244, 210), (x - rad // 3, y - rad // 3), max(1, rad // 3))
        # ghosts
        for g in self.ghosts:
            self._draw_ghost(surf, g)
        # pac
        if self.state != "dying" or self.over_t < 0.9:
            self._draw_pac(surf)
        # floating score pops
        for p in self.pops:
            a = max(0.0, min(1.0, p["t"]))
            su = self.f_pop.render(p["txt"], True, (255, 240, 200))
            su.set_alpha(int(255 * a))
            x = self.ox + int(p["c"] * c)
            y = self.oy + int(p["r"] * c) - int((1.2 - p["t"]) * self._px(40))
            surf.blit(su, (x - su.get_width() // 2, y))
        if self.level_fx > 0:
            tint = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
            tint.fill((90, 150, 255, int(40 * self.level_fx)))
            surf.blit(tint, (0, 0))
        if self.flash > 0:
            tint = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
            tint.fill((255, 236, 190, int(70 * self.flash / 0.35)))
            surf.blit(tint, (0, 0))
        self._hud(surf)
        if self.state == "over":
            self._game_over(surf)

    def _draw_pac(self, surf):
        c = self.cell
        cx = self.ox + int(self.pac["x"] * c + c / 2)
        cy = self.oy + int(self.pac["y"] * c + c / 2)
        rad = int(c * 0.44)
        mouth = 0.10 + 0.42 * self.pac["mouth"]
        d = self.pac["d"]
        ang = math.atan2(d[1], d[0])
        pts = [(cx, cy)]
        steps = 26
        for i in range(steps + 1):
            a = ang + mouth + (2 * math.pi - 2 * mouth) * i / steps
            pts.append((cx + rad * math.cos(a), cy + rad * math.sin(a)))
        pygame.draw.polygon(surf, PAC, pts)
        # a soft highlight so the body is not a flat disc
        pygame.draw.circle(surf, (255, 238, 150), (cx - rad // 3, cy - rad // 3), max(2, rad // 4))
        pygame.draw.polygon(surf, PAC, pts)

    def _draw_ghost(self, surf, g):
        c = self.cell
        cx = self.ox + int(g["x"] * c + c / 2)
        cy = self.oy + int(g["y"] * c + c / 2)
        w = int(c * 0.82)
        h = int(c * 0.84)
        x0 = cx - w // 2
        y0 = cy - h // 2
        fright = g["fright"] > 0
        if g["dead"] > 0:
            body = (200, 200, 210)
        elif fright:
            on = int(self.t * 8) % 2 == 0 if g["fright"] < 2.0 else False
            body = (240, 240, 250) if on else FRIGHT
        else:
            body = GHOSTS[g["i"] % len(GHOSTS)]
        rad = w // 2
        pygame.draw.circle(surf, body, (cx, y0 + rad), rad)
        pygame.draw.rect(surf, body, (x0, y0 + rad, w, h - rad - h // 6))
        # the wavy skirt
        n = 3
        sw = w / float(n)
        for i in range(n):
            xa = x0 + i * sw
            pygame.draw.polygon(surf, body, [(xa, y0 + h - h // 6),
                                             (xa + sw / 2, y0 + h),
                                             (xa + sw, y0 + h - h // 6)])
        if fright and g["dead"] <= 0:
            pygame.draw.circle(surf, WHITE, (cx - rad // 2, cy - rad // 5), max(2, rad // 4))
            pygame.draw.circle(surf, WHITE, (cx + rad // 2, cy - rad // 5), max(2, rad // 4))
            for i in range(4):
                pygame.draw.line(surf, WHITE, (cx - rad + i * rad // 2, cy + rad // 3),
                                 (cx - rad + i * rad // 2 + rad // 4, cy + rad // 6), max(1, rad // 8))
        elif g["dead"] > 0:
            pygame.draw.circle(surf, (70, 90, 200), (cx - rad // 2, cy - rad // 5), max(2, rad // 4))
            pygame.draw.circle(surf, (70, 90, 200), (cx + rad // 2, cy - rad // 5), max(2, rad // 4))
        else:
            d = g["d"]
            ex = int(d[0] * rad * 0.28)
            ey = int(d[1] * rad * 0.28)
            for sx in (-1, 1):
                px = cx + sx * rad // 2
                py = cy - rad // 5
                pygame.draw.circle(surf, WHITE, (px, py), max(2, int(rad * 0.42)))
                pygame.draw.circle(surf, (30, 60, 190), (px + ex, py + ey), max(1, int(rad * 0.20)))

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
        self._pill(surf, "%.1f" % self.pac_speed(), self.f_speed, ORANGE, left=True)
        self._pill(surf, "BEST {:,}".format(self.best), self.f_lat_small, (92, 72, 40),
                   left=True, top=54)

    def _game_over(self, surf):
        veil = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
        veil.fill((0, 0, 0, 200))
        surf.blit(veil, (0, 0))
        t1 = self.f_over.render("Game Over!", True, NEON)
        surf.blit(t1, (self.W // 2 - t1.get_width() // 2, int(self.H * 0.40)))
        t2 = self.f_head.render(L.ar("نقاطك: %d" % self.score), True, WHITE)
        surf.blit(t2, (self.W // 2 - t2.get_width() // 2,
                       int(self.H * 0.40) + t1.get_height() + self._px(30)))
