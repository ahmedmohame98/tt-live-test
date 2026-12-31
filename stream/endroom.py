#!/usr/bin/env python3
"""End a TikTok live room through the Streamlabs backend."""
import os, sys, urllib.request

tok = (os.environ.get("SLOBS_TOKEN") or "").strip()
room = sys.argv[1] if len(sys.argv) > 1 else ""
if not tok or not room:
    print("ENDROOM skip")
    sys.exit(0)
req = urllib.request.Request(
    "https://streamlabs.com/api/v5/slobs/tiktok/stream/%s/end" % room,
    data=b"", method="POST",
    headers={"Authorization": "Bearer " + tok, "User-Agent": "Mozilla/5.0"})
try:
    with urllib.request.urlopen(req, timeout=30) as r:
        print("ENDROOM", room, r.read().decode()[:120])
except Exception as e:
    print("ENDROOM fail", room, e)
