#!/usr/bin/env python3
"""Push a small status.json to the repo every 30 min so the chain is observable while a job runs."""
import base64, json, os, subprocess, sys, time, urllib.request

TOK = (os.environ.get("DISPATCH_TOKEN") or "").strip()
REPO = os.environ.get("GITHUB_REPOSITORY", "ahmedmohame98/tt-live-test")
HERE = os.path.dirname(os.path.abspath(__file__))
LOGS = os.path.join(HERE, "logs")
API = "https://api.github.com/repos/%s/contents/status.json" % REPO
H = {"Authorization": "Bearer " + TOK, "Accept": "application/vnd.github+json", "User-Agent": "heartbeat"}


def gift_state():
    """The day's gift total and board, carried inside status.json so the next job and the
    next room pick them up instead of starting from zero."""
    try:
        with open(os.path.join(LOGS, "gift_state.json"), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def room_gap():
    """When the last room closed and when this one opened, with the gap between them.
    The owner asked for the number: no gap may ever reach thirty minutes."""
    out = {}
    try:
        with open(os.path.join(LOGS, "supervisor.log"), encoding="utf-8") as f:
            lines = f.readlines()
    except Exception:
        return out
    import re
    last_start = None
    last_exit = None
    for l in lines:
        m = re.search(r"^(\S+) room=(\d+) start \(downtime_before=(\d+)s", l)
        if m:
            last_start = (m.group(1), m.group(2), int(m.group(3)))
        m2 = re.search(r"^(\S+) runner exited rc=(-?\d+) after (\d+)s", l)
        if m2:
            last_exit = (m2.group(1), int(m2.group(3)))
    if last_start:
        out["room_opened_at"] = last_start[0]
        out["room_id"] = last_start[1]
        out["gap_s"] = last_start[2]
    if last_exit:
        out["last_runner_exit_at"] = last_exit[0]
        out["last_runner_ran_s"] = last_exit[1]
    return out


def rooms_opened():
    """How many rooms this job opened, and how many times it failed to open one. One room
    per job is the target; anything above that is the bug the owner saw."""
    try:
        with open(os.path.join(LOGS, "supervisor.log"), encoding="utf-8") as f:
            lines = f.readlines()
    except Exception:
        return {}
    starts = sum(1 for l in lines if " start (downtime_before" in l)
    fails = sum(1 for l in lines if "NEWROOM FAILED" in l)
    waits = sum(1 for l in lines if "NEWROOM wait" in l)
    return {"rooms": starts, "newroom_failures": fails, "newroom_rate_limited": waits}


def game_since():
    """When the game on air started its day, so the next room knows whether it is still
    inside the same 24 hours or a new game is due."""
    try:
        with open(os.path.join(LOGS, "game_since"), encoding="utf-8") as f:
            return int(float(f.read().strip()))
    except Exception:
        return 0


def job_span():
    """When this round started and when it is due to end, so the record shows whether the
    round actually lasted its five and a half hours."""
    try:
        with open(os.path.join(LOGS, "job_span.json"), encoding="utf-8") as f:
            d = json.load(f)
        out = {"started": int(d.get("started") or 0), "max_s": int(d.get("max") or 0),
               "ends_expected": int(d.get("ends_expected") or 0)}
        if d.get("ended"):
            out["ended"] = int(d["ended"])
            out["streamed_s"] = max(0, int(d["ended"]) - out["started"])
        return out
    except Exception:
        return {}


def best_score():
    """The runner's record, carried in status.json so it survives a restart."""
    try:
        with open(os.path.join(LOGS, "best_score.json"), encoding="utf-8") as f:
            return int(json.load(f).get("best", 0))
    except Exception:
        return 0


def viewers_marks():
    """The room's own viewer counter: what the audience did at minute three and minute ten,
    and the best number the room reached. Real counts only. The log takes a line whenever
    the number changes, so the minute is read from the timestamp, not the line number."""
    try:
        with open(os.path.join(LOGS, "viewers.log"), encoding="utf-8") as f:
            lines = [l.strip() for l in f if "count=" in l]
    except Exception:
        return {}
    rows = []
    for l in lines:
        try:
            ts = l.split(" | ")[0]
            v = int(l.split("count=", 1)[1].split()[0])
            rows.append((ts, v))
        except Exception:
            pass
    if not rows:
        return {}
    t0 = rows[0][0]
    def at(minute):
        target = _plus(t0, minute)
        for ts, v in rows:
            if ts[11:16] >= target:
                return v
        return rows[-1][1]
    return {"lines": len(rows),
            "at_3min": at(3),
            "at_10min": at(10),
            "peak": max(v for _, v in rows),
            "last": rows[-1][1]}


def _plus(ts, minutes):
    """HH:MM of ts plus minutes, as a string that compares correctly inside one day."""
    try:
        h, m = int(ts[11:13]), int(ts[14:16])
    except Exception:
        return "99:99"
    total = h * 60 + m + minutes
    return "%02d:%02d" % ((total // 60) % 24, total % 60)


def room_gap():
    """When the last room closed and when this one opened, with the gap between them.
    The owner asked for the number: no gap may ever reach thirty minutes."""
    out = {}
    try:
        with open(os.path.join(LOGS, "supervisor.log"), encoding="utf-8") as f:
            lines = f.readlines()
    except Exception:
        return out
    import re
    last_start = None
    last_exit = None
    for l in lines:
        m = re.search(r"^(\S+) room=(\d+) start \(downtime_before=(\d+)s", l)
        if m:
            last_start = (m.group(1), m.group(2), int(m.group(3)))
        m2 = re.search(r"^(\S+) runner exited rc=(-?\d+) after (\d+)s", l)
        if m2:
            last_exit = (m2.group(1), int(m2.group(3)))
    if last_start:
        out["room_opened_at"] = last_start[0]
        out["room_id"] = last_start[1]
        out["gap_s"] = last_start[2]
    if last_exit:
        out["last_runner_exit_at"] = last_exit[0]
        out["last_runner_ran_s"] = last_exit[1]
    return out


def rooms_opened():
    """How many rooms this job opened, and how many times it failed to open one. One room
    per job is the target; anything above that is the bug the owner saw."""
    try:
        with open(os.path.join(LOGS, "supervisor.log"), encoding="utf-8") as f:
            lines = f.readlines()
    except Exception:
        return {}
    starts = sum(1 for l in lines if " start (downtime_before" in l)
    fails = sum(1 for l in lines if "NEWROOM FAILED" in l)
    waits = sum(1 for l in lines if "NEWROOM wait" in l)
    return {"rooms": starts, "newroom_failures": fails, "newroom_rate_limited": waits}


def game_since():
    """When the game on air started its day, so the next room knows whether it is still
    inside the same 24 hours or a new game is due."""
    try:
        with open(os.path.join(LOGS, "game_since"), encoding="utf-8") as f:
            return int(float(f.read().strip()))
    except Exception:
        return 0


def job_span():
    """When this round started and when it is due to end, so the record shows whether the
    round actually lasted its five and a half hours."""
    try:
        with open(os.path.join(LOGS, "job_span.json"), encoding="utf-8") as f:
            d = json.load(f)
        out = {"started": int(d.get("started") or 0), "max_s": int(d.get("max") or 0),
               "ends_expected": int(d.get("ends_expected") or 0)}
        if d.get("ended"):
            out["ended"] = int(d["ended"])
            out["streamed_s"] = max(0, int(d["ended"]) - out["started"])
        return out
    except Exception:
        return {}


def best_score():
    """The runner's record, carried in status.json so it survives a restart."""
    try:
        with open(os.path.join(LOGS, "best_score.json"), encoding="utf-8") as f:
            return int(json.load(f).get("best", 0))
    except Exception:
        return 0


def viewers_marks():
    """The room's own viewer counter, written about once a minute: what the audience did
    in the first three and first ten minutes, and the best number the room reached.
    Real counts only - the file is empty when the room reported nothing."""
    try:
        with open(os.path.join(LOGS, "viewers.log"), encoding="utf-8") as f:
            lines = [l.strip() for l in f if "count=" in l]
    except Exception:
        return {}
    vals = []
    for l in lines:
        try:
            vals.append(int(l.split("count=", 1)[1].split()[0]))
        except Exception:
            pass
    if not vals:
        return {}
    return {"minutes": len(vals),
            "at_3min": vals[min(2, len(vals) - 1)],
            "at_10min": vals[min(9, len(vals) - 1)],
            "peak": max(vals),
            "last": vals[-1]}


def current_game():
    """Which game this room is running, so the next room can pick the next one in the
    rotation even though stream/logs never leaves the job. Before the room has picked one,
    the previous room's game is kept: blanking it here is what sent the rotation back to
    tetris twice."""
    try:
        with open(os.path.join(LOGS, "game.txt"), encoding="utf-8") as f:
            g = f.read().strip()
        if g:
            return g
    except Exception:
        pass
    try:
        url = "https://raw.githubusercontent.com/%s/main/status.json" % REPO
        with urllib.request.urlopen(url, timeout=8) as r:
            return str(json.loads(r.read().decode("utf-8")).get("game") or "")
    except Exception:
        return ""


def lines(name):
    try:
        with open(os.path.join(LOGS, name), encoding="utf-8") as f:
            return sum(1 for _ in f)
    except Exception:
        return 0


def tail(name, n=12):
    try:
        with open(os.path.join(LOGS, name), encoding="utf-8") as f:
            return [l.strip()[:160] for l in f.readlines()[-n:]]
    except Exception:
        return []


def count(name, needle):
    try:
        with open(os.path.join(LOGS, name), encoding="utf-8") as f:
            return sum(1 for l in f if needle in l)
    except Exception:
        return 0


def last(name, key="count="):
    try:
        with open(os.path.join(LOGS, name), encoding="utf-8") as f:
            ls = [l.strip() for l in f if l.strip()]
        if not ls:
            return ""
        v = ls[-1]
        return v.split(key, 1)[1].strip() if key in v else v
    except Exception:
        return ""


def tiktok_stats():
    """Public profile API via curl (urllib gets an empty 200 from it). It can lag behind the
    room we are publishing to, so it is reported separately and never mixed with our counters."""
    url = ("https://www.tiktok.com/api-live/user/room/?aid=1988&sourceType=54&uniqueId=ahmed_m_rg")
    try:
        raw = subprocess.run(["curl", "-s", "--max-time", "15", "-A", "Mozilla/5.0",
                              "-H", "Referer: https://www.tiktok.com/@ahmed_m_rg/live", url],
                             capture_output=True, text=True, timeout=25).stdout
        if not raw.strip():
            return {"error": "empty response (blocked or rate limited)"}
        d = json.loads(raw).get("data") or {}
        lr = d.get("liveRoom") or {}
        st = lr.get("liveRoomStats") or {}
        return {"room_id": (d.get("user") or {}).get("roomId", ""), "status": lr.get("status"),
                "enter_count": st.get("enterCount"), "user_count": st.get("userCount")}
    except Exception as e:
        return {"error": str(e)[:80]}


def metrics():
    """Per-room numbers written by live_run.py: entries, peak concurrent, comments,
    gifts, likes, follows."""
    try:
        with open(os.path.join(LOGS, "metrics.json"), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def audio():
    """Silence guard state written by live_run.py every 5 s."""
    try:
        with open(os.path.join(LOGS, "audio.json"), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def broadcast_audio():
    """Loudness of the actual TikTok live, not the local file: pull a few seconds of the
    published stream and read it. Fails soft with an error string."""
    url = "https://www.tiktok.com/@ahmed_m_rg/live"
    if not room():
        return {"skipped": "no room yet"}
    try:
        r = subprocess.run([sys.executable, "-m", "yt_dlp", "-f", "flv-hd", "-g", url],
                           capture_output=True, text=True, timeout=75)
        pu = next((l.strip() for l in r.stdout.splitlines() if l.strip().startswith("http")), "")
        if not pu:
            return {"error": "no stream url: " + (r.stderr or "").strip()[-120:]}
        f = subprocess.run(["ffmpeg", "-hide_banner", "-t", "8", "-i", pu, "-vn",
                            "-af", "ebur128=peak=true", "-f", "null", "-"],
                           capture_output=True, text=True, timeout=90)
        lufs = None
        for line in f.stderr.splitlines():
            if "LUFS" in line and " I:" in line:
                try:
                    lufs = float(line.split(" I:")[1].split("LUFS")[0].strip())
                except Exception:
                    pass
        if lufs is None:
            return {"error": "no loudness reading"}
        out = {"lufs": lufs, "updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        if lufs < -50.0:
            out["silent"] = True
            try:
                with open(os.path.join(LOGS, "silence.log"), "a", encoding="utf-8") as fh:
                    fh.write("%s | BROADCAST SILENT lufs=%.1f\n" % (out["updated"], lufs))
            except Exception:
                pass
        return out
    except Exception as e:
        return {"error": str(e)[:100]}


def chat_room():
    try:
        return open(os.path.join(LOGS, "chat_room")).read().strip()
    except Exception:
        return ""


def room():
    try:
        return open(os.path.join(LOGS, "current_room")).read().strip()
    except Exception:
        return ""


def push():
    body = {
        "run_id": os.environ.get("GITHUB_RUN_ID", ""),
        "updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "room": room(),
        "chat_room": chat_room(),
        "joins": lines("joins.log"),
        "comments": lines("comments.log"),
        "gifts": lines("gifts.log"),
        "clips": lines("clips.log"),
        "replies": lines("replies.log"),
        "restarts": count("supervisor.log", "runner exited"),
        "supervisor_tail": tail("supervisor.log"),
        "chat_tail": tail("chat.log"),
        "events_tail": tail("events.log", 10),
        "joins_tail": tail("joins.log", 10),
        "clips_tail": tail("clips.log", 10),
        "viewers": last("viewers.log"),
        "likes": lines("likes.log"),
        "events": lines("events.log"),
        "chat_lines": lines("chat.log"),
        "metrics": metrics(),
        "gift_state": gift_state(),
        "best_score": best_score(),
        "game": current_game(),
        "game_since": game_since(),
        "viewers_marks": viewers_marks(),
        "job": job_span(),
        "rooms": rooms_opened(),
        "gap": room_gap(),
        "audio": audio(),
        "audio_broadcast": broadcast_audio(),
        "tiktok": tiktok_stats(),
    }
    data = json.dumps(body, ensure_ascii=False, indent=1).encode()
    req = urllib.request.Request(API, headers=H)
    sha = None
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            sha = json.loads(r.read().decode()).get("sha")
    except Exception:
        pass
    payload = {"message": "status", "content": base64.b64encode(data).decode(), "branch": "main"}
    if sha:
        payload["sha"] = sha
    req = urllib.request.Request(API, data=json.dumps(payload).encode(), method="PUT", headers=H)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            print("heartbeat", r.status, flush=True)
    except Exception as e:
        print("heartbeat fail", e, flush=True)


if TOK:
    while True:
        push()
        time.sleep(1800)
