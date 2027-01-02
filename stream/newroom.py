#!/usr/bin/env python3
"""Create a TikTok live room via Streamlabs backend. Prints shell vars.

Title rotates per room so Streamlabs does not append its start timestamp
(it only suffixes when the title repeats the previous room's). Category is
resolved from the Streamlabs category search at runtime; anything unexpected
falls back to the previous behaviour (empty category) so room creation can
never fail because of it.
"""
import json, os, subprocess, sys, time, urllib.parse, urllib.request, uuid

BASE = os.path.dirname(os.path.abspath(__file__))
tok = (os.environ.get("SLOBS_TOKEN") or "").strip()
if not tok:
    try:
        tok = open(os.path.join(BASE, ".slobs_token")).read().strip()
    except Exception:
        tok = ""
if not tok:
    print("NEWROOM_FAIL no token", file=sys.stderr)
    sys.exit(1)

# no dates/times in the title; a different line each room keeps it looking current
# games that can run the stream; the room picks the next one in the rotation and the
# title follows it, so every room is a different game
# one game for a whole day, not one per room: every room inside the same 24 hours runs the
# same game, and the next game takes over when the day is up
GAMES = ["dinohack"]
GAME_DAY = 24 * 3600
# every room needs a different line: Streamlabs suffixes the start time when the new title
# repeats the previous room's, and a date in the title is exactly what we do not want
GAME_TITLES = {"starfighter": ["ألعاب — سبيس إنفيدرز", "تحدي الفضاء — ألعاب", "ألعاب مباشرة — سبيس إنفيدرز"],
               "tetris": ["ألعاب — تتريس", "تحدي تتريس — ألعاب", "ألعاب مباشرة — تتريس"],
               "dinohack": ["ألعاب — ديناصور", "تحدي الديناصور — ألعاب", "ألعاب مباشرة — ديناصور"]}
TITLES = [
    "ألعاب مباشرة — تحديات",
    "ألعاب — بث مباشر",
    "قعدة ألعاب",
]
CATEGORY_QUERIES = ["Gaming", "ألعاب", "Video Games", "Esports", "Games"]


