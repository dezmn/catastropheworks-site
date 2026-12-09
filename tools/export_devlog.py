#!/usr/bin/env python3
"""Export the dev timeline's images: data/devlog/thumbs/<name>.jpg -> assets/devlog/<date>-<title>.webp.

ONE job: turn every image named in data/devlog/timeline.txt into the WebP the devlog page serves.
Run it after adding a row with an image (build.py stops on a row whose WebP is missing).

    python3 tools/export_devlog.py           # export missing/stale WebPs
    python3 tools/export_devlog.py --check   # list rows and whether their WebP is current

Footguns:
- The masters are the timeline's own thumbnails (<= 400 px wide). They are exported at their native
  size, never upscaled: a devlog card is ~280 px wide, so they are enough, and a bigger frame means
  a bigger master in data/devlog/thumbs/, not a resize here.
- These are work-in-progress frames (debug views, plans, early builds). They live only on the
  devlog page and are not part of shots.txt, which is the product-image manifest.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import catalog  # noqa: E402

SRC, DST = ROOT / "data" / "devlog" / "thumbs", ROOT / "assets" / "devlog"


def main() -> int:
    rows, _ = catalog.load_devlog(ROOT / "data" / "devlog" / "timeline.txt")
    pairs = [(r["image"], catalog.devlog_webp(r)) for r in rows if r["image"]]
    names = [p[0] for p in pairs]
    check = "--check" in sys.argv
    if not check:
        from PIL import Image
        DST.mkdir(parents=True, exist_ok=True)
    done = 0
    for name, out in pairs:
        src = SRC / name
        if not src.exists():
            raise SystemExit(f"timeline.txt names {name}, but {src} does not exist")
        dst = DST / out  # public name from date + title: the source id never reaches a URL
        fresh = dst.exists() and dst.stat().st_mtime >= src.stat().st_mtime
        if check:
            print(f"{'ok   ' if fresh else 'STALE'} {name}")
            continue
        if not fresh:
            Image.open(src).convert("RGB").save(dst, "webp", quality=82, method=6)
            done += 1
    keep = {p[1] for p in pairs}
    orphans = sorted(p.name for p in DST.glob("*.webp") if p.name not in keep) if DST.exists() else []
    if orphans:
        for o in orphans:  # a renamed title leaves its old WebP behind; it is generated, so drop it
            (DST / o).unlink()
        print(f"removed {len(orphans)} orphan WebP(s)")
    if not check:
        print(f"{len(names)} images, {done} exported -> {DST.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
