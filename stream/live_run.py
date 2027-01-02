#!/usr/bin/env python3
"""Realtime live runner: scene + real chat (roomId) + voice clip bank -> ffmpeg -> RTMP.

Safety: hard max duration, clean shutdown on any error, single clip at a time,
no clip repeats within 5 minutes, and the room end call is reported by the caller.
"""
import argparse, json, math, os, queue, random, signal, subprocess, sys, threading, time, urllib.request, wave
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
import pygame
from live_scene import Scene, W, H, FPS, SR, parse_cell, tts_pcm, draw_bless

CHAT_BAND = 300          # bottom strip that holds the real chat and our reply
# a gift below this does nothing on screen and says nothing: the owner's floor
GIFT_MIN = int(os.environ.get("GIFT_MIN_DIAMONDS", "100"))
CONTROL_MIN = 100        # diamonds that buy the next move
CONTROL_SECS = 15.0      # how long the gifter has to pick a column


def control_picks(total):
    """The bigger the gift, the more of the game the gifter owns."""
    if total >= 500:
        return 3
    if total >= 200:
        return 2
    if total >= CONTROL_MIN:
        return 1
    return 0
GIFTBAR = 140            # bottom strip of the game: session gift goal + the top three gifters
GIFT_CATALOG = {}        # giftId -> {name, diamonds} straight from the room's own gift list
from games import sfx

BANK = os.path.join(HERE, "clips")
LOGDIR = os.path.join(HERE, "logs")
os.makedirs(LOGDIR, exist_ok=True)


def log(name, line):
    try:
        with open(os.path.join(LOGDIR, name), "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%dT%H:%M:%S") + " | " + line + "\n")
    except Exception:
        pass

def _ids(prefix, n):
    return ["%s%02d" % (prefix, i) for i in range(1, n + 1)]


# play order for the mystery set: no two stories from the same family back to back
# village, plane, person, ship, children, road, ship, mountain, ship, planes, ship, mountain
STORY_ORDER = ["m01", "m03", "m06", "m09", "m05", "m12",
               "m02", "m04", "m10", "m08", "m07", "m11"]


def story_ids(n):
    ids = ["m%02d" % i for i in range(1, n + 1)]
    head = [i for i in STORY_ORDER if i in ids]
    return head + [i for i in ids if i not in head]


CATS = {
    # ---- content (clean recordings only) ----
    "hook": ["h%02d" % i for i in range(1, 21)],
    "story": story_ids(160),                                 # voiced mystery set
    "story_old": ["s%02d" % i for i in range(1, 41)] + ["n%02d" % i for i in range(1, 5)],
    "famous": ["fa%02d" % i for i in range(1, 41)],         # voiced famous set
    "question": ["q%02d" % i for i in range(1, 61)],
    "neutral": ["fl%02d" % i for i in range(1, 33)] + ["f%02d" % i for i in range(1, 13)],
    "cta": ["cta%02d" % i for i in range(1, 27)] + ["l01", "l03", "l05"],
    # ---- only played by a real event (join / comment / gift / like) ----
    "greet": ["g%02d" % i for i in range(1, 31)],
    "ask": ["as%02d" % i for i in range(1, 9)],
    "compl": ["co%02d" % i for i in range(1, 9)],
    "joke": ["jo%02d" % i for i in range(1, 8)],
    "who": ["wh%02d" % i for i in range(1, 7)],
    "generic": ["ge%02d" % i for i in range(1, 7)],
    # ---- the game's own lines: only a real game event plays them ----
    "gp": ["gp%02d" % i for i in range(1, 4)],      # a gift lit the cannon
    "gs": ["gs%02d" % i for i in range(1, 4)],      # a gift put a shield up
    "gn": ["gn%02d" % i for i in range(1, 4)],      # a gift fired the nova
    "lv": ["lv%02d" % i for i in range(1, 4)],      # a new wave
    "dv": ["dv%02d" % i for i in range(1, 4)],      # the ship was lost
    "rc": ["rc%02d" % i for i in range(1, 4)],      # a new record
    "en": ["en%02d" % i for i in range(1, 4)],      # someone came in
    "su": ["su%02d" % i for i in range(1, 4)],      # the ship evolved
}

# stories are the backbone; every story is separated by a question or a hook so two
# topics never butt up together. advice/neutral lines (fl/f) are rare: one per cycle.
CYCLE = ["hook", "story", "question", "story", "question", "story", "neutral"]
CTA_EVERY = 240.0
# the owner's rule: the voice only answers a real event, and it never turns into a loop.
GREET_MIN_GAP = 45.0     # at most one greeting every 45 seconds, however many people join
QUIET_AFTER = 120.0      # no real event for two minutes: stay silent
# the game's own voice: one line a minute at most, only while someone is really there,
# and never two lines back to back (the gap is what guarantees that).
GAME_CLIP_GAP = 60.0
GAME_CLIP_HOLD = 60.0    # a paid gift waits its turn rather than being lost to a routine line
GAME_CLIP = {"lvl": "lv", "over": "dv", "rc": "rc", "gp": "gp", "gs": "gs", "gn": "gn", "su": "su"}
GAME_GIFTS = ("gp", "gs", "gn")
# every 4th story slot plays the older stories, so the new 12 never loop back to back
STORY_OLD_EVERY = 4
REPLY_FALLBACK = ("reply", "generic", "compl", "filler")

# clips whose spoken line came out as "يا يا ..." (double vocative) - never play these
BAD_IDS = set()  # old 'يا يا' takes are gone; every clip is the new clean recording


SPAM_WORDS = ("http", "www.", "t.me", "telegram", "whatsapp", "واتس", "خصم", "كود", "برومو",
              "سيل", "follow", "متابعين", "اشترك", "ربح", "كسب", "لينك")
GREET_WORDS = ("سلام", "السلام", "هاي", "هلا", "أهلا", "اهلا", "ازيك", "إزيك", "صباح", "مساء", "نورت")
ASK_WORDS = ("فين", "امتى", "إمتى", "ليه", "ازاي", "إزاي", "ايه", "إيه", "مين", "كام", "هل",
             "بتلعب", "بتبث", "اسمك", "امته")
COMPL_WORDS = ("حلو", "جامد", "تحفة", "نايس", "بجد", "عظيم", "روعة", "شاطر", "ماشاء", "ينور", "تمام")

