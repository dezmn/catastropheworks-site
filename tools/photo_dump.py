#!/usr/bin/env python3
"""The devlog's daily photo dump: in-game F12 photos -> a numbered sheet -> the user's picks -> live.

ONE job: move the photos the user picked from tonight's sheet onto the devlog page
(pages/devlog.html, section "Daily photo dump", rendered by {{devlog:photos}} in build.py).

    python3 tools/photo_dump.py sheet [DAY]          # numbered contact sheet of DAY's photos (default: today)
    python3 tools/photo_dump.py pick DAY 1 3 5       # stage those numbers (masters + rows, alt = TODO)
    python3 tools/photo_dump.py unpick DAY 3         # drop a staged/published number again
    python3 tools/photo_dump.py alt DAY 3 "text"     # alt text for #3, written from LOOKING at the frame
    python3 tools/photo_dump.py status [DAY]         # what is staged, what still needs alt text
    python3 tools/photo_dump.py publish DAY          # export WebPs, build.py, commit, push main (= deploy)
    python3 tools/photo_dump.py nightly              # cron entry: sheet for today, or nothing if no photos

The loop (agreed with the user 2026-12-10): a cron job runs `nightly` at 22:00 PT and delivers the
sheet to the Hermes inbox. The user replies with numbers; that reply IS the OK to publish them. The
agent then runs pick -> alt (per photo, after opening the full frame) -> publish.

A "dump day" runs from 22:00 the day before to 22:00 on DAY (CUTOFF_HOUR), so a photo taken after the
nightly sheet rolls into the next night's dump instead of being skipped.

Footguns:
- Numbers are stable per day: data/devlog/photo-index/<DAY>.json records number -> photo stem the
  first time a sheet is drawn, and later photos get new numbers at the end. Never renumber by hand.
- Alt text is written from a fresh look at the full-size frame (vision), never from the sheet thumb
  or the zone name. `publish` refuses while any row's alt is TODO.
- `publish` pushes main, which deploys the site. It refuses when the tree has changes outside the
  photo-dump paths or when local main is ahead of origin, so it can never ship someone's unreviewed
  work alongside the photos.
- Source photos are only the top level of the game's photo dir: retakes/ and wipes/ are re-shoots
  made by tools, not photos the user took.
- Masters in data/devlog/photos/ are 1920-wide JPEG q90 copies (the PNGs are 2-3 MB each and the
  repo is the deploy). WebPs are 1600 + 800 wide, never upscaled.
"""
import datetime as dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PHOTOS = Path(os.environ.get("CATASTROPHE_PHOTOS", Path.home() / ".local/share/Catastrophe/photos"))
DATA = ROOT / "data" / "devlog"
ROWS = DATA / "photos.txt"
MASTERS = DATA / "photos"
INDEX = DATA / "photo-index"
WEBP = ROOT / "assets" / "devlog" / "photos"
SHEETS = ROOT.parent / "previews" / "photo-dump"
FONT = ROOT / "assets" / "fonts" / "SpaceMono-Bold.ttf"
CUTOFF_HOUR = 22
WIDTHS = (1600, 800)
OWNED = ("data/devlog/photos.txt", "data/devlog/photos/", "data/devlog/photo-index/",
         "assets/devlog/photos/", "public/")
STAMP = re.compile(r"^(\d{4}-\d\d-\d\d)_(\d\d)-(\d\d)-(\d\d)_(.+)$")
HEADER = """\
# Daily photo dump: one row per published in-game photo, rendered by {{devlog:photos}}.
# Written by tools/photo_dump.py (pick / alt / unpick) — edit through the tool, not by hand.
#   day | n | stem | zone | hour | alt
#   day = dump day (22:00 the day before -> 22:00), n = the number on that day's sheet,
#   zone/hour from the photo's sidecar (hour = in-game clock), alt written from looking at the frame.
"""
COLS = ["day", "n", "stem", "zone", "hour", "alt"]


