#!/usr/bin/env python3
"""Drop new voiced clips into stream/clips/.

Usage: python3 ingest_clips.py <folder> [<folder> ...]

Accepts wav files named h01-h20, m01-m160, q01-q60 (also s*/n*/fl*/f*).
Any file is converted to 44100 Hz mono PCM16 and replaces an existing clip
with the same name. Prints a manifest and flags bad files.
"""
import os, shutil, subprocess, sys, tempfile, wave

ALLOWED = ("h", "m", "q", "fa", "s", "n", "fl", "f", "cta", "l")

def cid_of(fn):
    b = os.path.splitext(os.path.basename(fn))[0].lower()
    return b

def ok_id(cid):
    for p in ALLOWED:
        if cid.startswith(p) and cid[len(p):].isdigit():
            return True
    return False

def main(folders):
    here = os.path.dirname(os.path.abspath(__file__))
    dest = os.path.join(here, "clips")
    os.makedirs(dest, exist_ok=True)
    seen, bad, total = [], [], 0
    for folder in folders:
        for fn in sorted(os.listdir(folder)):
            if not fn.lower().endswith((".wav", ".mp3", ".m4a", ".ogg")):
                continue
            cid = cid_of(fn)
            if not ok_id(cid):
                bad.append((fn, "name not in h/m/q set"))
                continue
            src = os.path.join(folder, fn)
            tmp = tempfile.mktemp(suffix=".wav")
            r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src,
                                "-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", tmp],
                               capture_output=True, text=True)
            if r.returncode != 0 or not os.path.exists(tmp):
                bad.append((fn, (r.stderr or "convert failed").strip()[:120]))
                continue
            try:
                w = wave.open(tmp)
                dur = w.getnframes() / float(w.getframerate())
                w.close()
            except Exception as e:
                bad.append((fn, "unreadable: %s" % e))
                continue
            if dur < 0.3:
                bad.append((fn, "too short %.2fs" % dur))
                continue
            if dur > 240:
                bad.append((fn, "too long %.0fs" % dur))
                continue
            shutil.move(tmp, os.path.join(dest, cid + ".wav"))
            seen.append((cid, round(dur, 1)))
            total += 1
    seen.sort()
    print("installed %d clips" % total)
    for cid, dur in seen:
        print("  %-6s %6.1fs" % (cid, dur))
    if bad:
        print("REJECTED %d:" % len(bad))
        for fn, why in bad:
            print("  %s -> %s" % (fn, why))
    for pre in ("h", "m", "q", "fa"):
        n = len([1 for c, _ in seen if c.startswith(pre) and c[len(pre):].isdigit()])
        have = len([f for f in os.listdir(dest) if f.startswith(pre) and f.endswith(".wav")])
        print("%s*: installed %d, now on disk %d" % (pre, n, have))
    return 0 if not bad else 1

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1:]))