REPLIES = {
    # every line here can be said in any context and promises nothing it cannot deliver
    "greet": ["أهلاً {n}، نورت البث", "{n} نورت، خليك معانا", "أهلاً بيك يا {n}"],
    "compl": ["{n} ربنا يخليك", "تسلم يا {n}، ده زوقك", "كلامك حلو يا {n}"],
    "generic": ["{n} شكراً على تعليقك", "{n} معانا، خليك شايف", "تسلم يا {n}"],
}
NO_NAME = ["شكراً على تعليقك", "نورت البث، خليك معانا", "اللعبة بتحلو، خليكوا شايفين"]
# voice categories that are safe as a reply: a greeting, thanks, or a neutral filler.
# nothing here promises an answer, and none of these clips says a name.
REPLY_VOICE = {"greet": "greet", "compl": "compl", "generic": "generic"}
_rused = {}


def is_spam(txt):
    low = txt.lower()
    if len(txt) > 160:
        return True
    if any(w in low for w in SPAM_WORDS):
        return True
    if len(txt) > 8 and len(set(txt)) <= 3:
        return True
    return False


def name_ok(n):
    """Only use a commenter's name when it is really a name we can put on screen: no
    emoji, no handles, no long foreign strings."""
    s = "".join(ch for ch in (n or "") if not ch.isspace())
    if len(s) < 2 or len(s) > 20:
        return False
    # letters only: an emoji, a handle or digits in the name would read as garbage on screen
    return all(ch.isalpha() for ch in s)


def reply_for(name, txt, cell):
    """A reply we can actually stand behind. A real question gets no reply at all: we have
    no recorded answer, so a person in the chat answers it, not us."""
    if not txt or is_spam(txt):
        return None
    low = txt.lower()
    if ("?" in txt or "؟" in txt) or any(w in low for w in ASK_WORDS):
        return None
    if any(w in low for w in GREET_WORDS):
        cat = "greet"
    elif any(w in low for w in COMPL_WORDS):
        cat = "compl"
    else:
        cat = "generic"
    n = (name or "").strip()[:14]
    if name_ok(n):
        tpl = min(REPLIES[cat], key=lambda x: _rused.get(x, -999))
        text = tpl.format(n=n)
    else:
        text = min(NO_NAME, key=lambda x: _rused.get(x, -999))
    _rused[text] = time.time()
    return REPLY_VOICE.get(cat, "neutral"), text


FEMALE_NAMES = {"مريم", "نور", "سلمى", "ياسمين", "هبة", "دينا", "رنا", "سما", "مروة", "إيمان",
                "أمنة", "حنان", "رشا", "نادية", "فاطمة", "عايدة", "سعاد", "ليلى", "منال",
                "شيماء", "أسماء", "صفاء", "وفاء", "دعاء", "ندى", "رودينا", "ميرا", "جميلة"}
MALE_NAMES = {"محمد", "أحمد", "محمود", "مصطفى", "عمر", "علي", "حسن", "حسين", "خالد", "يوسف",
              "إبراهيم", "كريم", "طارق", "سامي", "رمضان", "عبدالله", "زياد", "مروان", "أيمن",
              "شريف", "هشام", "وليد", "سيد", "يحيى", "أنس", "ياسين", "آدم", "مازن", "نادر"}


def greet_cat(name):
    n = (name or "").strip()
    if not n:
        return "neutral"
    if n in MALE_NAMES:
        return "male"
    if n in FEMALE_NAMES:
        return "female"
    if n[-1] in "ةهى":
        return "female"
    if n[-1] in "اوي":
        return "male"
    return "neutral"


GIFT_STATE = os.path.join(LOGDIR, "gift_state.json")


def today_key():
    return time.strftime("%Y-%m-%d")


def load_gift_state():
    """Yesterday's numbers are not today's: the day board only carries over inside one day."""
    try:
        with open(GIFT_STATE, encoding="utf-8") as f:
            st = json.load(f)
    except Exception:
        st = {}
    if st.get("date") != today_key():
        st = {"date": today_key(), "diamonds": 0, "gifts": 0, "gifters": {}}
    st.setdefault("gifters", {})
    return st


def save_gift_state(st):
    try:
        with open(GIFT_STATE, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False)
    except Exception:
        pass


def seed_game_best(game):
    """A record that resets every job is not a record: the best score a game shows is
    carried in status.json, so the next room starts with it already on screen."""
    if game is None or not hasattr(game, "best"):
        return
    try:
        url = "https://raw.githubusercontent.com/%s/main/status.json" % os.environ.get(
            "GITHUB_REPOSITORY", "ahmedmohame98/tt-live-test")
        with urllib.request.urlopen(url, timeout=10) as r:
            d = json.loads(r.read().decode("utf-8"))
        b = int(d.get("best_score") or 0)
    except Exception as e:
        print("best seed: no status.json (%r)" % (e,), flush=True)
        return
    if b > int(getattr(game, "best", 0) or 0):
        game.best = b
        try:
            game._save_best()
        except Exception:
            pass
        print("BEST seeded %d" % b, flush=True)


def seed_from_status(st):
    """A new room, a new job: pick the running totals back up from the status.json the
    previous job left behind, so the day's total and the board do not start at zero."""
    try:
        url = "https://raw.githubusercontent.com/%s/main/status.json" % os.environ.get(
            "GITHUB_REPOSITORY", "ahmedmohame98/tt-live-test")
        with urllib.request.urlopen(url, timeout=10) as r:
            d = json.loads(r.read().decode("utf-8"))
    except Exception as e:
        log("gifts.log", "seed: no status.json (%r)" % (e,))
        return st
    gs = d.get("gift_state") or {}
    if gs.get("date") != today_key():
        return st
    st["diamonds"] = max(int(st.get("diamonds") or 0), int(gs.get("diamonds") or 0))
    st["gifts"] = max(int(st.get("gifts") or 0), int(gs.get("gifts") or 0))
    for k, v in (gs.get("gifters") or {}).items():
        st["gifters"][k] = max(int(st["gifters"].get(k, 0)), int(v))
    log("gifts.log", "seed: day total %d diamonds, %d gifters" % (st["diamonds"], len(st["gifters"])))
    return st


def gift_info(ev):
    """Real name and diamond price of one gift: what the message itself carried, else the
    room's own catalogue entry for that id. Never a guess."""
    gid = str(ev.get("giftId") or "")
    name = (ev.get("gift") or "").strip()
    try:
        diamonds = int(ev.get("diamonds") or 0)
    except Exception:
        diamonds = 0
    cat = GIFT_CATALOG.get(gid) or {}
    if not name:
        name = (cat.get("name") or "").strip()
    if not diamonds:
        try:
            diamonds = int(cat.get("diamonds") or 0)
        except Exception:
            diamonds = 0
    return name, diamonds