# ---- photos on disk ----------------------------------------------------------------------------
def dump_day(stem: str) -> str | None:
    m = STAMP.match(stem)
    if not m:
        return None
    d = dt.date.fromisoformat(m.group(1))
    return (d + dt.timedelta(days=1) if int(m.group(2)) >= CUTOFF_HOUR else d).isoformat()


def photos_for(day: str) -> list[str]:
    return sorted(p.stem for p in PHOTOS.glob("*.png") if dump_day(p.stem) == day)


def sidecar(stem: str) -> dict:
    p = PHOTOS / f"{stem}.json"
    return json.loads(p.read_text()) if p.exists() else {}


def zone_of(stem: str) -> str:
    z = STAMP.match(stem).group(5)
    return "" if z == "photo" else z


def clock(hour) -> str:
    if hour in ("", None):
        return ""
    h = float(hour) % 24
    hh, mm = int(h), int(round((h - int(h)) * 60)) % 60
    return f"{(hh % 12) or 12}:{mm:02d} {'am' if hh < 12 else 'pm'}"


def index_for(day: str) -> dict[int, str]:
    """number -> stem, stable: existing numbers are kept, new photos are appended."""
    INDEX.mkdir(parents=True, exist_ok=True)
    path = INDEX / f"{day}.json"
    idx = {int(k): v for k, v in json.loads(path.read_text()).items()} if path.exists() else {}
    known = set(idx.values())
    for stem in photos_for(day):
        if stem not in known:
            idx[max(idx, default=0) + 1] = stem
    path.write_text(json.dumps({str(k): v for k, v in sorted(idx.items())}, indent=1) + "\n")
    return idx


# ---- rows --------------------------------------------------------------------------------------
def load_rows() -> list[dict]:
    if not ROWS.exists():
        return []
    out = []
    for line in ROWS.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        cells = [c.strip() for c in line.split("|")]
        out.append(dict(zip(COLS, cells + [""] * (len(COLS) - len(cells)))))
    return out


def save_rows(rows: list[dict]) -> None:
    rows.sort(key=lambda r: (r["day"], int(r["n"])))
    body = "\n".join(" | ".join(r[c].replace("|", "/") for c in COLS) for r in rows)
    ROWS.write_text(HEADER + body + ("\n" if body else ""), encoding="utf-8")


