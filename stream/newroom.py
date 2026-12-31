#!/usr/bin/env python3
"""Create a TikTok live room via Streamlabs backend. Prints shell vars."""
import json, os, sys, urllib.request, uuid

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

boundary = "----" + uuid.uuid4().hex
fields = {"title": "قصص غموض وحوادث حقيقية | طول اليوم", "device_platform": "win32", "category": "", "audience_type": "0"}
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
try:
    with urllib.request.urlopen(req, timeout=30) as r:
        j = json.loads(r.read().decode())
except Exception as e:
    print("NEWROOM_FAIL %s" % e, file=sys.stderr)
    sys.exit(1)
if "id" not in j:
    print("NEWROOM_FAIL %s" % json.dumps(j)[:200], file=sys.stderr)
    sys.exit(1)
print('ROOM_ID="%s"' % j["id"])
print('RTMP="%s"' % j["rtmp"])
print('KEY="%s"' % j["key"])