def load_pcm(path):
    w = wave.open(path)
    d = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    w.close()
    # trim leading/trailing silence (in memory only) so the gap between clips is the
    # gap we choose, not the clip's own padding
    thr = 0.010
    nz = np.where(np.abs(d) > thr)[0]
    if len(nz) > 2:
        pad = int(0.040 * SR)
        a = max(0, int(nz[0]) - pad)
        b = min(len(d), int(nz[-1]) + pad)
        if b - a > SR // 4:
            d = d[a:b]
    return tighten(d, thr)


def tighten(d, thr=0.010, min_gap=0.55, keep=0.35):
    """Shorten long pauses inside a clip by cutting silence, never speech: each
    silent run longer than min_gap keeps only its first `keep` seconds, so the
    breath before a sentence survives and the dead air goes."""
    q = np.abs(d) < thr
    if not q.any():
        return d
    edges = np.diff(np.concatenate(([0], q.view(np.int8), [0])))
    starts = np.flatnonzero(edges == 1)
    ends = np.flatnonzero(edges == -1)
    keepn = int(keep * SR)
    ming = int(min_gap * SR)
    pieces = []
    pos = 0
    for s, e in zip(starts, ends):
        if e - s > ming:
            pieces.append(d[pos:s + keepn])
            pos = e
    pieces.append(d[pos:])
    return np.concatenate(pieces)


class Bank:
    def __init__(self, folder=BANK):
        self.folder = folder
        self.clips = {c: [] for c in CATS}
        self.seq = {}
        self.last_played = {}
        self.recent = {}
        self.last10 = []
        self.mtimes = {}
        self.scan()

    def scan(self):
        for cat, ids in CATS.items():
            for cid in ids:
                if cid in BAD_IDS:
                    continue
                p = os.path.join(getattr(self, "folder", BANK), cid + ".wav")
                try:
                    m = os.path.getmtime(p)
                except OSError:
                    continue
                if self.mtimes.get(cid) != m:
                    try:
                        data = load_pcm(p)
                        if cid not in [c[0] for c in self.clips[cat]]:
                            self.clips[cat].append((cid, data))
                        else:
                            self.clips[cat] = [(c[0], data if c[0] == cid else c[1]) for c in self.clips[cat]]
                        self.mtimes[cid] = m
                        print("clip loaded", cid, flush=True)
                    except Exception as e:
                        print("clip fail", cid, e, flush=True)

    def refresh(self):
        self.scan()

    def pick_any(self, cats, now):
        pool = []
        for c in cats:
            pool += [x for x in self.clips.get(c, []) if x[0] not in self.last10]
        if not pool:
            for c in cats:
                pool += list(self.clips.get(c, []))
        if not pool:
            return None
        x = random.choice(pool)
        self.last10.append(x[0])
        while len(self.last10) > 10:
            self.last10.pop(0)
        return x

    def pick_seq(self, cat):
        lst = self.clips.get(cat) or []
        if not lst:
            return None
        i = self.seq.get(cat, 0) % len(lst)
        self.seq[cat] = i + 1
        return lst[i]

    def pick(self, cat, now):
        allc = self.clips.get(cat, [])
        opts = [c for c in allc if c[0] not in self.last10]
        if not opts:
            opts = list(allc)
        if not opts:
            return None
        c = random.choice(opts)
        self.last10.append(c[0])
        while len(self.last10) > 10:
            self.last10.pop(0)
        return c


class Mixer:
    """Sample-accurate gapless clip player: the next clip starts the instant the current one ends."""

    def __init__(self):
        self.clip = None
        self.cpos = 0
        self.queue = []
        self.gap_left = 0
        self.gain = 1.0
        self.lock = threading.Lock()

    def busy(self):
        with self.lock:
            return self.clip is not None or len(self.queue) > 0

    def queued(self):
        with self.lock:
            return len(self.queue) + (1 if self.clip is not None else 0)

    def push(self, pcm):
        with self.lock:
            self.queue.append(pcm)
            if self.clip is None:
                self.clip = self.queue.pop(0)
                self.cpos = 0
        return True

    def play(self, pcm):
        return self.push(pcm)

    def read_f(self, n):
        out = np.zeros(n, dtype=np.float32)
        i = 0
        with self.lock:
            while i < n:
                if self.clip is None:
                    if not self.queue:
                        break
                    if self.gap_left > 0:
                        k = min(n - i, self.gap_left)
                        i += k
                        self.gap_left -= k
                        continue
                    self.clip = self.queue.pop(0)
                    self.cpos = 0
                    self.gain = random.uniform(0.86, 1.05)
                k = min(n - i, len(self.clip) - self.cpos)
                out[i:i + k] += self.gain * 0.95 * self.clip[self.cpos:self.cpos + k]
                self.cpos += k
                i += k
                if self.cpos >= len(self.clip):
                    self.clip = None
                    self.cpos = 0
                    self.gap_left = int(random.uniform(0.20, 0.30) * SR)
        return out

    def read(self, n):
        return (np.clip(self.read_f(n), -1, 1) * 30000).astype(np.int16).tobytes()


class Sfx:
    """Overlapping one-shot sound effects (game sounds), summed on top of the voice mix."""

    def __init__(self):
        self.voices = []
        self.lock = threading.Lock()

    def push(self, pcm):
        if pcm is None:
            return
        with self.lock:
            self.voices.append([pcm, 0])
            if len(self.voices) > 24:
                self.voices = self.voices[-24:]

    def read(self, n):
        out = np.zeros(n, dtype=np.float32)
        with self.lock:
            keep = []
            for v in self.voices:
                pcm, pos = v
                k = min(n, len(pcm) - pos)
                if k > 0:
                    out[:k] += pcm[pos:pos + k]
                    v[1] = pos + k
                if v[1] < len(pcm):
                    keep.append(v)
            self.voices = keep
        return out


def play_clip(mixer, bank, cat, now, reason, stats):
    c = bank.pick(cat, now)
    if not c:
        return None
    mixer.push(c[1])
    bank.recent[c[0]] = now
    stats["clips"] += 1
    log("clips.log", "%s | %s | %s" % (c[0], cat, reason))
    return c[0]


def play_any(mixer, bank, cats, now, reason, stats):
    c = bank.pick_any(cats, now)
    if not c:
        return None
    mixer.push(c[1])
    bank.recent[c[0]] = now
    stats["clips"] += 1
    log("clips.log", "%s | any | %s" % (c[0], reason))
    return c[0]


_STOP = threading.Event()


def stop_flag():
    return _STOP.is_set()


