#!/usr/bin/env python3
"""Dispatch the successor run shortly before this job ends, so the next runner is
already installed and waiting when the current stream stops."""
import json, os, time, urllib.request

TOK = (os.environ.get("DISPATCH_TOKEN") or "").strip()
REPO = os.environ.get("GITHUB_REPOSITORY", "ahmedmohame98/tt-live-test")
SELF = str(os.environ.get("GITHUB_RUN_ID") or "")
SECS = int(os.environ.get("SECS") or 19500)
# a slow runner takes ~10 min from dispatch to the guard; dispatching 20 min ahead keeps
# the successor fully installed before the current stream stops
LEAD = int(os.environ.get("LEAD") or 1200)

if not TOK:
    raise SystemExit(0)

time.sleep(max(0, SECS - LEAD))
body = json.dumps({"event_type": "chain",
                   "client_payload": {"seconds": str(SECS), "warm": "1", "wait_for": SELF}}).encode()
req = urllib.request.Request("https://api.github.com/repos/%s/dispatches" % REPO, data=body, method="POST",
                             headers={"Authorization": "Bearer " + TOK,
                                      "Accept": "application/vnd.github+json",
                                      "User-Agent": "nextrun"})
for attempt in range(3):
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            print("nextrun dispatched http=%s (wait_for=%s)" % (r.status, SELF), flush=True)
            break
    except Exception as e:
        print("nextrun fail %s" % e, flush=True)
        time.sleep(10)
