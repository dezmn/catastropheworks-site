#!/usr/bin/env python3
"""Export the site's images from the masters listed in data/shots.txt.

ONE job: turn the master PNGs (and the one composite) into the webp sizes the pages reference, and
delete webps that no row asks for, so the deployed site never carries an orphan image.

    python3 tools/export_shots.py             # export + prune
    python3 tools/export_shots.py --check      # export nothing; list every row with its master's date
                                               # (a use row whose master predates a scene change is stale)

Run it before build.py whenever shots.txt or a master changes. Files are only rewritten when the
source is newer, so a plain rebuild costs nothing. The manifest curates by hand: nothing here picks
"the newest file" for you, so --check prints the masters' dates to make a stale one visible.
"""
import sys
from datetime import datetime
from pathlib import Path

from PIL import Image

import catalog

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "assets" / "shots"
FRAMES = Path.home() / ".local/share/Catastrophe/photos/daycycle"

RATIOS = {"16:9": (16, 9), "63:50": (63, 50)}
WEBP_QUALITY = 82


def widths_for(dims_w: int) -> list[int]:
    """The export widths for a shot, smallest first. Same rule build.py uses for srcset."""
    return sorted({w for w in (dims_w, 800, 1600) if w <= dims_w})


def compose(cycle: str, frames: str) -> Image.Image:
    """One horizontal strip from frames of a single photo-mode day-cycle sweep."""
    nums = [int(f) for f in frames.split(",")]
    images = [Image.open(FRAMES / cycle / f"frame_{n:03d}.png").convert("RGB") for n in nums]
    w, h = images[0].size
    strip = Image.new("RGB", (w * len(images), h))
    for i, im in enumerate(images):
        if im.size != (w, h):
            raise SystemExit(f"frame {i} is {im.size}, expected {(w, h)}")
        strip.paste(im, (i * w, 0))
    return strip


def fit_to(im: Image.Image, dims: tuple[int, int], fit: str) -> Image.Image:
    target = dims[0] / dims[1]
    w, h = im.size
    if fit in RATIOS:
        tw, th = RATIOS[fit]
        if abs(w / h - tw / th) > 1e-3:  # centre-crop to the target ratio
            if w / h > target:
                nw = int(h * target)
                im = im.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
            else:
                nh = int(w / target)
                im = im.crop((0, (h - nh) // 2, w, (h - nh) // 2 + nh))
    return im.resize(dims, Image.Resampling.LANCZOS)


def main() -> None:
    check = "--check" in sys.argv
    rows, roots = catalog.load_shots(DATA / "shots.txt")
    OUT.mkdir(parents=True, exist_ok=True)
    expected, problems, written, total = set(), [], 0, 0

    for row in rows:
        wid = row["id"]
        dw, dh = (int(v) for v in row["dims"].split("x"))
        dims = (dw, dh)
        if row["status"] == "use":  # a held row's old webp is an orphan too (README: hold = not exported)
            for w in widths_for(dims[0]):
                expected.add(f"{wid}-{w}.webp")
        if check and not row["source"].startswith("composite:"):
            p = catalog.source_path(row, roots)
            if not p.exists():
                problems.append(f"{wid}: master missing — {p}")
                print(f"  {wid:<22} {row['status']:<5} master MISSING")
                continue
            when = datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
            print(f"  {wid:<22} {row['status']:<5} master {when}")
            continue
        if row["status"] != "use":
            continue
        src = row["source"]
        if src.startswith("composite:"):
            _, cycle, frames = src.split(":", 2)
            missing = [f"frame_{int(n):03d}.png" for n in frames.split(",")
                       if not (FRAMES / cycle / f"frame_{int(n):03d}.png").exists()]
            if missing:
                problems.append(f"{wid}: composite frames missing: {', '.join(missing)}")
                continue
            im = compose(cycle, frames)
        else:
            path = catalog.source_path(row, roots)
            if not path.exists():
                problems.append(f"{wid}: master missing — {path}")
                continue
            im = Image.open(path).convert("RGB")
        im = fit_to(im, dims, row["fit"])
        if check:
            print(f"  {wid:<22} {row['status']:<5} master composite")
            continue
        for w in widths_for(dims[0]):
            out = OUT / f"{wid}-{w}.webp"
            h = round(dims[1] * w / dims[0])
            small = im if w == dims[0] else im.resize((w, h), Image.Resampling.LANCZOS)
            small.save(out, "WEBP", quality=WEBP_QUALITY, method=6)
            written += 1
            total += out.stat().st_size
        print(f"  {wid:<20} {dims[0]}x{dims[1]:<5} {row['fit']:<6} "
              f"{', '.join(str(w) for w in widths_for(dims[0]))}")

    pruned = 0
    for f in sorted(OUT.glob("*.webp")):
        if f.name not in expected:
            if not check:
                f.unlink()
            pruned += 1

    held = [r for r in rows if r["status"] == "hold"]
    print(f"{len([r for r in rows if r['status'] == 'use'])} in use · {len(held)} held · "
          f"{written} files {'checked' if check else 'written'} · {total / 1024:.0f} KB · "
          f"{pruned} orphan webp {'found' if check else 'removed'}")
    if problems:
        print("\nPROBLEMS", file=sys.stderr)
        for p in problems:
            print(f"  {p}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()