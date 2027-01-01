"""The chrome dino, rebuilt: T-Rex runs, cacti and pterodactyls come at it, the ground
moves, night falls as the score climbs. The runner is automatic, so the stream never sits
on a dead screen, and a real gift can take the controls for a moment."""
import json, math, os, random

import pygame

COLS = 10

BG = (247, 247, 247)
INK = (32, 33, 36)


def load_best():
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "dino_best.json")) as f:
            return int(json.load(f).get("best") or 0)
    except Exception:
        return 0


def save_best(v):
    try:
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dino_best.json")
        with open(p, "w") as f:
            json.dump({"best": int(v)}, f)
    except Exception:
        pass


class Dino:
    name = "dino"
    title = "الديناصور"

    def __init__(self, w, h, rng=None):
        self.W, self.H = w, h
        self.rng = rng or random.Random()
        self.f_num = pygame.font.Font(None, 64)
        self.f_sm = pygame.font.Font(None, 40)
        self.best = load_best()
        self.reset()

    # ---------- setup ----------
    def resize(self, w, h):
        if (w, h) == (self.W, self.H):
            return
        ratio = h / float(self.H)
        self.W, self.H = w, h
        self.ground_y = int(self.H * 0.62)
        self.scale = max(0.6, min(3.0, self.H / 820.0))
        self.dino_w = int(58 * self.scale)
        self.dino_h = int(64 * self.scale)
        self.dino_x = int(self.W * 0.12)
        for o in self.obstacles:
            o["x"] = int(o["x"] * ratio)
        self.base_speed = 380 * self.scale

    def reset(self):
        self.scale = max(0.6, min(3.0, self.H / 820.0))
        self.ground_y = int(self.H * 0.62)
        self.dino_x = int(self.W * 0.12)
        self.dino_w = int(58 * self.scale)
        self.dino_h = int(64 * self.scale)
        self.base_speed = 380 * self.scale
        self.speed = self.base_speed
        self.y = 0.0
        self.vy = 0.0
        self.ducking = False
        self.score = 0.0
        self.final = 0
        self.over = False
        self.over_t = 0.0
        self.obstacles = []
        self.spawn_gap = 520 * self.scale
        self.night = False
        self.night_t = 0.0
        self.shield_t = 0.0
        self.slow_t = 0.0
        self.paused_t = 0.0
        self.chaos_t = 0.0
        self.control_t = 0.0
        self.t = 0.0
        self.ground_off = 0.0
        self.flash = 0.0
        self.events = []

    # ---------- physics ----------
    def jump(self):
        if self.y <= 0.5 and not self.over:
            self.vy = 1250 * self.scale
            self.y = 0.6
            self.events.append("jump")

    def duck(self, on):
        self.ducking = bool(on) and self.y <= 0.5

    def spawn_obstacle(self):
        r = self.rng.random()
        if r < 0.68 or self.score < 200:
            kind = "cactus"
            n = self.rng.choice([1, 1, 1, 2])
            cw = int(26 * self.scale)
            o = {"kind": "cactus", "x": self.W + 40, "w": cw * n, "h": int(self.rng.choice([46, 62]) * self.scale),
                 "n": n, "y_off": 0}
        else:
            kind = "ptero"
            o = {"kind": "ptero", "x": self.W + 40, "w": int(60 * self.scale), "h": int(38 * self.scale),
                 "y_off": self.rng.choice([0, 1, 2]), "n": 1}
        self.obstacles.append(o)

    def hitbox(self, o):
        if o["kind"] == "cactus":
            top = self.ground_y - o["h"]
            return pygame.Rect(o["x"], top, o["w"], o["h"])
        # pterodactyl heights: low (must jump), mid (duck or jump early), high (run under)
        off = [int(10 * self.scale), int(70 * self.scale), int(140 * self.scale)][o["y_off"]]
        return pygame.Rect(o["x"], self.ground_y - off - o["h"], o["w"], o["h"])

    def dino_rect(self):
        h = self.dino_h * (0.62 if self.ducking else 1.0)
        return pygame.Rect(self.dino_x, self.ground_y - self.y - h, self.dino_w, h)

    def update(self, dt):
        ev = self.events
        self.events = []
        self.t += dt
        if self.over:
            self.over_t += dt
            if self.over_t > 2.6:
                self.reset()
            return ev
        if self.paused_t > 0:
            # a real gift bought the next move: everything waits for the gifter
            self.paused_t = max(0.0, self.paused_t - dt)
            return ev
        self.speed = self.base_speed * (1.0 + min(1.6, self.score / 900.0))
        if self.slow_t > 0:
            self.slow_t = max(0.0, self.slow_t - dt)
            self.speed *= 0.45
        if self.chaos_t > 0:
            self.chaos_t = max(0.0, self.chaos_t - dt)
            self.speed *= 1.7
        if self.shield_t > 0:
            self.shield_t = max(0.0, self.shield_t - dt)
        self.ground_off = (self.ground_off + self.speed * dt) % (60 * self.scale)
        self.score += self.speed * dt * 0.05
        # night falls every 700 points for a while
        if not self.night and self.score > 700 and int(self.score) % 700 < 4:
            self.night = True
            self.night_t = 6.0
        if self.night:
            self.night_t -= dt
            if self.night_t <= 0:
                self.night = False
        # obstacles
        for o in self.obstacles:
            o["x"] -= self.speed * dt
        self.obstacles = [o for o in self.obstacles if o["x"] + o["w"] > -60]
        self.spawn_gap -= self.speed * dt
        if self.spawn_gap <= 0:
            self.spawn_obstacle()
            base = 700 if self.score < 400 else 600
            self.spawn_gap = (base + self.rng.randint(0, 420)) * self.scale
        # the runner: jump the cacti, duck the high birds, never stand still
        self.autopilot(dt)
        # vertical
        if self.y > 0 or self.vy > 0:
            self.y += self.vy * dt
            self.vy -= 3600 * self.scale * dt
            if self.y <= 0:
                self.y = 0.0
                self.vy = 0.0
        # collision
        dr = self.dino_rect()
        for o in self.obstacles:
            if dr.colliderect(self.hitbox(o)):
                if self.shield_t > 0:
                    o["x"] = -999
                    self.shield_t = 0.0
                    self.flash = 0.3
                    ev.append("clear")
                else:
                    self.last_hit = {"kind": o["kind"], "n": o.get("n"), "y_off": o.get("y_off"),
                                     "obs": [o["x"], o["w"], o["h"]], "dino": [dr.x, dr.y, dr.w, dr.h],
                                     "y": round(self.y, 1), "duck": self.ducking}
                    self.over = True
                    self.over_t = 0.0
                    self.final = int(self.score)
                    if self.final > self.best:
                        self.best = self.final
                        save_best(self.best)
                    ev.append("die")
                break
        self.obstacles = [o for o in self.obstacles if o["x"] > -300]
        return ev

    def autopilot(self, dt):
        """Jump early enough for the width of what is coming, and duck the birds that fly
        at head height. Air time is 2*vy/g, so the lead is half of that in distance."""
        nxt = None
        for o in sorted(self.obstacles, key=lambda z: z["x"]):
            if o["x"] + o["w"] >= self.dino_x - 4:
                nxt = o
                break
        self.ducking = False
        if not nxt:
            return
        gap = nxt["x"] - (self.dino_x + self.dino_w)
        air = 2.0 * (1250 * self.scale) / (3600 * self.scale)   # seconds in the air
        if nxt["kind"] == "ptero":
            off = nxt["y_off"]
            if off == 2:
                return                                  # high bird: run under it
            if off == 1:
                # head height: duck while it passes, and never jump into it
                if gap < self.speed * 0.55 and gap > -nxt["w"] - 40:
                    self.ducking = self.y <= 0.5
                return
            if gap < self.speed * air * 0.55 and self.y <= 0.5:
                self.jump()
            return
        lead = self.speed * air * 0.5 + nxt["w"] * 0.6
        if gap < lead and self.y <= 0.5:
            # never jump into a bird that is already overhead: the jump would lift the
            # runner straight into it
            arc = self.speed * air
            for o in self.obstacles:
                if o["kind"] == "ptero" and o["y_off"] == 2 and -80 < o["x"] - self.dino_x < arc:
                    return
            self.jump()

    # ---------- gift hooks (same names tetris uses) ----------
    def pause_for_control(self, seconds=15.0):
        self.control_t = max(self.control_t, float(seconds))
        self.paused_t = max(self.paused_t, float(seconds))

    def pick_action(self, n):
        """The gifter picked a number: 1 jump now, 2 shield ten seconds, 3 slow motion."""
        self.paused_t = 0.0
        self.control_t = 0.0
        if n == 1:
            self.jump()
        elif n == 2:
            self.shield_t = 10.0
        elif n == 3:
            self.slow_t = 10.0
        else:
            return False
        return True

    def gift_drop(self):
        self.jump()

    def gift_clear(self):
        for o in self.obstacles:
            o["x"] = -999
        self.flash = 0.35

    def chaos(self, seconds=30.0):
        self.chaos_t = max(self.chaos_t, float(seconds))

    # ---------- drawing ----------
    def draw(self, surf):
        bg = (18, 20, 26) if self.night else BG
        ink = (236, 240, 246) if self.night else INK
        surf.fill(bg)
        gy = self.ground_y
        pygame.draw.line(surf, ink, (0, gy), (self.W, gy), max(2, int(3 * self.scale)))
        # moving ground dashes
        dash = int(34 * self.scale)
        x = -int(self.ground_off)
        while x < self.W:
            pygame.draw.line(surf, ink, (x, gy + int(22 * self.scale)),
                             (x + dash, gy + int(22 * self.scale)), max(2, int(2 * self.scale)))
            x += dash * 2
        # obstacles
        for o in self.obstacles:
            r = self.hitbox(o)
            if o["kind"] == "cactus":
                cw = int(26 * self.scale)
                for i in range(o["n"]):
                    cx = r.x + i * cw
                    pygame.draw.rect(surf, ink, (cx, r.y, int(cw * 0.55), r.height))
                    pygame.draw.rect(surf, ink, (cx - int(6 * self.scale), r.y + int(r.height * 0.3),
                                                 int(6 * self.scale), int(r.height * 0.3)))
            else:
                pygame.draw.polygon(surf, ink, [(r.x, r.y + r.height // 2), (r.right, r.y),
                                                (r.right, r.y + r.height), (r.x, r.y + r.height // 2)])
        # the runner: a small T-Rex built from blocks, the way the chrome one reads
        dr = self.dino_rect()
        sc = self.scale
        step = int(self.ground_off / (14 * sc)) % 2
        if self.ducking:
            pygame.draw.rect(surf, ink, dr)
            pygame.draw.rect(surf, bg, (dr.x + int(dr.width * 0.55), dr.y + int(dr.height * 0.2),
                                        max(2, int(5 * sc)), max(2, int(5 * sc))))
        else:
            W_, H_ = dr.width, dr.height
            head = pygame.Rect(dr.x + int(W_ * 0.42), dr.y, int(W_ * 0.58), int(H_ * 0.30))
            neck = pygame.Rect(dr.x + int(W_ * 0.40), dr.y + int(H_ * 0.22), int(W_ * 0.28), int(H_ * 0.22))
            body = pygame.Rect(dr.x + int(W_ * 0.10), dr.y + int(H_ * 0.36), int(W_ * 0.62), int(H_ * 0.34))
            tail = pygame.Rect(dr.x - int(W_ * 0.16), dr.y + int(H_ * 0.34), int(W_ * 0.30), int(H_ * 0.13))
            arm = pygame.Rect(dr.x + int(W_ * 0.50), dr.y + int(H_ * 0.62), int(W_ * 0.20), int(H_ * 0.07))
            for part in (tail, body, neck, head, arm):
                pygame.draw.rect(surf, ink, part)
            # jaw notch and eye
            pygame.draw.rect(surf, bg, (head.right - int(W_ * 0.20), head.y + int(H_ * 0.20),
                                        int(W_ * 0.20), int(H_ * 0.08)))
            pygame.draw.rect(surf, bg, (head.x + int(W_ * 0.34), head.y + int(H_ * 0.06),
                                        max(2, int(5 * sc)), max(2, int(5 * sc))))
            # legs alternate with the ground so it looks like it is running
            leg = max(3, int(8 * sc))
            pygame.draw.rect(surf, ink, (dr.x + int(W_ * 0.22), body.bottom, leg, leg + (0 if step else int(6 * sc))))
            pygame.draw.rect(surf, ink, (dr.x + int(W_ * 0.55), body.bottom, leg, leg + (int(6 * sc) if step else 0)))
        # shield / slow markers
        if self.shield_t > 0:
            pygame.draw.circle(surf, (60, 180, 255), dr.center, int(dr.width * 0.95), 3)
        if self.slow_t > 0:
            pygame.draw.rect(surf, (120, 255, 160), (0, 0, self.W, self.H), 6)
        if self.chaos_t > 0:
            pygame.draw.rect(surf, (255, 60, 160), (0, 0, self.W, self.H), 6)
        # score
        s = self.f_num.render("{:,}".format(int(self.score)), True, ink)
        surf.blit(s, (self.W - s.get_width() - int(30 * self.scale), int(24 * self.scale)))
        b = self.f_sm.render("HI {:,}".format(max(self.best, int(self.score))), True, ink)
        surf.blit(b, (self.W - b.get_width() - int(30 * self.scale), int(24 * self.scale) + s.get_height()))
        if self.over:
            msg = self.f_num.render("GAME OVER", True, (255, 60, 160))
            surf.blit(msg, ((self.W - msg.get_width()) // 2, self.H // 2 - 40))
            sub = self.f_sm.render("SCORE {:,}".format(self.final), True, ink)
            surf.blit(sub, ((self.W - sub.get_width()) // 2, self.H // 2 + 40))