def api_get(path):
    req = urllib.request.Request(
        "https://streamlabs.com/api/v5/slobs/tiktok/" + path,
        headers={"Authorization": "Bearer " + tok,
                 "User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=12) as r:
        return json.loads(r.read().decode())


def pick_category():
    """Best-effort real category id. Returns "" (old behaviour) on any doubt.
    One request in the happy path; the whole lookup is capped at 15s so a slow
    Streamlabs never delays a room handoff."""
    deadline = time.time() + 15
    for q in CATEGORY_QUERIES:
        if time.time() > deadline:
            break
        try:
            info = api_get("info?category=" + urllib.parse.quote(q[:25]))
        except Exception as e:
            print("category lookup fail (%s): %s" % (q, e), file=sys.stderr)
            continue
        for c in (info.get("categories") or []):
            mask = str(c.get("game_mask_id") or "").strip()
            name = str(c.get("full_name") or "").strip()
            if mask and name:
                print("category chosen: %s (%s) via %s" % (name, mask, q), file=sys.stderr)
                return mask
        if info.get("categories"):
            break
    print("category: none matched, using empty", file=sys.stderr)
    return ""


def remote_state():
    """stream/logs does not survive the job, so the game that is on air and the moment its
    day started are read from the status.json the last heartbeat pushed."""
    try:
        url = "https://raw.githubusercontent.com/%s/main/status.json" % os.environ.get(
            "GITHUB_REPOSITORY", "ahmedmohame98/tt-live-test")
        with urllib.request.urlopen(url, timeout=10) as r:
            d = json.loads(r.read().decode("utf-8"))
        return str(d.get("game") or ""), int(d.get("game_since") or 0)
    except Exception as e:
        print("remote game: %r" % (e,), file=sys.stderr)
        return "", 0


def remote_game():
    return remote_state()[0]


def next_game():
    """The game for this room: the same one all day, and the next one when its day is up."""
    cur, since = remote_state()
    now = int(time.time())
    if cur in GAMES and since and (now - since) < GAME_DAY:
        g, since = cur, since
    else:
        i = (GAMES.index(cur) + 1) % len(GAMES) if cur in GAMES else 0
        g, since = GAMES[i], now
    try:
        os.makedirs(os.path.join(BASE, "logs"), exist_ok=True)
        open(os.path.join(BASE, "logs", "last_game"), "w", encoding="utf-8").write(g)
        open(os.path.join(BASE, "logs", "game_since"), "w", encoding="utf-8").write(str(since))
    except Exception:
        pass
    return g


def live_title():
    """Title of the room that is on air right now, so the next room can avoid repeating it."""
    url = "https://www.tiktok.com/api-live/user/room/?aid=1988&sourceType=54&uniqueId=ahmed_m_rg"
    try:
        raw = subprocess.run(["curl", "-s", "--max-time", "10", "-A", "Mozilla/5.0",
                              "-H", "Referer: https://www.tiktok.com/@ahmed_m_rg/live", url],
                             capture_output=True, text=True, timeout=20).stdout
        d = json.loads(raw).get("data") or {}
        return str(((d.get("liveRoom") or {}).get("title") or "")).strip()
    except Exception:
        return ""


def live_room_id():
    """The tiktok room that is live right now, if any. Opening a second room while one is
    running is what made the audience see rooms open and die in the same minute."""
    try:
        url = ("https://www.tiktok.com/api-live/user/room/?aid=1988&sourceType=54"
               "&uniqueId=ahmed_m_rg")
        raw = subprocess.run(["curl", "-s", "--max-time", "10", "-A", "Mozilla/5.0",
                              "-H", "Referer: https://www.tiktok.com/@ahmed_m_rg/live", url],
                             capture_output=True, text=True, timeout=20).stdout
        d = json.loads(raw).get("data") or {}
        room = d.get("liveRoom") or {}
        if room.get("status") in (2, "2") or room.get("id_str") or room.get("id"):
            return str(room.get("id_str") or room.get("id") or "")
    except Exception:
        pass
    return ""


def next_title(game=""):
    """Rotate so a room never reuses the previous room's title (that is what
    makes Streamlabs append its start time)."""
    if game in GAME_TITLES:
        opts = GAME_TITLES[game]
        prev = live_title()
        for t in opts:
            if t != prev:
                return t
        return opts[0]
    path = os.path.join(BASE, "logs", "last_title")
    try:
        last = open(path, encoding="utf-8").read().strip()
    except Exception:
        last = ""
    i = (TITLES.index(last) + 1) % len(TITLES) if last in TITLES else 0
    title = TITLES[i]
    try:
        os.makedirs(os.path.join(BASE, "logs"), exist_ok=True)
        open(path, "w", encoding="utf-8").write(title)
    except Exception:
        pass
    return title


def new_room(title, category):
    boundary = "----" + uuid.uuid4().hex
    fields = {"title": title, "device_platform": "win32",
              "category": category, "audience_type": "0"}
    body = b""
    for k, v in fields.items():
        body += ("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n" % (boundary, k, v)).encode()
    body += ("--%s--\r\n" % boundary).encode()
    req = urllib.request.Request(
        "https://streamlabs.com/api/v5/slobs/tiktok/stream/start",
        data=body, method="POST",
        headers={"Authorization": "Bearer " + tok,
                 "Content-Type": "multipart/form-data; boundary=" + boundary,
                 "User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


try:
    game = next_game()
except Exception as e:
    print("game pick fail %s" % e, file=sys.stderr)
    game = ""
try:
    title = next_title(game)
except Exception as e:
    print("title fail %s" % e, file=sys.stderr)
    title = "ألعاب"
try:
    category = pick_category()
except Exception as e:
    print("category fail %s" % e, file=sys.stderr)
    category = ""
# one attempt, one session: a second stream/start in the same minute opened a second
# live room that nobody ever streamed to, and the audience saw the rooms flicker past
LOCK = os.path.join(BASE, "logs", "newroom_ts")
try:
    last_try = float(open(LOCK).read().strip())
except Exception:
    last_try = 0.0
wait = 45.0 - (time.time() - last_try)
if wait > 0:
    print("NEWROOM wait %.0fs: a session was opened a moment ago" % wait, file=sys.stderr)
    sys.exit(1)
try:
    open(LOCK, "w").write("%.1f" % time.time())
except Exception:
    pass
# is something already live right now? never open a room on top of one
for attempt in range(2):
    live = live_room_id()
    if not live:
        break
    if attempt == 0:
        print("NEWROOM a live room is already up (%s), checking again in 15s" % live,
              file=sys.stderr)
        time.sleep(15)
        continue
    print("NEWROOM a live room is still up (%s), opening one anyway" % live, file=sys.stderr)
try:
    j = new_room(title, category)
except Exception as e:
    print("NEWROOM_FAIL %s" % e, file=sys.stderr)
    sys.exit(1)
if "id" not in j:
    print("NEWROOM_FAIL %s" % json.dumps(j)[:200], file=sys.stderr)
    sys.exit(1)
print("NEWROOM ok title=%s category=%s game=%s" % (title, category or "-", game or "-"), file=sys.stderr)
# what the streamlabs answer actually carries: if it names the tiktok room we never have
# to depend on tiktok's throttled public api to find the chat room again
try:
    keys = sorted(j.keys())
    looks = {k: j[k] for k in keys if isinstance(j[k], (str, int)) and "room" in k.lower()}
    print("NEWROOM fields=%s room_like=%s" % (keys, looks), file=sys.stderr)
except Exception:
    pass
# a stable room id source: ask streamlabs what it knows about this live and keep the answer
try:
    info = api_get("info")
    flat = {k: info[k] for k in sorted(info.keys()) if isinstance(info[k], (str, int))}
    print("SLOBS info fields=%s" % (flat,), file=sys.stderr)
    with open(os.path.join(BASE, "logs", "slobs_info.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False)
except Exception as e:
    print("SLOBS info failed: %r" % (e,), file=sys.stderr)
print('ROOM_ID="%s"' % j["id"])
print('GAME="%s"' % game)
print('RTMP="%s"' % j["rtmp"])
print('KEY="%s"' % j["key"])
