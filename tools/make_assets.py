#!/usr/bin/env python3
"""Builds the smaller picture sets and the download list for the offline feature.

Run from the repo root:   python3 tools/make_assets.py
It reads  img/  (the originals, except img/sm_old which the game does not use) and writes
  img-med/   medium quality (WebP, smaller pictures)
  img-low/   low quality    (WebP, much smaller pictures)
  assets-manifest.json   every file the game needs, with its size at each quality
Needs: pip install pillow
"""
import json, os, sys
from multiprocessing import Pool
from PIL import Image

SRC = "img"
SKIP = {"sm_old"}                      # old card pictures the game does not use
IMG_EXT = (".jpg", ".jpeg", ".png")
# (scale, webp quality) per quality level, by first folder under img/
SCALES = {
    "sm":     {"med": (0.60, 80), "low": (0.30, 70)},   # big card pictures
    "lg":     {"med": (1.00, 82), "low": (0.60, 72)},   # small card pictures
    "Boards": {"med": (0.60, 80), "low": (0.35, 70)},
    "icons":  {"med": (1.00, 88), "low": (0.70, 80)},
}
DEFAULT = {"med": (0.80, 80), "low": (0.50, 70)}
OTHER_DIRS = ["audio", "sfx", "fonts"]  # copied as they are for every quality (listed only)

def rel_parts(path):
    return os.path.relpath(path, SRC).replace(os.sep, "/")

def convert(args):
    path, = args
    rel = rel_parts(path)
    top = rel.split("/")[0] if "/" in rel else ""
    out = {"rel": rel, "hi": os.path.getsize(path)}
    try:
        im = Image.open(path); im.load()
    except Exception as e:
        print("skip", rel, e, file=sys.stderr); return out
    for tier in ("med", "low"):
        scale, q = SCALES.get(top, DEFAULT)[tier]
        w, h = max(8, round(im.width * scale)), max(8, round(im.height * scale))
        r = im if (w, h) == im.size else im.resize((w, h), Image.LANCZOS)
        mode = "RGBA" if (r.mode in ("RGBA", "LA") or (r.mode == "P" and "transparency" in r.info)) else "RGB"
        r = r.convert(mode)
        dst = os.path.join("img-" + tier, os.path.splitext(rel)[0] + ".webp")
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        r.save(dst, "WEBP", quality=q, method=5)
        out[tier] = os.path.getsize(dst)
    return out

def main():
    files = []
    for root, dirs, names in os.walk(SRC):
        if root == SRC:
            dirs[:] = [d for d in dirs if d not in SKIP]
        for n in names:
            files.append(os.path.join(root, n))
    imgs = [f for f in files if f.lower().endswith(IMG_EXT)]
    others = [f for f in files if not f.lower().endswith(IMG_EXT)]       # e.g. favicon
    with Pool(max(1, os.cpu_count() or 1)) as p:
        res = p.map(convert, [(f,) for f in imgs], chunksize=20)
    entries = []
    for r in sorted(res, key=lambda r: r["rel"]):
        entries.append(["img/" + r["rel"], r["hi"], r.get("med", r["hi"]), r.get("low", r["hi"])])
    for f in others:
        s = os.path.getsize(f); entries.append([f.replace(os.sep, "/"), s, s, s])
    for d in OTHER_DIRS:
        for root, _, names in os.walk(d):
            for n in names:
                f = os.path.join(root, n); s = os.path.getsize(f)
                entries.append([f.replace(os.sep, "/"), s, s, s])
    man = {"version": 1, "files": entries}
    with open("assets-manifest.json", "w") as fh:
        json.dump(man, fh, separators=(",", ":"))
    tot = [sum(e[i] for e in entries) for i in (1, 2, 3)]
    print("files:", len(entries), " high %.0f MB  medium %.0f MB  low %.0f MB" % tuple(t / 1e6 for t in tot))

if __name__ == "__main__":
    main()
