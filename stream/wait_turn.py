#!/usr/bin/env python3
"""Decide whether this run should stream now, wait for the previous run, or skip.

chain (repository_dispatch) -> wait for the run named in wait_for, or for any other
in-progress run, up to MAX_WAIT seconds, then start streaming.
schedule / manual -> skip if any other run is already in progress or queued.
Prints "yes" or "no" on stdout (consumed as a step output).
"""
import json, os, time, urllib.request

TOK = (os.environ.get("GH_TOKEN") or "").strip()
REPO = os.environ.get("GITHUB_REPOSITORY", "ahmedmohame98/tt-live-test")
SELF = str(os.environ.get("SELF_RUN_ID") or "")
WAIT_FOR = str(os.environ.get("WAIT_FOR") or "").strip()
EVENT = os.environ.get("EVENT_NAME", "")
ISSUE_TITLE = (os.environ.get("ISSUE_TITLE") or "").lower()
MAX_WAIT = int(os.environ.get("MAX_WAIT") or 1200)
H = {"Authorization": "Bearer " + TOK, "Accept": "application/vnd.github+json", "User-Agent": "guard"}


def run_status(rid):
    url = "https://api.github.com/repos/%s/actions/runs/%s" % (REPO, rid)
    req = urllib.request.Request(url, headers=H)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode()).get("status")


def runs():
    url = "https://api.github.com/repos/%s/actions/runs?per_page=30" % REPO
    req = urllib.request.Request(url, headers=H)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode()).get("workflow_runs", [])
    except Exception as e:
        print("guard: api error %s" % e, flush=True)
        return []


def busy(exclude=()):
    out = []
    for r in runs():
        if r.get("name") != "tiktok-live":
            continue
        if str(r.get("id")) in exclude or str(r.get("id")) == SELF:
            continue
        if r.get("status") in ("in_progress", "queued", "waiting", "pending", "requested"):
            out.append(r)
    return out


def main():
    # an issue titled with [open] means: open a room now, do not wait for the live run
    if EVENT == "issues" and "[open]" in ISSUE_TITLE:
        print("yes", flush=True)
        return
    if EVENT in ("schedule", "workflow_dispatch"):
        b = busy()
        print("yes" if not b else "no", flush=True)
        return
    # chain: wait for the previous run to finish, then take over
    target = WAIT_FOR or None
    t0 = time.time()
    errs = 0
    while time.time() - t0 < MAX_WAIT:
        try:
            if target:
                st = run_status(target)
                if st in ("completed", None):
                    # only the run we were told to replace matters: another warm successor
                    # waiting in the same gap must not block us (that cost 5 minutes today)
                    print("yes", flush=True)
                    return
                errs = 0
            else:
                if not busy():
                    print("yes", flush=True)
                    return
                errs = 0
        except Exception as e:
            errs += 1
            print("guard: error %s (%d)" % (e, errs), flush=True)
            if errs >= 5:
                print("no", flush=True)
                return
        time.sleep(2)
    print("no", flush=True)


if __name__ == "__main__":
    main()
