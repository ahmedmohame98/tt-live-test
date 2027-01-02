#!/usr/bin/env python3
"""Live scene over the user's neon-room background: chat + greeting + subtle motion."""
import os, re, sys, math, wave, subprocess, random, argparse, json, asyncio

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
import numpy as np
import pygame
import arabic_reshaper
from bidi.algorithm import get_display

W, H, FPS, SR = 1080, 1920, 30, 44100
HERE = os.path.dirname(os.path.abspath(__file__))
IMG = os.path.join(HERE, "bg.jpg")

CY = (34, 211, 238)
MG = (244, 114, 182)
VI = (167, 139, 250)
WH = (238, 244, 255)
DIM = (150, 164, 194)
RED = (255, 48, 86)

FD = os.path.join(HERE, "fonts") + "/"


def _pick(*paths):
    for p in paths:
        if os.path.exists(p):
            return p
    return paths[-1]


F_AR = _pick(FD + "NotoSansArabic-Regular.ttf", "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf")
F_ARB = _pick(FD + "NotoSansArabic-Bold.ttf", "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf")
F_LAT = _pick(FD + "LiberationSans-Bold.ttf", "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf")

_ac, _tc = {}, {}


def ar(s):
    if s not in _ac:
        _ac[s] = get_display(arabic_reshaper.reshape(s))
    return _ac[s]


def text_surf(s, font, color):
    k = (s, id(font), color)
    su = _tc.get(k)
    if su is None:
        su = font.render(s, True, color)
        _tc[k] = su
    return su


def blit_r(surf, s, font, color, right_x, y, alpha=255):
    su = text_surf(s, font, color)
    if alpha < 255:
        su = su.copy()
        su.set_alpha(alpha)
    surf.blit(su, (right_x - su.get_width(), y))
    return su.get_width()


BLESS = "صَلِّي عَلَى النَّبِيِّ مُحَمَّد ﷺ"
_bless_cache = {}


