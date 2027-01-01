"""Tetris played by a strong planner (El-Tetris heuristic), rendered full screen.

The player never fakes anything: it evaluates every rotation/column, picks the best
landing by the El-Tetris weights, and then performs the moves one at a time so the
piece is seen sliding and rotating. Speed and reaction time get harder every level.
"""
import math
import json, os, random, time

import numpy as np
import pygame

COLS, ROWS = 10, 20
SHAPES = {
    "I": [[0, 0, 0, 0], [1, 1, 1, 1], [0, 0, 0, 0], [0, 0, 0, 0]],
    "J": [[1, 0, 0], [1, 1, 1], [0, 0, 0]],
    "L": [[0, 0, 1], [1, 1, 1], [0, 0, 0]],
    "O": [[1, 1], [1, 1]],
    "S": [[0, 1, 1], [1, 1, 0], [0, 0, 0]],
    "T": [[0, 1, 0], [1, 1, 1], [0, 0, 0]],
    "Z": [[1, 1, 0], [0, 1, 1], [0, 0, 0]],
}
COLORS = {
    "I": (34, 211, 238), "J": (96, 165, 250), "L": (251, 146, 60),
    "O": (250, 204, 21), "S": (163, 230, 53), "T": (167, 139, 250), "Z": (244, 114, 182),
}
CYAN = (34, 211, 238)
MAG = (244, 114, 182)
DIM = (150, 164, 194)


def rotations(shape):
    out, m = [], shape
    for _ in range(4):
        cells = [(r, c) for r, row in enumerate(m) for c, v in enumerate(row) if v]
        if cells not in out:
            out.append(cells)
        m = [list(row) for row in zip(*m[::-1])]
    return out


ROTS = {k: rotations(v) for k, v in SHAPES.items()}


BEST_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "logs", "tetris_best.json")


def load_best():
    try:
        with open(BEST_PATH, encoding="utf-8") as f:
            return int(json.load(f).get("best") or 0)
    except Exception:
        return 0


def save_best(v):
    try:
        os.makedirs(os.path.dirname(BEST_PATH), exist_ok=True)
        with open(BEST_PATH, "w", encoding="utf-8") as f:
            json.dump({"best": int(v)}, f)
    except Exception:
        pass


def log_game(final, best, level, lines):
    """One line per finished game, so the numbers on screen can be audited later."""
    try:
        p = os.path.join(os.path.dirname(BEST_PATH), "games.log")
        with open(p, "a", encoding="utf-8") as f:
            f.write("%s | game over score=%d best=%d level=%d lines=%d\n"
                    % (time.strftime("%Y-%m-%dT%H:%M:%S"), final, best, level, lines))
    except Exception:
        pass


def _features(board, landing_row, cleared):
    """El-Tetris style evaluation features on a 20x10 grid (1 = filled)."""
    b = board
    row_t = 0
    for r in range(ROWS):
        prev = 1
        for c in range(COLS):
            cur = b[r][c]
            if cur != prev:
                row_t += 1
            prev = cur
        if prev != 1:
            row_t += 1
    col_t = 0
    holes = 0
    for c in range(COLS):
        prev = 1
        seen = False
        for r in range(ROWS):
            cur = b[r][c]
            if cur and not seen:
                seen = True
            if seen and not cur:
                holes += 1
            if cur != prev:
                col_t += 1
            prev = cur
        if prev != 1:
            col_t += 1
    wells = 0
    for c in range(COLS):
        depth = 0
        for r in range(ROWS):
            if not b[r][c]:
                left = b[r][c - 1] if c > 0 else 1
                right = b[r][c + 1] if c < COLS - 1 else 1
                if left and right:
                    depth += 1
            else:
                if depth:
                    wells += depth * (depth + 1) / 2
                depth = 0
        if depth:
            wells += depth * (depth + 1) / 2
    return landing_row, cleared, row_t, col_t, holes, wells


W = (-4.500158825082766, 3.4181268101392694, -3.2178882868487753,
     -9.348695305445199, -7.899265427351652, -3.3855972247263626)


def score_board(board, landing_row, cleared):
    return sum(w * f for w, f in zip(W, _features(board, landing_row, cleared)))