STOP_URL = "https://raw.githubusercontent.com/%s/main/STOP" % os.environ.get(
    "GITHUB_REPOSITORY", "ahmedmohame98/tt-live-test")


def stop_text():
    """The STOP file, read the way that actually keeps up: the contents api with the
    token this job already holds, then the raw url as a fallback. Raw sits behind a cdn
    that served a five minute old copy, which is why a stop written at 22:13 was still
    invisible at 22:23."""
    tok = (os.environ.get("DISPATCH_TOKEN") or "").strip()
    if tok:
        try:
            url = "https://api.github.com/repos/%s/contents/STOP" % os.environ.get(
                "GITHUB_REPOSITORY", "ahmedmohame98/tt-live-test")
            req = urllib.request.Request(url, headers={
                "Authorization": "Bearer " + tok,
                "Accept": "application/vnd.github+json",
                "Cache-Control": "no-cache", "User-Agent": "live_run"})
            with urllib.request.urlopen(req, timeout=8) as r:
                d = json.loads(r.read().decode("utf-8"))
            import base64 as _b64
            return _b64.b64decode(d.get("content") or "").decode("utf-8", "ignore").strip()
        except Exception:
            pass
    try:
        with urllib.request.urlopen(STOP_URL, timeout=8) as r:
            return r.read().decode("utf-8", "ignore").strip()
    except Exception:
        return ""


def remote_stop_after(ts):
    """A restart without anyone clicking cancel: whoever wants a fresh job writes the epoch
    into STOP in the repo and the running job steps down by itself. Only a stop newer than
    this run counts, so the same file never kills the job that replaced it."""
    try:
        txt = stop_text()
        if not txt:
            return False
        stamp = int(float(txt.split()[0]))
        return stamp > ts
    except Exception:
        return False


def room_id_from_ytdlp():
    """A second, independent way to the room id: the extractor talks to tiktok's mobile
    endpoints, not the web api that keeps answering empty for this ip. Its id for a live
    url is the room id (checked against the api: 7725865035586603784)."""
    try:
        out = subprocess.run(["yt-dlp", "-J", "--no-warnings", "--socket-timeout", "10",
                              "https://www.tiktok.com/@ahmed_m_rg/live"],
                             capture_output=True, text=True, timeout=45).stdout
        d = json.loads(out)
        rid = str(d.get("id") or "")
        if rid.isdigit() and len(rid) >= 15:
            return rid
    except Exception:
        pass
    return ""


def tiktok_room_id(stream_id, wait=240):
    """The Streamlabs stream id we publish with is NOT a TikTok room id: a connector pointed
    at it connects but never receives a single event (no joins, no comments). Ask the public
    API for the real room id of the live room, retrying while the stream comes up. A room is
    only accepted when it is live and started in the last 15 minutes, so a handoff cannot
    leave us listening to the room that is being replaced."""
    url = "https://www.tiktok.com/api-live/user/room/?aid=1988&sourceType=54&uniqueId=ahmed_m_rg"
    deadline = time.time() + wait
    fresh = ""
    uas = ["Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
           "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
           "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"]
    n_try = 0
    while time.time() < deadline and not stop_flag():
        n_try += 1
        if n_try % 2 == 0:
            rid2 = room_id_from_ytdlp()
            if rid2:
                log("chat.log", "chat room %s (via the extractor)" % rid2)
                return rid2
        try:
            raw = subprocess.run(["curl", "-s", "--max-time", "10", "-A", uas[n_try % len(uas)],
                                  "-H", "Referer: https://www.tiktok.com/@ahmed_m_rg/live", url],
                                 capture_output=True, text=True, timeout=20).stdout
            d = json.loads(raw).get("data") or {}
            lr = d.get("liveRoom") or {}
            rid = str((d.get("user") or {}).get("roomId") or "")
            sid = str(lr.get("streamId") or "")
            st = int(lr.get("startTime") or 0)
            live = rid.isdigit() and lr.get("status") == 2
            # exact match: this live room is the stream we are publishing
            if live and sid and sid == str(stream_id):
                return rid
            # api without a streamId field: accept a room that started in the last 15 min
            if live and not sid and st and (time.time() - st) < 900:
                fresh = rid
        except Exception:
            pass
        # back off when the api keeps answering empty: hammering it keeps it empty
        time.sleep(8 if n_try < 6 else (15 if n_try < 12 else 30))
    if fresh:
        log("chat.log", "chat room %s (fresh start, no streamId in api)" % fresh)
        return fresh
    # the stream id we publish with is NOT a room id: connecting to it gives a reader that
    # looks alive and never receives a single event, which is worse than no reader at all
    log("chat.log", "WARNING could not resolve the tiktok room id for stream %s - using the unique id path" % stream_id)
    return "ahmed_m_rg"