def draw_bless(surf, y=14, size=36):
    """The line the owner asked for, on every frame of every game: صلّي على النبي محمد ﷺ.
    Still, quiet, top centre, clear of the score on the left and the wave on the right."""
    key = (surf.get_width(), y, size)
    su = _bless_cache.get(key)
    if su is None:
        f = pygame.font.Font(F_AR, size)
        main = text_surf(ar(BLESS), f, (246, 233, 196))
        sh = text_surf(ar(BLESS), f, (0, 0, 0))
        w, h = main.get_width(), main.get_height()
        su = pygame.Surface((w + 8, h + 8), pygame.SRCALPHA)
        sh = sh.copy()
        sh.set_alpha(150)
        su.blit(sh, (4, 4))
        su.blit(main, (2, 2))
        _bless_cache[key] = su
    surf.blit(su, ((surf.get_width() - su.get_width()) // 2, y))
    return su.get_width()


def blit_c(surf, s, font, color, cx, y, alpha=255):
    su = text_surf(s, font, color)
    if alpha < 255:
        su = su.copy()
        su.set_alpha(alpha)
    surf.blit(su, (cx - su.get_width() // 2, y))
    return su.get_width()


def make_glow(color, radius, peak=0.5, power=2.2):
    n = radius * 2
    yy, xx = np.mgrid[0:n, 0:n]
    d = np.sqrt((xx - radius) ** 2 + (yy - radius) ** 2) / radius
    a = np.clip(1.0 - d, 0, 1) ** power * peak
    arr = np.zeros((n, n, 4), dtype=np.uint8)
    for i in range(3):
        arr[..., i] = (color[i] * a).astype(np.uint8)
    arr[..., 3] = 255
    return pygame.image.frombuffer(np.ascontiguousarray(arr.transpose(1, 0, 2)).tobytes(), (n, n), "RGBA")


REPLY_Y = 700


def wrap_text(text, font, maxw):
    words = text.split()
    lines, cur = [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if not cur or font.size(ar(t))[0] <= maxw:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def panel(size, fill, border, radius, bw=3):
    s = pygame.Surface(size, pygame.SRCALPHA)
    r = pygame.Rect(0, 0, size[0], size[1])
    pygame.draw.rect(s, fill, r, border_radius=radius)
    if border:
        pygame.draw.rect(s, border, r, width=bw, border_radius=radius)
    return s


class XO:
    """Real tic-tac-toe board: viewers move by typing a cell number in chat."""

    WINS = [(0,1,2),(3,4,5),(6,7,8),(0,3,6),(1,4,7),(2,5,8),(0,4,8),(2,4,6)]

    def __init__(self):
        self.reset(0.0)
        self.last_move = 0.0
        self.winner = None
        self.win_line = None

    def reset(self, t):
        self.cells = [None] * 9
        self.turn = "X"
        self.winner = None
        self.win_line = None
        self.last_move = t

    def empty(self):
        return [i for i, c in enumerate(self.cells) if c is None]

    def check(self):
        for line in self.WINS:
            a, b, c = line
            if self.cells[a] and self.cells[a] == self.cells[b] == self.cells[c]:
                self.winner = self.cells[a]
                self.win_line = line
                return self.winner
        if not self.empty():
            self.winner = "draw"
        return self.winner

    def viewer_move(self, idx, t):
        if self.winner or not (0 <= idx <= 8) or self.cells[idx]:
            return False
        self.cells[idx] = "X"
        self.turn = "O"
        self.last_move = t
        self.check()
        return True

    def bot_move(self, t):
        if self.winner:
            return None
        for who in ("O", "X"):
            for line in self.WINS:
                vals = [self.cells[i] for i in line]
                if vals.count(who) == 2 and vals.count(None) == 1:
                    i = line[vals.index(None)]
                    if who == "O":
                        self.cells[i] = "O"; self.turn = "X"; self.last_move = t; self.check(); return i
        if self.cells[4] is None:
            self.cells[4] = "O"; self.turn = "X"; self.last_move = t; self.check(); return 4
        for i in (0, 2, 6, 8, 1, 3, 5, 7):
            if self.cells[i] is None:
                self.cells[i] = "O"; self.turn = "X"; self.last_move = t; self.check(); return i
        return None


def parse_cell(text):
    t = (text or "").strip().translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    if not t:
        return None
    m = re.search(r"[1-9]", t)
    if m:
        return int(m.group()) - 1
    m = re.search(r"([a-cA-C])\s*([1-3])", t)
    if m:
        col = "abc".index(m.group(1).lower()); row = int(m.group(2)) - 1
        return row * 3 + col
    return None


class Scene:
    def __init__(self, image=IMG, zoom=1.02):
        pygame.init()
        pygame.display.set_mode((1, 1))
        self.img_path = image
        self.zoom = zoom
        self._mtime = 0
        self.load_bg()
        self._tick = 0
        self.surf = pygame.Surface((W, H))
        self.f_live = pygame.font.Font(F_LAT, 38)
        self.f_num = pygame.font.Font(F_LAT, 32)
        self.f_handle = pygame.font.Font(F_LAT, 32)
        self.f_name = pygame.font.Font(F_ARB, 36)
        self.f_chat = pygame.font.Font(F_AR, 38)
        self.f_head = pygame.font.Font(F_ARB, 34)
        self.f_small = pygame.font.Font(F_AR, 30)
        self.f_greet = pygame.font.Font(F_ARB, 54)
        self.f_greet_s = pygame.font.Font(F_AR, 30)
        self.f_lat = pygame.font.Font(FD + "LiberationSans-Bold.ttf", 30)
        self.chat_panel = panel((500, 500), (3, 5, 10, 205), (34, 211, 238), 28, 4)
        self.banner = panel((964, 186), (8, 18, 30, 196), CY, 30)
        self.glow_mag = make_glow(MG, 420, 0.22, 2.6)
        self.glow_cyan = make_glow(CY, 300, 0.20, 2.6)
        self.led = make_glow((255, 120, 160), 70, 0.9, 2.0)
        rng = np.random.RandomState(3)
        self.noise = []
        for _ in range(4):
            n = (rng.randn(H // 2, W // 2, 1) * 2 + 128).clip(0, 255).astype(np.uint8)
            n = np.repeat(n, 3, axis=2)
            self.noise.append(pygame.transform.smoothscale(
                pygame.image.frombuffer(n.tobytes(), (W // 2, H // 2), "RGB").convert(), (W, H)))
        self.msgs = []
        self.joins = []
        self.xo = XO()
        self.xo_panel = panel((470, 520), (3, 5, 10, 200), (34, 211, 238), 26, 4)
        self.xo_win_panel = panel((470, 520), (10, 30, 20, 210), (120, 255, 160), 26, 4)
        self.viewers = 0
        self.real_viewers = None
        self.gifts = 0
        self.goal = 10
        self.reply = None
        # ---- real gifts only: nothing below is ever touched without a real gift event ----
        self.gift = None                 # the newest gift, on screen for a few seconds
        self.gift_log = []               # (t, user, name, count, diamonds)
        self.gifters = {}                # viewer -> diamonds this session
        self.session_diamonds = 0
        self.goal_diamonds = int(os.environ.get("GIFT_GOAL", "300"))
        self.bottom_reserved = 0         # pixels at the bottom the game must not cover
        self.control = None              # a real big gifter is choosing the next move
        self.streak = None               # the same viewer sending gifts back to back
        self.f_gift = pygame.font.Font(F_ARB, 40)
        self.f_min = pygame.font.Font(F_AR, 26)
        self.f_min_lat = pygame.font.Font(FD + "LiberationSans-Bold.ttf", 26)
        self.f_med = pygame.font.Font(F_ARB, 30)
        self.f_med_lat = pygame.font.Font(FD + "LiberationSans-Bold.ttf", 30)

    def load_bg(self):
        img = pygame.image.load(self.img_path)
        self._bgimg = img
        self._zimg = None
        self._zcur = 0.0
        iw, ih = img.get_size()
        sc = max(W / iw, H / ih) * self.zoom
        self.bg = pygame.transform.smoothscale(img, (int(iw * sc), int(ih * sc)))
        self.bw, self.bh = self.bg.get_size()
        self.ox = (self.bw - W) // 2
        self.oy = (self.bh - H) // 2
        try:
            self._mtime = os.path.getmtime(self.img_path)
        except OSError:
            self._mtime = 0

    def maybe_reload_bg(self):
        self._tick += 1
        if self._tick % 30:
            return
        try:
            m = os.path.getmtime(self.img_path)
        except OSError:
            return
        if m != self._mtime:
            try:
                self.load_bg()
                print("BG RELOADED", flush=True)
            except Exception as e:
                print("BG RELOAD FAIL", e, flush=True)

    def add(self, t, kind, name, text=None, color=WH):
        if kind == "join":
            self.viewers += 1
            self.joins.append((t, name))
            self.msgs.append({"t": t, "name": name, "text": "انضم للبث", "color": CY, "kind": "join"})
        else:
            self.msgs.append({"t": t, "name": name, "text": text, "color": color, "kind": "chat"})

    def say_reply(self, t, name, text):
        self.reply = {"t": t, "name": name, "text": text,
                      "lines": wrap_text(text, self.f_chat, 444)[:3]}

    def draw_reply(self, t):
        r = self.reply
        if r is None:
            return
        age = t - r["t"]
        life = 5.0
        if age >= life:
            self.reply = None
            return
        a = int(255 * min(1.0, age / 0.28, (life - age) / 0.45))
        lines = r["lines"]
        h = 76 + 46 * len(lines)
        p = panel((500, h), (8, 16, 26, 218), (244, 114, 182), 24, 4)
        if a < 255:
            p = p.copy()
            p.set_alpha(a)
        s = self.surf
        s.blit(p, (544, REPLY_Y))
        blit_r(s, ar("رد"), self.f_small, MG, 1022, REPLY_Y + 14, a)
        y = REPLY_Y + 54
        for ln in lines:
            blit_r(s, ar(ln), self.f_chat, WH, 1022, y, a)
            y += 46

    AR_CHARS = re.compile(r"[\u0600-\u06FF]")

    def _runs(self, text):
        """Visual chunks for one line: each Arabic word is its own chunk laid out right to
        left, while runs of Latin words and numbers stay together and keep their own order,
        so "14 / 300" never comes out as "300 / 14"."""
        out = []
        for tok in text.split():
            if self.AR_CHARS.search(tok):
                out.append([tok, True])
            elif out and not out[-1][1]:
                out[-1][0] = out[-1][0] + " " + tok
            else:
                out.append([tok, False])
        return out

    def blit_line(self, surf, text, right_x, y, color, alpha=255, f_ar=None, f_lat=None):
        """One line of real chat text, right aligned. Arabic and Latin need different fonts
        (the Arabic font has no Latin glyphs and draws boxes), so each word uses the font
        that can actually render it."""
        text = (text or "").strip()
        # drop emoji and other glyphs no font here can draw (they show as empty boxes)
        text = "".join(ch for ch in text if ch.isascii() or "\u0600" <= ch <= "\u06FF" or ch in "،؛؟").strip()
        if not text:
            return
        f_ar = f_ar or self.f_small
        f_lat = f_lat or self.f_lat
        if not self.AR_CHARS.search(text):
            img = f_lat.render(text, True, color)
            if alpha < 255:
                img = img.copy()
                img.set_alpha(alpha)
            surf.blit(img, (right_x - img.get_width(), y))
            return
        if not re.search(r"[A-Za-z0-9]", text):
            # a line that is all Arabic: reshape and reorder it as one piece, the way the
            # font expects, so every join and every mark lands where it belongs
            img = f_ar.render(ar(text), True, color)
            if alpha < 255:
                img = img.copy()
                img.set_alpha(alpha)
            surf.blit(img, (right_x - img.get_width(), y))
            return
        space = f_ar.size(" ")[0]
        x = right_x
        for tok, is_ar in self._runs(text):
            f = f_ar if is_ar else f_lat
            img = f.render(ar(tok) if is_ar else tok, True, color)
            if alpha < 255:
                img = img.copy()
                img.set_alpha(alpha)
            x -= img.get_width()
            surf.blit(img, (x, y))
            x -= space

    def blit_row(self, surf, text, right_x, y, color, f_ar=None, f_lat=None, alpha=255):
        """One compact row, right aligned: every chunk is cropped to its own ink and the
        chunks share one baseline. The Arabic font's line box is twice its glyph height, so
        three rows only fit in the strip if the empty part of the box is dropped."""
        f_ar = f_ar or self.f_min
        f_lat = f_lat or self.f_min_lat
        text = (text or "").strip()
        if not text:
            return
        base = max(f_ar.get_ascent(), f_lat.get_ascent())
        sp = f_ar.size(" ")[0]
        x = right_x
        runs = self._runs(text) if self.AR_CHARS.search(text) else [[text, False]]
        for tok, is_ar in runs:
            f = f_ar if is_ar else f_lat
            full = f.render(ar(tok) if is_ar else tok, True, color)
            ink = full.get_bounding_rect()
            if ink.width <= 0:
                continue
            # crop the empty top and bottom only: cropping the sides would eat the space
            # between words and the words would run into each other
            piece = full.subsurface((0, ink.top, full.get_width(), max(1, ink.height))).copy()
            if alpha < 255:
                piece.set_alpha(alpha)
            x -= piece.get_width()
            # every chunk shares one baseline: its own ascent is what puts it there
            surf.blit(piece, (x, y + base - f.get_ascent() + ink.top))
            x -= sp

    def line_w(self, text, f_ar=None, f_lat=None):
        """Width of one line drawn by blit_line, measured the same way it is drawn."""
        text = (text or "").strip()
        if not text:
            return 0
        f_ar = f_ar or self.f_small
        f_lat = f_lat or self.f_lat
        if not self.AR_CHARS.search(text):
            return f_lat.size(text)[0]
        if not re.search(r"[A-Za-z0-9]", text):
            return f_ar.size(ar(text))[0]
        sp = f_ar.size(" ")[0]
        tot = 0
        for tok, is_ar in self._runs(text):
            tot += (f_ar.size(ar(tok))[0] if is_ar else f_lat.size(tok)[0]) + sp
        return max(0, tot - sp)

    def _fit(self, lines, font, cap):
        """Keep each line inside the cap, cutting the tail with an ellipsis when needed."""
        out = []
        for ln in lines:
            if font.size(ar(ln))[0] <= cap:
                out.append(ln)
                continue
            s2 = ln
            while s2 and font.size(ar(s2 + "…"))[0] > cap:
                s2 = s2[:-1]
            out.append((s2 + "…") if s2 else "")
        return out

    def has_chat(self, t):
        """True when there is something real to show under the board: a live reply or a
        comment from the last 90 seconds. Otherwise the game gets the whole screen."""
        if self.reply is not None and (t - self.reply["t"]) < 6.0:
            return True
        return any(m.get("kind") == "chat" and t - m["t"] <= 90 for m in self.msgs)

    # ---------- gifts ----------
    def gift_event(self, t, user, name, count, diamonds):
        """One real gift from a real viewer. The session total, the gifter's place on the
        board and the on-screen thank-you all come from these numbers, never from anything
        we made up."""
        count = max(1, int(count or 1))
        diamonds = max(0, int(diamonds or 0))
        value = diamonds * count
        self.gift = {"t": t, "user": user, "name": name or "هدية", "count": count, "value": value}
        self.gift_log.append((t, user, name, count, value))
        if len(self.gift_log) > 400:
            del self.gift_log[:150]
        self.session_diamonds += value
        self.gifters[user] = self.gifters.get(user, 0) + value
        self.gifts += 1

    def streak_event(self, t, user, n):
        """The same viewer sent another gift in the same run: count it on screen."""
        self.streak = {"t": t, "user": user, "n": int(n)}

    def top_gifters(self, n=3):
        return sorted(self.gifters.items(), key=lambda kv: (-kv[1], kv[0]))[:n]

    def draw_giftbar(self, surf, t, y0, h=140):
        """Bottom strip of the game: this session's gift goal, the thank-you for the newest
        real gift, and the three viewers who really sent the most. Everything here comes
        from real gift events; on a quiet session it says so."""
        surf.blit(panel((W, h), (6, 9, 18, 236), (44, 74, 116), 0, 2), (0, y0))
        pygame.draw.line(surf, (44, 74, 116), (0, y0), (W, y0), 2)
        c = self.control
        if c is not None and t < c["until"]:
            # a gifter bought the next move: the countdown takes the whole strip, because it
            # is the one thing a viewer has to read and act on right now
            left = max(0, int(c["until"] - t + 0.999))
            self.blit_row(surf, "%s اختار مكان القطعة - اكتب رقم العمود (1-10) - عندك %d ثانية"
                          % (c["user"][:12], left), 1046, y0 + 14, (120, 255, 160),
                          self.f_min, self.f_min_lat)
            span = max(1.0, float(c.get("span") or 15.0))
            cb = pygame.Rect(30, y0 + 78, 1016, 30)
            pygame.draw.rect(surf, (16, 22, 38), cb, border_radius=15)
            fw = max(18, int(cb.width * min(1.0, max(0.0, (c["until"] - t) / span))))
            pygame.draw.rect(surf, (120, 255, 160), (cb.x, cb.y, fw, cb.height), border_radius=15)
            pygame.draw.rect(surf, (58, 76, 108), cb, 2, border_radius=15)
            return
        if c is not None:
            self.control = None
        # left: the session goal and its bar
        self.blit_row(surf, "هدف الجلسة  %d / %d" % (self.session_diamonds, self.goal_diamonds),
                      492, y0, (255, 214, 102), self.f_med, self.f_med_lat)
        bar = pygame.Rect(30, y0 + 54, 462, 26)
        pygame.draw.rect(surf, (16, 22, 38), bar, border_radius=14)
        if self.goal_diamonds > 0 and self.session_diamonds > 0:
            fw = max(24, int(bar.width * min(1.0, self.session_diamonds / self.goal_diamonds)))
            pygame.draw.rect(surf, (255, 214, 102), (bar.x, bar.y, fw, bar.height), border_radius=14)
        pygame.draw.rect(surf, (58, 76, 108), bar, 2, border_radius=14)
        # left: a live streak if there is one, else the thank-you for the newest real gift
        st = self.streak
        streak_on = st is not None and st["n"] >= 2 and (t - st["t"]) < 9.0
        g = self.gift
        if streak_on:
            self.blit_row(surf, "%s وصل %d هدايا" % (st["user"][:14], st["n"]),
                          492, y0 + 84, (255, 214, 102), self.f_med, self.f_med_lat)
        elif g is not None and (t - g["t"]) < 9.0:
            head = "شكراً " + g["user"][:18]
            what = g["name"] if g["count"] <= 1 else "%s ×%d" % (g["name"], g["count"])
            line = head + ("  " + what if what else "")
            while self.line_w(line, self.f_med, self.f_med_lat) > 462 and len(what) > 4:
                what = what[:-1]
                line = head + "  " + what
            a = int(245 * min(1.0, (t - g["t"]) / 0.2, (9.0 - (t - g["t"])) / 0.6))
            self.blit_row(surf, line, 492, y0 + 84, (255, 214, 102), self.f_med, self.f_med_lat, a)
        elif g is not None and (t - g["t"]) >= 9.0:
            self.gift = None
        pygame.draw.line(surf, (44, 74, 116), (524, y0 + 14), (524, y0 + h - 14), 2)
        # right: the three viewers who really sent the most
        top = self.top_gifters(3)
        if not top:
            self.blit_row(surf, "لسه مفيش هدايا في الجلسة دي", 1046, y0 + 50, (120, 134, 160))
            return
        yy = y0 + 14
        for i, (name, val) in enumerate(top, 1):
            self.blit_row(surf, "%d. %s - %d" % (i, name[:16], val), 1046, yy, (238, 244, 255))
            yy += 36

    def draw_chat_band(self, surf, t, y0=1620, h=300):
        """Bottom band for game mode: the real comment with its author's own name, and our
        reply in a bubble sized to its own text. It sits below the board, so it never covers
        the game, and both boxes are translucent so they read as an overlay."""
        bg = pygame.Surface((W, h), pygame.SRCALPHA)
        bg.fill((6, 9, 18, 200))
        surf.blit(bg, (0, y0))
        pygame.draw.line(surf, CY, (0, y0), (W, y0), 3)
        right = W - 40
        cap = int(W * 0.70)
        y = y0 + 12
        r = self.reply
        if r is not None:
            age = t - r["t"]
            life = 6.0
            if age >= life:
                self.reply = None
            else:
                a = int(240 * min(1.0, age / 0.25, (life - age) / 0.5))
                txt = r["text"]
                if r["name"] and txt.startswith(r["name"]):
                    txt = txt[len(r["name"]):].lstrip(" ،:،")
                lines = self._fit(wrap_text(txt, self.f_small, cap - 56)[:2], self.f_small, cap - 56)
                lw = max([self.f_small.size(ar(l))[0] for l in lines] + [0])
                lab = self.f_small.size(ar("رد"))[0]
                nm = self.f_small.size(ar(r["name"][:22]))[0] if r["name"] else 0
                w = min(cap, max(lw, lab + nm + 24) + 56)
                hh = 30 + 46 * max(1, len(lines)) + 18
                p = panel((w, hh), (28, 8, 22, 196), MG, 18, 3)
                if a < 255:
                    p = p.copy()
                    p.set_alpha(a)
                x = right - w
                surf.blit(p, (x, y))
                blit_r(surf, ar("رد"), self.f_small, MG, right - 20, y + 8, a)
                if r["name"]:
                    blit_r(surf, ar(r["name"][:22]), self.f_small, CY, right - 20 - lab - 20, y + 8, a)
                yy = y + 44
                for ln in lines:
                    self.blit_line(surf, ln, right - 20, yy, WH, a)
                    yy += 46
                y += hh + 14
        chats = [m for m in self.msgs if m.get("kind") == "chat" and t - m["t"] <= 90][-2:]
        for m in chats:
            line = "%s: %s" % (m["name"], m["text"])
            ln = self._fit(wrap_text(line, self.f_small, cap - 44)[:1], self.f_small, cap - 44)
            if not ln or not ln[0]:
                continue
            lw = (self.f_small.size(ar(ln[0]))[0] if self.AR_CHARS.search(ln[0])
                  else self.f_lat.size(ln[0])[0])
            w = min(cap, lw + 44)
            p = panel((w, 58), (6, 12, 22, 188), (44, 74, 116), 14, 2)
            surf.blit(p, (right - w, y))
            self.blit_line(surf, ln[0], right - 20, y + 10, (206, 216, 236), 255)
            y += 66

    def draw_reply_game(self, surf, t):
        """Reply bubble for game mode: a low, wide strip at the bottom so it never hides the
        board, fading out on its own after a few seconds."""
        r = self.reply
        if r is None:
            return
        age = t - r["t"]
        life = 6.0
        if age >= life:
            self.reply = None
            return
        a = int(232 * min(1.0, age / 0.25, (life - age) / 0.5))
        lines = wrap_text(r["text"], self.f_small, 860)[:2]
        h = 92 + 44 * len(lines)
        y = H - self.bottom_reserved - h - 16
        p = panel((1010, h), (6, 12, 22, 212), MG, 22, 3)
        if a < 255:
            p = p.copy()
            p.set_alpha(a)
        surf.blit(p, (35, y))
        blit_r(surf, ar("رد"), self.f_small, MG, 1020, y + 14, a)
        blit_r(surf, ar(r["name"][:24]), self.f_small, CY, 890, y + 14, a)
        yy = y + 58
        for ln in lines:
            blit_r(surf, ar(ln), self.f_small, WH, 1020, yy, a)
            yy += 44

    def active_greet(self, t):
        c = [j for j in self.joins if j[0] <= t and t - j[0] <= 4.0]
        return c[-1] if c else None

    def draw_bg(self, t):
        # slow continuous zoom (1.00 -> 1.06 over 5 minutes, cosine so it never jumps)
        z = self.zoom * (1.0 + 0.06 * (0.5 - 0.5 * math.cos(2 * math.pi * (t % 300.0) / 300.0)))
        if getattr(self, "_zimg", None) is None or abs(z - getattr(self, "_zcur", 0.0)) > 0.0015:
            iw, ih = self._bgimg.get_size()
            sc = max(W / iw, H / ih) * z
            self._zimg = pygame.transform.smoothscale(self._bgimg, (int(iw * sc), int(ih * sc)))
            self._zcur = z
        bw, bh = self._zimg.get_size()
        self.surf.blit(self._zimg, (-(bw - W) // 2, -(bh - H) // 2))

    def draw_motion(self, t):
        s = self.surf
        # mic LED pulse only - no colour wash on the photo
        p = 0.6 + 0.4 * math.sin(t * 3.4)
        led = self.led.copy()
        led.set_alpha(int(110 + 80 * p))
        s.blit(led, (838 - 70, 1552 - 70), special_flags=pygame.BLEND_ADD)
        pygame.draw.circle(s, (255, 190, 210), (838, 1552), int(3 + 2 * p))

    def draw_top(self, t):
        s = self.surf
        s.blit(panel((168, 62), (230, 30, 60, 235), RED, 31), (36, 40))
        pygame.draw.circle(s, (255, 255, 255), (68, 71), 8 + int(2 * math.sin(t * 4)))
        s.blit(text_surf("LIVE", self.f_live, (255, 255, 255)), (88, 52))
        if self.real_viewers is not None:
            ex, ey = 244, 71
            pygame.draw.ellipse(s, DIM, (ex, ey - 11, 32, 22), 3)
            pygame.draw.circle(s, DIM, (ex + 16, ey), 5)
            s.blit(text_surf(str(self.real_viewers), self.f_num, WH), (ex + 42, ey - 18))

    def draw_chat(self, t):
        vis_all = [m for m in self.msgs if m["t"] <= t]
        if not vis_all:
            return
        s = self.surf
        s.blit(self.chat_panel, (544, 168))
        blit_r(s, ar("الشات"), self.f_head, CY, 1022, 182)
        vis = vis_all[-5:]
        y = 588
        for m in reversed(vis):
            age = t - m["t"]
            a = int(255 * min(1.0, age / 0.28))
            dy = int(14 * max(0.0, 1.0 - age / 0.3))
            if m["kind"] == "join":
                blit_r(s, ar(m["name"] + " انضم للبث"), self.f_chat, CY, 1022, y + dy, a)
            else:
                nw = blit_r(s, ar(m["name"]), self.f_name, m["color"], 1022, y + dy - 3, a)
                tx = text_surf(ar(m["text"]), self.f_chat, WH)
                if tx.get_width() > 446 - nw - 16:
                    while tx.get_width() > 446 - nw - 16 and len(m["text"]) > 6:
                        m["text"] = m["text"][:-1]
                        tx = text_surf(ar(m["text"] + "…"), self.f_chat, WH)
                if a < 255:
                    tx = tx.copy()
                    tx.set_alpha(a)
                s.blit(tx, (1022 - nw - 16 - tx.get_width(), y + dy))
            y -= 74

    def draw_banner(self, t):
        g = self.active_greet(t)
        if not g:
            return
        jt, name = g
        age = t - jt
        s = self.surf
        slide = max(0.0, 1.0 - age / 0.35)
        y = int(672 + 34 * slide)
        fade = min(1.0, age / 0.3) * (1.0 if age < 3.4 else max(0.0, (4.0 - age) / 0.6))
        b = self.banner.copy()
        b.set_alpha(int(255 * fade))
        s.blit(b, (58, y))
        a = int(255 * fade)
        nw = blit_r(s, ar(name), self.f_greet, CY, 986, y + 26, a)
        blit_r(s, ar("أهلاً وسهلاً"), self.f_greet, WH, 986 - nw - 16, y + 26, a)
        blit_r(s, ar("نوّرت البث، اكتب تعليقك وأنا معاك"), self.f_greet_s, DIM, 986, y + 116, a)

    def draw_xo(self, t):
        s = self.surf
        g = self.xo
        if t - g.last_move > 90 and not g.winner:
            g.reset(t)
        s.blit(self.xo_panel, (40, 190))
        blit_r(s, ar("لعبة إكس أو"), self.f_head, CY, 486, 206)
        x0, y0, cell, gap = 66, 262, 126, 12
        for i in range(9):
            r = i // 3
            c = i % 3
            rect = pygame.Rect(x0 + c * (cell + gap), y0 + r * (cell + gap), cell, cell)
            hot = (g.win_line and i in g.win_line)
            pygame.draw.rect(s, (18, 26, 44), rect, border_radius=18)
            pygame.draw.rect(s, (120, 255, 160) if hot else (40, 56, 84), rect, width=4, border_radius=18)
            v = g.cells[i]
            if v == "X":
                d = 30
                pygame.draw.line(s, CY, (rect.x + d, rect.y + d), (rect.right - d, rect.bottom - d), 12)
                pygame.draw.line(s, CY, (rect.right - d, rect.y + d), (rect.x + d, rect.bottom - d), 12)
            elif v == "O":
                pygame.draw.circle(s, MG, rect.center, cell // 2 - 26, 12)
            else:
                blit_c(s, str(i + 1), self.f_num, (78, 94, 126), rect.centerx, rect.centery - 20)
        if g.winner == "X":
            msg = "كسبت يا معلم!"
        elif g.winner == "O":
            msg = "أنا كسبت، خد بالك المرة الجاية"
        elif g.winner == "draw":
            msg = "تعادل، نلعب تاني"
        else:
            msg = "اكتب رقم الخانة من ١ لـ ٩ في الشات"
        blit_c(s, ar(msg), self.f_small, (120, 255, 160) if g.winner else WH, 275, 726)

    def frame(self, t):
        self.maybe_reload_bg()
        self.draw_bg(t)
        self.draw_motion(t)
        self.draw_top(t)
        if os.environ.get("XO_BOARD", "0") == "1":
            self.draw_xo(t)
        self.draw_chat(t)
        self.draw_reply(t)
        return self.surf


def tts_pcm(text, out_wav, voice="ar-EG-ShakirNeural"):
    import edge_tts
    mp3 = out_wav.replace(".wav", ".mp3")
    asyncio.run(edge_tts.Communicate(text, voice).save(mp3))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp3, "-ar", str(SR), "-ac", "1", out_wav], check=True)
    w = wave.open(out_wav)
    d = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    w.close()
    return d


def build_audio(path, seconds, greet_t, greet_pcm):
    n = int(SR * seconds)
    t = np.arange(n) / SR
    out = (0.018 * np.sin(2 * np.pi * 92 * t) + 0.012 * np.sin(2 * np.pi * 138 * t)) * (0.7 + 0.3 * np.sin(2 * np.pi * 0.07 * t))
    out += np.random.RandomState(5).randn(n) * 0.004
    if greet_pcm is not None:
        s0 = int(greet_t * SR)
        d = greet_pcm
        e = min(n, s0 + len(d))
        out[s0:e] += 0.9 * d[:e - s0]
    pcm = (np.clip(out, -1, 1) * 30000).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


TIMELINE = [
    (3.0, "join", "محمد", None, None),
    (7.0, "chat", "سارة", "منين بتبث يا أحمد؟", VI),
    (11.0, "chat", "يوسف", "الصوت واضح جداً", CY),
    (15.0, "join", "نور", None, None),
    (19.0, "chat", "مريم", "بتلعب إيه النهاردة؟", MG),
    (23.0, "join", "خالد", None, None),
    (27.0, "chat", "محمد", "متابعك من امبارح", VI),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=30)
    ap.add_argument("--out", default="/workspace/tiktoklive/scene.mp4")
    ap.add_argument("--audio", default="/workspace/tiktoklive/scene.wav")
    ap.add_argument("--no-voice", action="store_true")
    a = ap.parse_args()

    sc = Scene()
    for (ts, kind, name, text, color) in TIMELINE:
        if ts <= a.seconds:
            sc.add(ts, kind, name, text, color if color else WH)

    greet_t = 4.2
    pcm = None
    if not a.no_voice:
        try:
            pcm = tts_pcm("أهلاً بيك يا محمد، نورت البث", "/tmp/greet.wav")
            greet_t = 4.2
        except Exception as e:
            print("TTS FAIL", e)
    build_audio(a.audio, a.seconds, greet_t, pcm)

    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-an",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", a.out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    total = int(a.seconds * FPS)
    for i in range(total):
        r = sc.frame(i / FPS)
        proc.stdin.write(pygame.image.tobytes(r, "RGB"))
    proc.stdin.close()
    proc.wait()
    print(f"DONE frames={total}")


if __name__ == "__main__":
    main()