class Tetris:
    name = "tetris"
    title = "تتريس"

    def __init__(self, w, h, rng=None):
        self.W, self.H = w, h
        self.rng = rng or random.Random()
        self.by = 176
        # fit the board to the surface we are given, leaving room for the chat band
        self.cell = min(86, max(56, (h - self.by - 28) // ROWS))
        self.bx = (w - COLS * self.cell) // 2
        self.f_big = pygame.font.Font(None, 76)
        self.f_mid = pygame.font.Font(None, 52)
        self.f_sm = pygame.font.Font(None, 38)
        self._bg = self._make_bg()
        self.best = load_best()      # highest score of this stream, kept across restarts
        self.final = 0
        self.reset()

    def resize(self, w, h):
        """Re-fit the board when the space it gets changes (chat band shown or hidden)."""
        if (w, h) == (self.W, self.H):
            return
        self.W, self.H = w, h
        self.cell = min(86, max(56, (h - self.by - 28) // ROWS))
        self.bx = (w - COLS * self.cell) // 2
        self._bg = self._make_bg()

    # ---------- board ----------
    def reset(self):
        self.board = [[0] * COLS for _ in range(ROWS)]
        self.lines = 0
        self.score = 0
        self.level = 6
        self.bag = []
        self.cur = None
        self.next = self._next_piece()
        self.flash = []
        self.over = False
        self.over_t = 0.0
        self.final = 0
        self.t = 0.0
        self.action_t = 0.0
        self.fall_t = 0.0
        self.soft = False
        self.plan = None
        self.chaos_t = 0.0
        self.control_t = 0.0
        self.spawn()

    def _next_piece(self):
        if not self.bag:
            self.bag = list(SHAPES.keys())
            self.rng.shuffle(self.bag)
        return self.bag.pop()

    def spawn(self):
        kind = self.next
        self.next = self._next_piece()
        self.cur = {"kind": kind, "rot": 0, "x": COLS // 2 - 2, "y": -1, "cells": ROTS[kind][0]}
        self.plan = None
        self.soft = False
        if self.collides(self.cur["cells"], self.cur["x"], self.cur["y"]):
            self.over = True
            self.over_t = 0.0
            self.final = self.score
            if self.score > self.best:
                self.best = self.score
                save_best(self.best)
            log_game(self.final, self.best, self.level, self.lines)

    def collides(self, cells, px, py):
        for (r, c) in cells:
            x, y = px + c, py + r
            if x < 0 or x >= COLS or y >= ROWS:
                return True
            if y >= 0 and self.board[y][x]:
                return True
        return False

    # ---------- planning ----------
    def best_move(self):
        best, best_s = None, None
        for ri, cells in enumerate(ROTS[self.cur["kind"]]):
            for px in range(-3, COLS + 3):
                if any(px + c < 0 or px + c >= COLS for (r, c) in cells):
                    continue
                py = -3
                if self.collides(cells, px, py):
                    continue
                while not self.collides(cells, px, py + 1):
                    py += 1
                nb = [row[:] for row in self.board]
                lowest = py
                for (r, c) in cells:
                    x, y = px + c, py + r
                    if y >= 0:
                        nb[y][x] = 1
                    lowest = max(lowest, y)
                full = [r for r in range(ROWS) if all(nb[r])]
                for r in full:
                    del nb[r]
                    nb.insert(0, [0] * COLS)
                s = score_board(nb, ROWS - lowest, len(full))
                if best_s is None or s > best_s:
                    best_s = s
                    best = (ri, px)
        return best

    # ---------- step ----------
    def update(self, dt):
        ev = []
        self.t += dt
        if self.over:
            self.over_t += dt
            if self.over_t > 3.2:
                self.reset()
            return ev
        if self.cur is None:
            self.spawn()
            return ev
        if self.control_t > 0:
            # a big real gift bought the next move: the piece waits for the gifter's column
            self.control_t = max(0.0, self.control_t - dt)
            return ev
        if self.plan is None:
            self.plan = self.best_move()
        speed = max(0.034, 0.72 - 0.048 * (self.level - 6))
        adelay = max(0.028, 0.100 - 0.008 * (self.level - 6))
        if self.chaos_t > 0:
            # a big real gift: 30 seconds where everything falls almost three times as fast
            self.chaos_t = max(0.0, self.chaos_t - dt)
            speed *= 0.4
            adelay *= 0.6
        self.action_t += dt
        if self.action_t >= adelay:
            self.action_t = 0.0
            tri, tx = self.plan
            if self.cur["rot"] != tri:
                nr = (self.cur["rot"] + 1) % 4
                cells = ROTS[self.cur["kind"]][nr]
                if not self.collides(cells, self.cur["x"], self.cur["y"]):
                    self.cur["rot"] = nr
                    self.cur["cells"] = cells
                    ev.append("rotate")
            elif self.cur["x"] != tx:
                step = 1 if tx > self.cur["x"] else -1
                if not self.collides(self.cur["cells"], self.cur["x"] + step, self.cur["y"]):
                    self.cur["x"] += step
                    ev.append("move")
                else:
                    self.plan = (self.cur["rot"], self.cur["x"])
            else:
                self.soft = True
        self.fall_t += dt * (7.0 if self.soft else 1.0)
        while self.fall_t >= speed:
            self.fall_t -= speed
            if not self.collides(self.cur["cells"], self.cur["x"], self.cur["y"] + 1):
                self.cur["y"] += 1
            else:
                ev += self.lock()
                break
        return ev

    # ---------- gift effects (only ever called for a real gift event) ----------
    def gift_drop(self):
        """Small gift: the piece is slammed straight down and locked where it lands."""
        if self.over or not self.cur:
            return
        while not self.collides(self.cur["cells"], self.cur["x"], self.cur["y"] + 1):
            self.cur["y"] += 1
        self.lock()

    def gift_clear(self):
        """Mid gift: the lowest filled row is cleared for the gifter."""
        if self.over:
            return
        rows = [r for r in range(ROWS) if any(self.board[r])]
        if not rows:
            return
        r = rows[-1]
        del self.board[r]
        self.board.insert(0, [0] * COLS)
        self.lines += 1
        self.score += 100 * self.level
        self.flash = [(r, 0.22)]
        lvl = 6 + self.lines // 5
        if lvl > self.level:
            self.level = lvl

    def pause_for_control(self, seconds=15.0):
        """Freeze the piece: a viewer who sent a big gift is choosing where it goes."""
        self.control_t = max(self.control_t, float(seconds))

    def place_in_column(self, col):
        """Put the waiting piece into the column the gifter picked (0-based) and drop it."""
        if self.over or not self.cur or not (0 <= col < COLS):
            return False
        minc = min(c for (r, c) in self.cur["cells"])
        maxc = max(c for (r, c) in self.cur["cells"])
        x = col - minc
        if x < 0 or x + maxc >= COLS:
            return False
        if self.collides(self.cur["cells"], x, self.cur["y"]):
            return False
        self.cur["x"] = x
        self.control_t = 0.0
        self.gift_drop()
        return True

    def chaos(self, seconds=30.0):
        """Big gift: thirty seconds of chaos, the stack starts racing."""
        self.chaos_t = max(self.chaos_t, float(seconds))

    def lock(self):
        ev = ["lock"]
        col = COLORS[self.cur["kind"]]
        for (r, c) in self.cur["cells"]:
            y, x = self.cur["y"] + r, self.cur["x"] + c
            if 0 <= y < ROWS and 0 <= x < COLS:
                self.board[y][x] = col
        full = [r for r in range(ROWS) if all(self.board[r])]
        if full:
            for r in full:
                del self.board[r]
                self.board.insert(0, [0] * COLS)
            self.flash = [(r, 0.22) for r in full]
            n = len(full)
            self.lines += n
            self.score += [0, 100, 300, 500, 800][min(n, 4)] * self.level
            ev.append("tetris" if n >= 4 else "clear")
            lvl = 6 + self.lines // 5
            if lvl > self.level:
                self.level = lvl
                ev.append("level")
        self.spawn()
        return ev

    # ---------- drawing ----------
    def _make_bg(self):
        s = pygame.Surface((self.W, self.H))
        top, bot = (7, 9, 18), (16, 12, 30)
        for y in range(self.H):
            k = y / self.H
            s.fill((int(top[0] + (bot[0] - top[0]) * k),
                    int(top[1] + (bot[1] - top[1]) * k),
                    int(top[2] + (bot[2] - top[2]) * k)), (0, y, self.W, 1))
        g = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
        for x in range(0, self.W, 54):
            pygame.draw.line(g, (40, 60, 110, 22), (x, 0), (x, self.H))
        for y in range(0, self.H, 54):
            pygame.draw.line(g, (40, 60, 110, 22), (0, y), (self.W, y))
        s.blit(g, (0, 0))
        rng = np.random.RandomState(9)
        for _ in range(120):
            x, y = int(rng.randint(0, self.W)), int(rng.randint(0, self.H))
            r = int(rng.choice([1, 1, 2, 3]))
            p = pygame.Surface((r * 6, r * 6), pygame.SRCALPHA)
            pygame.draw.circle(p, (200, 230, 255, int(rng.randint(30, 110))), (r * 3, r * 3), r)
            s.blit(p, (x, y))
        return s

    def _block(self, surf, x, y, col, size=None, active=False):
        size = size or self.cell
        w = size - 4
        body = pygame.Surface((w, w), pygame.SRCALPHA)
        pygame.draw.rect(body, (col[0] // 3, col[1] // 3, col[2] // 3, 255), (0, 0, w, w), border_radius=9)
        pygame.draw.rect(body, (col[0], col[1], col[2], 255), (3, 3, w - 6, w - 6), border_radius=8)
        pygame.draw.rect(body, (min(255, col[0] + 70), min(255, col[1] + 70), min(255, col[2] + 70), 210),
                         (7, 7, w - 14, max(6, w // 5)), border_radius=5)
        if active:
            pygame.draw.rect(body, (255, 255, 255, 235), (0, 0, w, w), 3, border_radius=9)
        surf.blit(body, (x + 2, y + 2))

    def draw(self, surf):
        surf.blit(self._bg, (0, 0))
        # frame
        fr = pygame.Rect(self.bx - 10, self.by - 10, COLS * self.cell + 20, ROWS * self.cell + 20)
        pygame.draw.rect(surf, (9, 12, 24), fr, border_radius=18)
        if self.chaos_t > 0:
            glow = 2 + int(3 * abs(math.sin(self.t * 6)))
            pygame.draw.rect(surf, MAG, fr.inflate(12, 12), 4 + glow, border_radius=20)
        pygame.draw.rect(surf, CYAN, fr, 4, border_radius=18)
        for r in range(ROWS):
            for c in range(COLS):
                pygame.draw.rect(surf, (255, 255, 255, 12),
                                 (self.bx + c * self.cell, self.by + r * self.cell, self.cell, self.cell), 1)
        for r in range(ROWS):
            for c in range(COLS):
                if self.board[r][c]:
                    self._block(surf, self.bx + c * self.cell, self.by + r * self.cell, self.board[r][c])
        for (r, life) in self.flash:
            a = int(120 * max(0.0, life / 0.22))
            s = pygame.Surface((COLS * self.cell, self.cell), pygame.SRCALPHA)
            s.fill((255, 255, 255, a))
            surf.blit(s, (self.bx, self.by + r * self.cell))
        self.flash = [(r, life - 1 / 30.0) for (r, life) in self.flash if life > 0]
        if self.cur and not self.over:
            # ghost
            gy = self.cur["y"]
            while not self.collides(self.cur["cells"], self.cur["x"], gy + 1):
                gy += 1
            for (r, c) in self.cur["cells"]:
                y = gy + r
                if y >= 0:
                    pygame.draw.rect(surf, COLORS[self.cur["kind"]],
                                     (self.bx + (self.cur["x"] + c) * self.cell + 4,
                                      self.by + y * self.cell + 4, self.cell - 8, self.cell - 8), 2, border_radius=6)
            for (r, c) in self.cur["cells"]:
                y = self.cur["y"] + r
                if y >= 0:
                    self._block(surf, self.bx + (self.cur["x"] + c) * self.cell, self.by + y * self.cell,
                                COLORS[self.cur["kind"]])
        # HUD
        self._txt(surf, "SCORE", 32, DIM, (34, 26))
        self._txt(surf, "{:,}".format(self.score), 58, CYAN, (34, 56))
        self._txt(surf, "BEST {:,}".format(max(self.best, self.score)), 40, (255, 214, 102), (34, 118))
        self._txt(surf, "LEVEL", 32, DIM, (440, 26))
        self._txt(surf, str(self.level), 58, MAG, (440, 56))
        self._txt(surf, "LINES", 32, DIM, (700, 26))
        self._txt(surf, str(self.lines), 58, (238, 244, 255), (700, 56))
        # next box
        nb = pygame.Rect(self.W - 156, 44, 118, 118)
        pygame.draw.rect(surf, (9, 12, 24), nb, border_radius=14)
        pygame.draw.rect(surf, (167, 139, 250), nb, 3, border_radius=14)
        self._txt(surf, "NEXT", 26, DIM, (nb.centerx, 14), center=True)
        if self.next:
            cells = ROTS[self.next][0]
            cs = 27
            minc = min(c for (r, c) in cells)
            maxc = max(c for (r, c) in cells)
            minr = min(r for (r, c) in cells)
            maxr = max(r for (r, c) in cells)
            ox = nb.centerx - (maxc - minc + 1) * cs // 2
            oy = nb.centery - (maxr - minr + 1) * cs // 2
            for (r, c) in cells:
                self._block(surf, ox + (c - minc) * cs, oy + (r - minr) * cs, COLORS[self.next], cs)
        if self.over:
            cw, ch = 620, 300
            cx, cy = (self.W - cw) // 2, (self.H - ch) // 2
            panel = pygame.Surface((cw, ch), pygame.SRCALPHA)
            panel.fill((8, 10, 22, 225))
            surf.blit(panel, (cx, cy))
            pygame.draw.rect(surf, MAG, (cx, cy, cw, ch), 4, border_radius=20)
            self._txt(surf, "GAME OVER", 84, MAG, (self.W // 2, cy + 34), center=True)
            self._txt(surf, "SCORE  {:,}".format(self.final), 60, CYAN, (self.W // 2, cy + 122), center=True)
            self._txt(surf, "BEST  {:,}".format(max(self.best, self.final)), 60, (255, 214, 102),
                      (self.W // 2, cy + 196), center=True)

    def _txt(self, surf, s, size, col, pos, right=False, center=False):
        f = pygame.font.Font(None, size)
        su = f.render(s, True, col)
        if right:
            pos = (pos[0] - su.get_width(), pos[1])
        elif center:
            pos = (pos[0] - su.get_width() // 2, pos[1])
        surf.blit(su, pos)
