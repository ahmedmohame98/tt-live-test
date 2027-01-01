#!/usr/bin/env python3
"""If this run stopped streaming before its full window, start the successor now.

A run that ends early - the streamer crashed, the room closed, the key went bad - would
otherwise leave the stream dark until a cron fire, and github throttles those to a few a
day. This dispatches the same chain event the scheduled successor uses, so the guard makes
the new run wait for this one to finish and then takes over within seconds.

Silent when the run did its full window: that successor was already dispatched by
nextrun.py fifteen minutes ago.
"""
import json, os, time, urllib.request

TOK = (os.environ.get("DISPATCH_TOKEN") or "").strip()
REPO = os.environ.get("GITHUB_REPOSITORY", "ahmedmohame98/tt-live-test")
SELF = str(os.environ.get("GITHUB_RUN_ID") or "")
SHORT_BY = 600          # a run that streamed within 10 min of its window is a normal end


def span():
    try:
        with open("stream/logs/job_span.json", encoding="utf-8") as f:
            d = json.load(f)
        started = int(d.get("started") or 0)
        ended = int(d.get("ended") or time.time())
        return started, ended, int(d.get("max") or 0)
    except Exception:
        return 0, 0, 0


def successor_waiting():
    """The scheduled successor may already be sitting in the guard: dispatching a second
    one would only queue behind it for hours."""
    if not TOK:
        return False
    try:
        req = urllib.request.Request(
            "https://api.github.com/repos/%s/actions/runs?per_page=15" % REPO,
            headers={"Authorization": "Bearer " + TOK,
                     "Accept": "application/vnd.github+json", "User-Agent": "recover"})
        with urllib.request.urlopen(req, timeout=15) as r:
            runs = json.loads(r.read().decode()).get("workflow_runs", [])
    except Exception:
        return False
    for r in runs:
        if str(r.get("id")) == SELF or r.get("name") != "tiktok-live":
            continue
        if r.get("status") in ("queued", "waiting", "pending", "requested"):
            return True
    return False


def main():
    started, ended, mx = span()
    if not started or not mx:
        print("recover: no span recorded, nothing to judge", flush=True)
        return
    streamed = max(0, ended - started)
    print("recover: streamed %ds of %ds" % (streamed, mx), flush=True)
    if streamed >= mx - SHORT_BY:
        print("recover: full window, successor already dispatched", flush=True)
        return
    if not TOK:
        print("recover: no token, cannot dispatch", flush=True)
        return
    if successor_waiting():
        print("recover: a successor is already waiting", flush=True)
        return
    body = json.dumps({"event_type": "chain",
                       "client_payload": {"seconds": str(mx), "warm": "1",
                                          "wait_for": SELF}}).encode()
    req = urllib.request.Request("https://api.github.com/repos/%s/dispatches" % REPO,
                                 data=body, method="POST",
                                 headers={"Authorization": "Bearer " + TOK,
                                          "Accept": "application/vnd.github+json",
                                          "User-Agent": "recover"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                print("recover: dispatched http=%s" % r.status, flush=True)
                return
        except Exception as e:
            print("recover: dispatch failed %s" % e, flush=True)
            time.sleep(8)


if __name__ == "__main__":
    main()