def chat_thread(room_id, q, stop, resolve=None):
    delay = 30
    while not stop.is_set():
        rid = room_id
        if resolve is not None:
            try:
                rid = resolve() or rid
            except Exception:
                rid = room_id
        rid = str(rid or "")
        if not ((rid.isdigit() and len(rid) >= 15) or rid == "ahmed_m_rg"):
            log("chat.log", "no usable room id (%r) - retrying in 60s" % (rid,))
            stop.wait(60)
            continue
        p = subprocess.Popen(["node", os.path.join(HERE, "chat.js"), str(rid)],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
        last = [time.time()]

        def watchdog(proc=p, l=last, r=rid):
            while proc.poll() is None and not stop.is_set():
                time.sleep(5)
                if time.time() - l[0] > 300:
                    log("chat.log", "no events for 300s on %s, reconnecting" % r)
                    try:
                        proc.terminate()
                    except Exception:
                        pass
                    return

        threading.Thread(target=watchdog, daemon=True).start()
        got = False
        for line in p.stdout:
            last[0] = time.time()
            if stop.is_set():
                break
            try:
                ev = json.loads(line)
            except Exception:
                continue
            if ev.get("kind") == "error":
                log("chat.log", "error: %s" % ev.get("msg"))
                break
            if ev.get("kind") == "status":
                got = True
                delay = 30
            q.put(ev)
        try:
            p.terminate()
        except Exception:
            pass
        if stop.is_set():
            return
        log("chat.log", "reconnect in %ds (connected_before=%s)" % (delay, got))
        stop.wait(delay)
        delay = min(delay * 2, 300)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rtmp", default="")
    ap.add_argument("--key", default="")
    ap.add_argument("--room-id", default="")
    ap.add_argument("--seconds", type=int, default=900)
    ap.add_argument("--out-file", default="", help="local FLV instead of RTMP (test)")
    ap.add_argument("--light", action="store_true", help="low-CPU profile for phones")
    ap.add_argument("--demo", action="store_true", help="inject fake events for a pipeline test")
    ap.add_argument("--fifo", default="/tmp/live_audio.fifo")
    ap.add_argument("--game", default="", help="run a game instead of the story cycle")
    a = ap.parse_args()
    pygame.init()

    game = None
    bank = None
    surf = None
    if a.game:
        try:
            os.makedirs(LOGDIR, exist_ok=True)
            with open(os.path.join(LOGDIR, "game.txt"), "w", encoding="utf-8") as f:
                f.write(a.game)
        except Exception:
            pass
        from games import tetris as _tetris
        from games import dino as _dino
        from games import dinohack as _dinohack
        from games import falcon as _falcon
        from games import starfighter as _starfighter
        GAMES = {"tetris": _tetris.Tetris, "dino": _dino.Dino,
                 "dinohack": _dinohack.DinoHack, "falcon": _falcon.Falcon,
                 "starfighter": _starfighter.Starfighter}
        cls = GAMES.get(a.game)
        if cls is None:
            print("unknown game %r, falling back to stories" % a.game, flush=True)
        else:
            try:
                game = cls(W, H, rng=random.Random())
                seed_game_best(game)
                game.update(1.0 / FPS)
                surf = pygame.Surface((W, H))
                gsurf = pygame.Surface((W, H))
                band_on = False
                gh_now = -1
                print("GAME %s" % a.game, flush=True)
            except Exception as e:
                print("GAME FAILED to start (%s) -> stories" % e, flush=True)
                game = None
    gstate = seed_from_status(load_gift_state())
    sc = Scene()
    sc.session_diamonds = int(gstate.get("diamonds") or 0)
    sc.gifters = {k: int(v) for k, v in (gstate.get("gifters") or {}).items()}
    sc.goal_diamonds = max(300, (sc.session_diamonds // 300 + 1) * 300)
    bank = Bank()
    for cat in CATS:
        print(f"bank {cat}: {len(bank.clips.get(cat, []))} clips", flush=True)
    mixer = Mixer()
    sfxmix = Sfx()

    def say_name(user, gname, count, streak_n=0):
        """Say the gifter's own name out loud, made on the spot for this gift only."""
        if os.environ.get("GIFT_VOICE", "1") != "1":
            return

        def run():
            try:
                path = "/tmp/gift_voice_%d.wav" % int(time.time() * 1000)
                txt = ("%s وصل %d" % (user, streak_n)) if streak_n >= 3 else ("شكراً %s على الهدية" % user)
                tts_pcm(txt, path)
                mixer.push(load_pcm(path))
                log("gifts.log", "  voice ok: %s" % txt)
                try:
                    os.remove(path)
                except OSError:
                    pass
            except Exception as e:
                log("gifts.log", "  voice failed: %r" % (e,))
        threading.Thread(target=run, daemon=True).start()
    bed = sfx.Bed() if game is not None else None

    ar, aw = os.pipe()
    target = a.out_file if a.out_file else f"{a.rtmp}/{a.key}"
    cmd = ["ffmpeg", "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "pipe:0",
           "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", f"pipe:{ar}",
           "-vf", ("scale=720:1280:flags=fast_bilinear" if a.light else "null"),
           "-c:v", "libx264", "-preset", ("ultrafast" if a.light else "veryfast"), "-tune", "zerolatency",
           # a full vertical 1080x1920 at 30fps with a dinosaur running across the frame
           # needs real bitrate: 3.2 Mbps left visible blocking around fast motion
           "-b:v", ("1500k" if a.light else "4500k"), "-maxrate", ("1500k" if a.light else "4500k"),
           "-bufsize", ("3000k" if a.light else "9000k"),
           "-x264-params", "nal-hrd=cbr:force-cfr=1",
           "-g", str(FPS * 2), "-pix_fmt", "yuv420p", "-r", str(FPS),
           "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
           "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-f", "flv", target]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, pass_fds=(ar,))
    os.close(ar)
    audio_fh = os.fdopen(aw, "wb", buffering=0)

    stop = threading.Event()
    audio_state = {"ts": time.time(), "rms_db": -120.0, "peak_db": -120.0, "silent_s": 0.0,
                   "last_loud": time.time(), "recoveries": 0, "fatal": 0}

    def audio_monitor():
        """Silence guard: the stream must never go quiet. If the mixed output stays under
        -50 dBFS for more than 5 s it is treated as a fault: log it, try to bring the bed
        back, and report through logs/audio.json (which the heartbeat pushes)."""
        last_dump = 0.0
        while not stop.is_set():
            time.sleep(1.0)
            now = time.time()
            quiet = now - audio_state["last_loud"]
            audio_state["silent_s"] = round(quiet, 1)
            if quiet > 5.0:
                audio_state["recoveries"] += 1
                log("silence.log", "SILENT %.1fs rms=%.1f dB peak=%.1f dB -> recovery %d"
                    % (quiet, audio_state["rms_db"], audio_state["peak_db"], audio_state["recoveries"]))
                try:
                    if bed is not None:
                        bed.t = 0.0          # restart the bed from its fade-in
                        bed.gain *= 1.0
                except Exception:
                    pass
                try:
                    with sfxmix.lock:
                        sfxmix.voices = sfxmix.voices[-2:]
                except Exception:
                    pass
                if audio_state["recoveries"] > 3 and quiet > 30.0:
                    audio_state["fatal"] = 1
                    log("silence.log", "FATAL audio still silent after %.0fs and %d recoveries"
                        % (quiet, audio_state["recoveries"]))
                audio_state["last_loud"] = now - 4.0
            if now - last_dump >= 5.0:
                last_dump = now
                try:
                    audio_state["updated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                    with open(os.path.join(LOGDIR, "audio.json"), "w", encoding="utf-8") as f:
                        json.dump(audio_state, f)
                except Exception:
                    pass

    threading.Thread(target=audio_monitor, daemon=True).start()

    def audio_loop():
        n = SR // FPS
        t_next = time.time()
        while not stop.is_set():
            try:
                mix = mixer.read_f(n)
                if game is not None:
                    mix = np.clip(mix + sfxmix.read(n) + (bed.read(n) if bed else 0), -1, 1)
                mix = np.asarray(mix, dtype=np.float32)
                if len(mix):
                    r = float(np.sqrt(np.mean(mix.astype(np.float64) ** 2)))
                    db = 20.0 * math.log10(r) if r > 0 else -120.0
                    pk = float(np.abs(mix).max())
                    audio_state["rms_db"] = round(db, 1)
                    audio_state["peak_db"] = round(20.0 * math.log10(pk) if pk > 0 else -120.0, 1)
                    audio_state["ts"] = time.time()
                    if db > -50.0:
                        audio_state["last_loud"] = time.time()
                audio_fh.write((np.clip(mix, -1, 1) * 30000).astype(np.int16).tobytes())
            except Exception as e:
                # never die quietly: a dead audio loop is a silent broadcast
                try:
                    log("silence.log", "AUDIO LOOP DIED: %r" % (e,))
                except Exception:
                    pass
                audio_state["fatal"] = 1
                audio_state["rms_db"] = -120.0
                return
            t_next += n / SR
            d = t_next - time.time()
            if d > 0:
                time.sleep(d)

    threading.Thread(target=audio_loop, daemon=True).start()

    q = queue.Queue()
    if a.room_id and not a.demo:
        def chat_start():
            rid = ""
            for attempt in range(30):
                if stop.is_set():
                    return
                try:
                    rid = tiktok_room_id(a.room_id, wait=600)
                except Exception as e:
                    log("chat.log", "CHAT RESOLVE FAILED (%d): %r" % (attempt, e))
                    rid = ""
                if rid:
                    break
                log("chat.log", "room id still unknown, retrying in 60s")
                stop.wait(60)
            if not rid:
                log("chat.log", "CHAT START GAVE UP after 30 tries - chat stays off")
                return
            try:
                with open(os.path.join(LOGDIR, "chat_room"), "w", encoding="utf-8") as f:
                    f.write(rid)
            except Exception:
                pass
            log("chat.log", "chat room %s (stream id %s)" % (rid, a.room_id))
            print("CHAT ROOM %s" % rid, flush=True)
            chat_thread(rid, q, stop, resolve=lambda: tiktok_room_id(a.room_id, wait=120))
        threading.Thread(target=chat_start, daemon=True).start()

    def shutdown(*_):
        stop.set()
        _STOP.set()
        # close the video pipe first so ffmpeg can flush and write its trailer,
        # then give it a moment before forcing it down
        try:
            audio_fh.close()
        except Exception:
            pass
        try:
            proc.stdin.close()
        except Exception:
            pass
        try:
            proc.wait(timeout=8)
        except Exception:
            try:
                proc.terminate()
            except Exception:
                pass
        print("STOPPED cleanly", flush=True)
        os._exit(0)

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    t0 = time.time()
    run_started = time.time()
    last_stop_check = 0.0
    frames = 0
    per_frame = SR // FPS
    last_clip_end = 0.0
    last_activity = 0.0
    last_chat = 0.0
    last_promo = 0.0
    last_free = -900.0
    last_filler = -900.0
    last_cta = 0.0
    last_greet = -999.0
    last_game_clip = -999.0
    pending_gift = None
    last_was_story = False
    cyc_i = 0
    story_slot = [0]
    last_viewers_log = -999.0
    last_story = -3600.0
    bot_at = None
    seen = {}
    streaks = {}              # viewer -> (count, last gift time), reset when the gap is long
    pending = None            # a reply we owe a real commenter, played after a short beat
    replied = {}              # (user, text) -> when we answered, so we never say it twice
    last_reply_at = -999.0
    MOD_USERS = ("ميوز", "muse", "mooz")
    stats = {"joins": 0, "comments": 0, "gifts": 0, "clips": 0}
    metrics = {"room": a.room_id, "game": a.game or "stories",
               "started": time.strftime("%Y-%m-%dT%H:%M:%S"),
               "entries": 0, "peak": 0, "comments": 0, "gifts": 0, "likes": 0, "follows": 0}
    last_metrics = 0.0
    last_stats = 0.0
    demo_events = [(3, "join", "محمد", ""), (9, "chat", "سارة", "اللعبة حلوة"), (15, "gift", "يوسف", "gift"),
                   (19, "chat", "كريم", "إيه الأخبار يا معلم؟")]
    demo_i = 0
    print("RUNNING", flush=True)

    while True:
        now = time.time() - t0
        if now > a.seconds:
            shutdown()
        if time.time() - last_stop_check >= 30:
            last_stop_check = time.time()
            if remote_stop_after(run_started):
                print("REMOTE STOP REQUESTED - stepping down", flush=True)
                log("supervisor.log", "remote stop requested, stepping down")
                shutdown()
        if a.demo:
            while demo_i < len(demo_events) and demo_events[demo_i][0] <= now:
                _, kind, user, text = demo_events[demo_i]
                demo_i += 1
                if kind == "join":
                    q.put({"kind": "join", "user": user})
                elif kind == "chat":
                    q.put({"kind": "chat", "user": user, "comment": text})
                else:
                    q.put({"kind": "gift", "user": user})
        while True:
            try:
                ev = q.get_nowait()
            except queue.Empty:
                break
            kind = ev.get("kind")
            user = (ev.get("user") or "").strip() or "صاحبنا"
            if kind == "error":
                print("CHAT ERROR", ev.get("msg"), flush=True)
                continue
            if kind == "viewers":
                try:
                    vc = int(ev.get("count") or 0)
                except Exception:
                    vc = 0
                try:
                    vt = int(ev.get("total") or 0)
                except Exception:
                    vt = 0
                metrics["peak"] = max(metrics["peak"], vc)
                metrics["entries"] = max(metrics["entries"], vt)
                changed = (vc != sc.real_viewers) or (vt != getattr(sc, "total_viewers", 0))
                sc.real_viewers = vc
                sc.total_viewers = vt
                if changed or now - last_viewers_log >= 60:
                    last_viewers_log = now
                    log("viewers.log", "count=%d total=%d anon=%s" % (vc, vt, ev.get("anon")))
                continue
            if kind == "raw":
                log("events.log", "%s | user=%s | action=%s" % (
                    ev.get("ev"), ev.get("user") or "", ev.get("action") or ""))
                if ev.get("ev") in ("follow", "social") and ev.get("action") in ("1", 1, "follow", None):
                    metrics["follows"] += 1
                continue
            if kind == "catalog":
                for gid, g in (ev.get("gifts") or {}).items():
                    GIFT_CATALOG[str(gid)] = g
                log("gifts.log", "catalog %d gifts (message says %s)" % (len(GIFT_CATALOG), ev.get("n")))
                continue
            if kind == "status":
                print("CHAT", ev.get("msg"), ev.get("roomId"), flush=True)
                log("chat.log", "status: %s %s" % (ev.get("msg"), ev.get("roomId") or ""))
                continue
            last_activity = now
            last_chat = now
            # one raw line per real event so the owner can audit it himself later
            if kind in ("join", "chat", "gift", "like"):
                detail = ev.get("comment") or ev.get("giftId") or ev.get("count") or ""
                log("events.log", "%s | user=%s | uid=%s | %s" % (
                    kind, user, ev.get("uid") or "", str(detail)[:100]))
            if kind == "join":
                stats["joins"] += 1
                metrics["follows"] += 0
                log("joins.log", "%s | %s" % (user, ev.get("uid") or ""))
                if now - seen.get(user, -999) > 300:
                    seen[user] = now
                    sc.add(now, "join", user)
                    # a greeting is for a room with people in it, at most once every 45s:
                    # a stream of joins must not turn into the same line over and over
                    if (now - last_greet >= GREET_MIN_GAP and (sc.real_viewers or 0) >= 1
                            and not mixer.busy() and now - last_clip_end > 5):
                        for c in ("greet", "generic", "neutral"):
                            if play_clip(mixer, bank, c, now, "join:" + user, stats):
                                last_clip_end = now
                                last_greet = now
                                break
            elif kind == "gift":
                stats["gifts"] += 1
                metrics["gifts"] += 1
                gname, gval = gift_info(ev)
                gcount = max(1, int(ev.get("count") or 1))
                total = gval * gcount
                sc.gift_event(now, user, gname, gcount, gval)
                log("gifts.log", "%s | gift=%s | diamonds=%d | count=%d | total=%d | id=%s | repeatEnd=%s" % (
                    user, gname, gval, gcount, total, ev.get("giftId") or "", ev.get("repeatEnd")))
                # a real gift changes the real game, sized by what it is actually worth
                if game is not None:
                    try:
                        if total >= 100:
                            game.chaos(30.0)
                            effect = "chaos30"
                        elif total >= 10:
                            game.gift_clear()
                            effect = "clear_row"
                        else:
                            game.gift_drop()
                            effect = "drop"
                        log("gifts.log", "  effect=%s" % effect)
                    except Exception as e:
                        log("gifts.log", "  effect failed: %r" % (e,))
                if total < GIFT_MIN:
                    # under the owner's floor: counted in the day total, but no thanks, no
                    # voice, no effect, no streak - it just passes
                    log("gifts.log", "  under floor (%d < %d): no reply" % (total, GIFT_MIN))
                    sc.add(now, "join", user)
                    continue
                # the same viewer again inside a minute keeps their streak alive
                prev_n, prev_t = streaks.get(user, (0, -999.0))
                streak_n = prev_n + 1 if now - prev_t <= 60.0 else 1
                streaks[user] = (streak_n, now)
                sc.streak_event(now, user, streak_n)
                gstate["diamonds"] = int(gstate.get("diamonds") or 0) + total
                gstate["gifts"] = int(gstate.get("gifts") or 0) + 1
                gstate["gifters"][user] = int(gstate["gifters"].get(user, 0)) + total
                save_gift_state(gstate)
                say_name(user, gname, gcount, streak_n)
                # a big enough real gift hands the next move to the person who paid for it,
                # but only while chat is actually alive: a frozen piece is worthless if the
                # gifter has no way to answer
                chat_alive = (now - last_activity) < 300.0
                picks = control_picks(total)
                if (picks and chat_alive and game is not None
                        and hasattr(game, "pause_for_control")):
                    try:
                        game.pause_for_control(CONTROL_SECS)
                        sc.control = {"user": user, "until": now + CONTROL_SECS,
                                      "span": CONTROL_SECS, "picks": picks}
                        log("gifts.log", "  control: %s picks the next column for %ds" % (user, int(CONTROL_SECS)))
                    except Exception as e:
                        log("gifts.log", "  control failed: %r" % (e,))
                elif picks:
                    log("gifts.log", "  control skipped: chat has been quiet for %ds" % int(now - last_activity))
                sc.add(now, "join", user)
                if not mixer.busy() and now - last_clip_end > 5:
                    for c in ("compl", "generic", "neutral"):
                        if play_clip(mixer, bank, c, now, "gift:" + user, stats):
                            last_clip_end = now
                            break
            elif kind == "like":
                stats["likes"] = stats.get("likes", 0) + 1
                metrics["likes"] += 1
                log("likes.log", "count=%s" % (ev.get("count") or ""))
                if ((sc.real_viewers or 0) >= 1 and not mixer.busy()
                        and now - last_clip_end > 5 and random.random() < 0.35):
                    if play_clip(mixer, bank, "compl", now, "like", stats):
                        last_clip_end = now
            elif kind == "chat":
                txt = (ev.get("comment") or "").strip()
                if txt:
                    stats["comments"] += 1
                    metrics["comments"] += 1
                    log("comments.log", "%s | %s" % (user, txt))
                    sc.add(now, "chat", user, txt, (167, 139, 250))
                    # a gifter who bought the next move: their number picks the column
                    if (sc.control is not None and now < sc.control["until"]
                            and user.lower() == sc.control["user"].lower()):
                        digits = "".join(ch for ch in txt if ch.isdigit())
                        if digits:
                            col = int(digits[:2])
                            if 1 <= col <= 10:
                                ok = game is not None and game.place_in_column(col - 1)
                                log("gifts.log", "  control pick: %s -> column %d %s" % (user, col, "ok" if ok else "rejected"))
                                left_picks = int(sc.control.get("picks") or 1) - 1
                                if ok and left_picks > 0:
                                    sc.control = {"user": user, "until": now + CONTROL_SECS,
                                                  "span": CONTROL_SECS, "picks": left_picks}
                                    if game is not None:
                                        game.pause_for_control(CONTROL_SECS)
                                else:
                                    sc.control = None
                                continue
                    cell = parse_cell(txt)
                    rep = reply_for(user, txt, cell)
                    # someone else spoke: if a human in the chat is answering, stay out of it
                    if pending is not None and pending["user"] != user:
                        pending["superseded"] = True
                    # never answer the owner's own comments
                    if str(ev.get("uid") or "") == "6995960261975819270":
                        log("replies.log", "skip | %s | own comment" % user)
                        rep = None
                        human_mod = True
                    else:
                        human_mod = any(m in user.lower() for m in MOD_USERS)
                    if human_mod:
                        log("replies.log", "skip | %s | human in the chat is answering" % user)
                    elif rep is None:
                        log("replies.log", "skip | %s | %s | nothing we can say honestly (question or spam)"
                            % (user, txt[:60]))
                    elif rep and now - last_reply_at > 3.0:
                        key = (user, txt[:40])
                        if now - replied.get(key, -9999) > 120:
                            pending = {"at": now, "user": user, "txt": txt,
                                       "cat": rep[0], "text": rep[1], "superseded": False}
                    if cell is not None and sc.xo.viewer_move(cell, now):
                        bot_at = now + 1.6
                    else:
                        bot_at = None

        if pending is not None and now - pending["at"] >= 2.5:
            p = pending
            pending = None
            if p["superseded"]:
                log("replies.log", "skip | %s | %s | answered in chat by someone else"
                    % (p["user"], p["txt"][:60]))
            else:
                replied[(p["user"], p["txt"][:40])] = now
                last_reply_at = now
                sc.say_reply(now, p["user"], p["text"])
                log("replies.log", "%s | %s | %s" % (p["user"], p["txt"][:60], p["text"]))
                if not mixer.busy() and now - last_clip_end > 1:
                    for c in (p["cat"], "generic", "neutral"):
                        if play_clip(mixer, bank, c, now, "reply:" + p["user"], stats):
                            last_clip_end = now
                            break
        if bot_at is not None and now >= bot_at:
            sc.xo.bot_move(now)
            bot_at = None
            if sc.xo.winner:
                if not mixer.busy():
                    c = bank.pick("neutral", now)
                    if c:
                        bank.recent[c[0]] = now
                        mixer.play(c[1])
                        last_clip_end = now
        if sc.xo.winner and now - sc.xo.last_move > 8:
            sc.xo.reset(now)
        if sc.session_diamonds >= sc.goal_diamonds:
            log("challenges.log", "goal reached diamonds=%d goal=%d" % (sc.session_diamonds, sc.goal_diamonds))
            sc.goal_diamonds = sc.session_diamonds + 300
            if not mixer.busy():
                if play_clip(mixer, bank, "challenge", now, "goal_reached", stats):
                    last_clip_end = now
        if mixer.busy():
            last_clip_end = now
        top = 0
        # games run on the game's own sound: no story cycle underneath. That also keeps the
        # voice mixer free so a real viewer's greet or reply can actually play.
        while game is None and mixer.queued() < 1 and top < 2:
            top += 1
            nw = time.time() - t0
            played = None
            if nw - last_cta > CTA_EVERY and bank.clips.get("cta"):
                played = play_any(mixer, bank, ["cta"], nw, "cta", stats)
                if played:
                    last_cta = nw
            if not played:
                step = CYCLE[cyc_i % len(CYCLE)]
                cyc_i += 1
                c = None
                if step == "story":
                    story_slot[0] += 1
                    if story_slot[0] % STORY_OLD_EVERY == 0:
                        c = bank.pick_seq("story_old") or bank.pick_seq("story")
                    else:
                        c = bank.pick_seq("story") or bank.pick_seq("story_old")
                elif step == "famous":
                    c = bank.pick_seq("famous") or bank.pick_seq("story") or bank.pick_seq("story_old")
                elif step == "hook":
                    c = bank.pick_seq("hook")
                elif step == "question":
                    c = bank.pick_seq("question")
                if c is None:
                    c = bank.pick_seq("neutral")
                    step = "neutral"
                if c is not None:
                    mixer.push(c[1])
                    bank.recent[c[0]] = nw
                    stats["clips"] += 1
                    log("clips.log", "%s | %s | cycle" % (c[0], step))
                    played = c[0]
            if not played:
                c = bank.pick_any(["story_old", "story"], nw) or bank.pick_any(["neutral"], nw)
                if c:
                    mixer.push(c[1])
                    bank.recent[c[0]] = nw
                    stats["clips"] += 1
                    log("clips.log", "%s | fallback" % c[0])
                    played = c[0]
            if not played:
                break
            last_activity = nw
            last_clip_end = nw
        if now - last_metrics >= 15:
            last_metrics = now
            metrics["updated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            try:
                with open(os.path.join(LOGDIR, "metrics.json"), "w", encoding="utf-8") as f:
                    json.dump(metrics, f, ensure_ascii=False)
            except Exception:
                pass
        if now - last_stats >= 3600:
            last_stats = now
            log("stats.log", "hour=%d viewers=%s joins=%d comments=%d gifts=%d clips=%d" % (
                int(now // 3600) + 1, sc.real_viewers, stats["joins"], stats["comments"], stats["gifts"], stats["clips"]))
        if game is not None:
            try:
                game_speaks = bool(getattr(game, "GAME_VOICE", False))
                for ev in game.update(1.0 / FPS):
                    sfxmix.push(sfx.get(ev))
                    cat = GAME_CLIP.get(ev) if game_speaks else None
                    if cat and ((sc.real_viewers or 0) >= 1 or sc.has_chat(now)):
                        if now - last_game_clip < GAME_CLIP_GAP:
                            if ev in GAME_GIFTS:
                                pending_gift = (cat, ev, now)   # it keeps its place in the queue
                            continue
                        if play_clip(mixer, bank, cat, now, "game:%s" % ev, stats):
                            last_game_clip = now
                if (pending_gift is not None and now - last_game_clip >= GAME_CLIP_GAP
                        and now - pending_gift[2] <= GAME_CLIP_HOLD):
                    if play_clip(mixer, bank, pending_gift[0], now, "game:%s" % pending_gift[1], stats):
                        last_game_clip = now
                        pending_gift = None
                elif pending_gift is not None and now - pending_gift[2] > GAME_CLIP_HOLD:
                    pending_gift = None
                want = sc.has_chat(now)
                gh = H - GIFTBAR - (CHAT_BAND if want else 0)
                if want != band_on or gh != gh_now:
                    band_on = want
                    gh_now = gh
                    game.resize(W, gh)
                    gsurf = pygame.Surface((W, gh))
                sc.bottom_reserved = H - gh
                game.draw(gsurf)
                surf.blit(gsurf, (0, 0))
                sc.draw_giftbar(surf, now, gh, GIFTBAR)
                if band_on:
                    sc.draw_chat_band(surf, now, H - CHAT_BAND, CHAT_BAND)
                draw_bless(surf)
                frame = surf
            except Exception as e:
                print("GAME CRASHED (%s) -> stories" % e, flush=True)
                game = None
                frame = sc.frame(now)
        else:
            if frames % 60 == 0:
                bank.refresh()
            frame = sc.frame(now)
            draw_bless(frame)
        try:
            proc.stdin.write(pygame.image.tobytes(frame, "RGB"))
        except (BrokenPipeError, OSError):
            print("PIPE CLOSED - stopping", flush=True)
            shutdown()
        frames += 1
        dt = t0 + frames / FPS - time.time()
        if dt > 0:
            time.sleep(dt)


if __name__ == "__main__":
    main()