# ---- commands ----------------------------------------------------------------------------------
def cmd_sheet(day: str, quiet_if_empty=False) -> int:
    from PIL import Image, ImageDraw, ImageFont
    idx = index_for(day)
    if not idx:
        if not quiet_if_empty:
            print(f"no photos for dump day {day} in {PHOTOS}")
        return 0
    published = {int(r["n"]) for r in load_rows() if r["day"] == day}
    tw, th, cols, pad, band = 560, 315, 3, 14, 44
    rows_n = (len(idx) + cols - 1) // cols
    W = cols * tw + (cols + 1) * pad
    H = 64 + rows_n * (th + band + pad) + pad
    sheet = Image.new("RGB", (W, H), (236, 230, 216))
    d = ImageDraw.Draw(sheet)
    big, small = ImageFont.truetype(str(FONT), 30), ImageFont.truetype(str(FONT), 17)
    d.text((pad, 16), f"Photo dump {day} - reply with the numbers to post", fill=(22, 24, 31), font=small)
    lines = []
    for i, (n, stem) in enumerate(sorted(idx.items())):
        x = pad + (i % cols) * (tw + pad)
        y = 64 + (i // cols) * (th + band + pad)
        src = PHOTOS / f"{stem}.png"
        if src.exists():
            im = Image.open(src).convert("RGB")
            im.thumbnail((tw, th))
            sheet.paste(im, (x + (tw - im.width) // 2, y + (th - im.height) // 2))
        else:
            d.rectangle([x, y, x + tw, y + th], outline=(150, 40, 40), width=3)
        d.rectangle([x, y, x + 58, y + 46], fill=(22, 24, 31))
        d.text((x + 10, y + 4), f"{n}", fill=(236, 230, 216), font=big)
        sc = sidecar(stem)
        zone = zone_of(stem).replace("-", " ") or "-"
        label = f"{STAMP.match(stem).group(2)}:{STAMP.match(stem).group(3)}  {zone}  {clock(sc.get('hour'))}"
        if n in published:
            label += "  [posted]"
        d.text((x, y + th + 10), label, fill=(22, 24, 31), font=small)
        lines.append(f"{n:>3}  {stem}  zone={zone}  in-game={clock(sc.get('hour')) or '-'}"
                     f"{'  [posted]' if n in published else ''}")
    SHEETS.mkdir(parents=True, exist_ok=True)
    out = SHEETS / f"{day}-sheet.jpg"
    sheet.save(out, "JPEG", quality=85)
    print(f"Photo dump for {day}: {len(idx)} photo(s). Reply with the numbers to post "
          f"(e.g. `photo dump {day}: 1 3 5`), or `none`.")
    print("\n".join(lines))
    print(f"MEDIA:{out}")
    return 0


def cmd_pick(day: str, nums: list[int]) -> int:
    from PIL import Image
    idx = index_for(day)
    rows = load_rows()
    have = {(r["day"], int(r["n"])) for r in rows}
    bad = [n for n in nums if n not in idx]
    if bad:
        raise SystemExit(f"{day} has no photo number(s) {bad}; sheet numbers are 1..{max(idx, default=0)}")
    (MASTERS / day).mkdir(parents=True, exist_ok=True)
    for n in nums:
        stem = idx[n]
        if (day, n) in have:
            print(f"#{n} already staged")
            continue
        im = Image.open(PHOTOS / f"{stem}.png").convert("RGB")
        if im.width > 1920:
            im = im.resize((1920, round(im.height * 1920 / im.width)), Image.LANCZOS)
        im.save(MASTERS / day / f"{stem}.jpg", "JPEG", quality=90)
        sc = sidecar(stem)
        hour = f"{float(sc['hour']):.2f}" if sc.get("hour") not in (None, "") else ""
        rows.append({"day": day, "n": str(n), "stem": stem, "zone": zone_of(stem), "hour": hour, "alt": "TODO"})
        print(f"#{n} staged  {stem}  master {(MASTERS / day / (stem + '.jpg')).relative_to(ROOT)}")
    save_rows(rows)
    return cmd_status(day)


def cmd_unpick(day: str, nums: list[int]) -> int:
    rows = load_rows()
    keep = [r for r in rows if not (r["day"] == day and int(r["n"]) in nums)]
    for r in rows:
        if r not in keep:
            (MASTERS / day / f"{r['stem']}.jpg").unlink(missing_ok=True)
            for w in WIDTHS:
                (WEBP / f"{r['stem']}-{w}.webp").unlink(missing_ok=True)
            print(f"#{r['n']} removed")
    if (MASTERS / day).is_dir() and not any((MASTERS / day).iterdir()):
        (MASTERS / day).rmdir()
    save_rows(keep)
    return 0


def cmd_alt(day: str, n: int, text: str) -> int:
    rows = load_rows()
    hit = [r for r in rows if r["day"] == day and int(r["n"]) == n]
    if not hit:
        raise SystemExit(f"#{n} on {day} is not staged; pick it first")
    text = " ".join(text.split())
    if len(text) < 20 or "|" in text:
        raise SystemExit("alt text: one sentence describing what the frame shows (no '|')")
    hit[0]["alt"] = text
    save_rows(rows)
    print(f"#{n} alt set: {text}")
    return 0


def cmd_status(day: str | None) -> int:
    rows = [r for r in load_rows() if day is None or r["day"] == day]
    for r in rows:
        print(f"{r['day']} #{r['n']:>2}  {r['stem']}  alt: {r['alt']}")
        if r["alt"] == "TODO":
            print(f"      full frame to look at: {MASTERS / r['day'] / (r['stem'] + '.jpg')}")
    todo = sum(r["alt"] == "TODO" for r in rows)
    print(f"{len(rows)} row(s), {todo} still need alt text")
    return 0


def export() -> int:
    from PIL import Image
    WEBP.mkdir(parents=True, exist_ok=True)
    rows, done, keep = load_rows(), 0, set()
    for r in rows:
        src = MASTERS / r["day"] / f"{r['stem']}.jpg"
        if not src.exists():
            raise SystemExit(f"photos.txt names {r['stem']}, but {src} does not exist")
        for w in WIDTHS:
            dst = WEBP / f"{r['stem']}-{w}.webp"
            keep.add(dst.name)
            if dst.exists() and dst.stat().st_mtime >= src.stat().st_mtime:
                continue
            im = Image.open(src).convert("RGB")
            if im.width > w:
                im = im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)
            im.save(dst, "webp", quality=82, method=6)
            done += 1
    for p in WEBP.glob("*.webp"):
        if p.name not in keep:
            p.unlink()
    print(f"{len(rows)} photo(s), {done} WebP(s) written -> {WEBP.relative_to(ROOT)}")
    return 0


def git(*args, check=True) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=check, capture_output=True, text=True).stdout


def cmd_publish(day: str, push=True) -> int:
    rows = [r for r in load_rows() if r["day"] == day]
    if not rows:
        raise SystemExit(f"nothing staged for {day}")
    todo = [r["n"] for r in rows if r["alt"] == "TODO"]
    if todo:
        raise SystemExit(f"alt text still TODO for #{', #'.join(todo)} — look at each frame, then `alt`")
    git("fetch", "-q", "origin")
    if git("rev-list", "--count", "origin/main..main").strip() != "0":
        raise SystemExit("local main is ahead of origin: unreviewed commits would ship with the photos")
    foreign = [l for l in git("status", "--porcelain").splitlines()
               if not l[3:].strip('"').startswith(OWNED)]
    if foreign:
        raise SystemExit("tree has changes outside the photo dump — commit or stash them first:\n"
                         + "\n".join(foreign))
    export()
    subprocess.run([sys.executable, "build.py"], cwd=ROOT, check=True)
    foreign = [l for l in git("status", "--porcelain").splitlines()
               if not l[3:].strip('"').startswith(OWNED)]
    if foreign:
        raise SystemExit("the build changed files outside the photo dump:\n" + "\n".join(foreign))
    git("add", "--", *OWNED)
    git("commit", "-q", "-m", f"Photo dump {day}: {len(rows)} photo(s)")
    print(git("log", "--oneline", "-1").strip())
    if push:
        git("push", "-q", "origin", "main")
        print("pushed main -> Cloudflare Pages deploys in ~1 min: https://catastropheworks.com/devlog#photos")
    return 0


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    cmd, rest = argv[0], argv[1:]
    today = dt.date.today()
    if cmd == "nightly":
        # the cron fires AT the cutoff, so "now" already belongs to tomorrow's dump: use the date
        return cmd_sheet(today.isoformat(), quiet_if_empty=True)
    day = rest[0] if rest and re.fullmatch(r"\d{4}-\d\d-\d\d", rest[0]) else None
    args = rest[1:] if day else rest
    if cmd == "sheet":
        return cmd_sheet(day or today.isoformat())
    if cmd == "status":
        return cmd_status(day)
    if cmd == "export":
        return export()
    if not day:
        raise SystemExit(f"{cmd} needs a DAY (YYYY-MM-DD)")
    if cmd == "pick":
        return cmd_pick(day, [int(a) for a in args])
    if cmd == "unpick":
        return cmd_unpick(day, [int(a) for a in args])
    if cmd == "alt":
        return cmd_alt(day, int(args[0]), " ".join(args[1:]))
    if cmd == "export":
        return export()
    if cmd == "publish":
        return cmd_publish(day, push="--no-push" not in args)
    raise SystemExit(f"unknown command {cmd!r}")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
