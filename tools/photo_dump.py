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
    python3 tools/photo_dump.py morning              # cron entry (07:30): sheet for YESTERDAY, or nothing
    python3 tools/photo_dump.py devshot SRC "note"   # keep a coding-session screenshot for the sheet
    python3 tools/photo_dump.py draft DAY 1 2026-12-13:3 --id ID --alt "..." --alt "..." [--text T] [--at "YYYY-MM-DD HH:MM"]
                                                     # Bluesky draft from the picked numbers (-> studio_post.py)

The loop (revised by the user 2026-12-15, because they are never awake at 22:00): a cron job runs
`morning` at 07:30 PT and delivers YESTERDAY's sheet to the Hermes inbox: in-game F12 photos AND
devshots (coding-session screenshots kept with `devshot`), numbered, with the day tagged DEV or SCENIC
and a drafted caption. The user's reply with numbers is the OK for those images AND that caption.
The agent then, per reply: `pick` (site, photos only) -> look at each full frame -> `alt` ->
`publish`, and for Bluesky `draft` (alt per picked frame) -> studio_post.py `show` -> `approve` (the
reply is the approval) -> the 15-min cron posts it at the slot (08:30 PT, or +15 min if later).

A "dump day" is a calendar day; photos before 04:00 count to the previous day (night owl rule), so
the morning sheet never splits a late session.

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
NIGHT_END = 4            # photos before 04:00 belong to the previous day
DEVSHOTS = Path(os.environ.get("CATASTROPHE_DEVSHOTS", Path.home() / "Documents/Catastrophe/devshots"))
REPOS = [Path.home() / "Documents/GodotProjects/GodotParkourStarter", ROOT]
SLOT = (8, 30)           # default Bluesky slot, PT: Europe evening (17:30 Paris) + US morning
TAGS = "#godot #gamedev"
WIDTHS = (1600, 800)
OWNED = ("data/devlog/photos.txt", "data/devlog/photos/", "data/devlog/photo-index/",
         "assets/devlog/photos/", "public/")
STAMP = re.compile(r"^(\d{4}-\d\d-\d\d)_(\d\d)-(\d\d)-(\d\d)_(.+)$")
HEADER = """\
# Daily photo dump: one row per published in-game photo, rendered by {{devlog:photos}}.
# Written by tools/photo_dump.py (pick / alt / unpick) — edit through the tool, not by hand.
#   day | n | stem | zone | hour | alt
#   day = dump day (calendar day, 04:00 -> 04:00), n = the number on that day's sheet,
#   zone/hour from the photo's sidecar (hour = in-game clock), alt written from looking at the frame.
"""
COLS = ["day", "n", "stem", "zone", "hour", "alt"]


# ---- photos on disk ----------------------------------------------------------------------------
def dump_day(stem: str) -> str | None:
    m = STAMP.match(stem)
    if not m:
        return None
    d = dt.date.fromisoformat(m.group(1))
    return (d - dt.timedelta(days=1) if int(m.group(2)) < NIGHT_END else d).isoformat()


def photos_for(day: str) -> list[str]:
    """In-game photos (plain stems) then devshots ('dev:<stem>'), each sorted by time."""
    ph = sorted(p.stem for p in PHOTOS.glob("*.png") if dump_day(p.stem) == day)
    dv = sorted("dev:" + p.stem for p in DEVSHOTS.glob("*.png") if dump_day(p.stem) == day)
    return ph + dv


def is_dev(stem: str) -> bool:
    return stem.startswith("dev:")


def img_path(stem: str) -> Path:
    return DEVSHOTS / f"{stem[4:]}.png" if is_dev(stem) else PHOTOS / f"{stem}.png"


def dev_note(stem: str) -> str:
    p = DEVSHOTS / f"{stem[4:]}.txt"
    return p.read_text(encoding="utf-8").strip() if p.exists() else ""


def commits_on(day: str) -> int:
    d0 = dt.date.fromisoformat(day)
    since, until = f"{day} {NIGHT_END:02d}:00", f"{d0 + dt.timedelta(days=1)} {NIGHT_END:02d}:00"
    n = 0
    for repo in REPOS:
        out = subprocess.run(["git", "log", "--since", since, "--until", until, "--oneline"],
                             cwd=repo, capture_output=True, text=True).stdout
        n += len(out.splitlines())
    return n


def day_kind(day: str) -> tuple[str, str]:
    c = commits_on(day)
    dev = sum(is_dev(s) for s in photos_for(day))
    return ("DEV" if c >= 3 or dev else "SCENIC"), f"{c} commits, {dev} devshot(s)"


def sidecar(stem: str) -> dict:
    p = PHOTOS / f"{stem}.json"
    return json.loads(p.read_text()) if p.exists() and not is_dev(stem) else {}


def zone_of(stem: str) -> str:
    if is_dev(stem):
        return ""
    z = STAMP.match(stem).group(5)
    return "" if z == "photo" else z


def stamp_of(stem: str):
    return STAMP.match(stem[4:] if is_dev(stem) else stem)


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
        src = img_path(stem)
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
        m = stamp_of(stem)
        label = (f"{m.group(2)}:{m.group(3)}  DEV  {m.group(5).replace('-', ' ')}" if is_dev(stem)
                 else f"{m.group(2)}:{m.group(3)}  {zone}  {clock(sc.get('hour'))}")
        if n in published:
            label += "  [posted]"
        d.text((x, y + th + 10), label, fill=(22, 24, 31), font=small)
        lines.append(f"{n:>3}  {stem}  " + (f"note: {dev_note(stem) or '(none)'}" if is_dev(stem) else
                     f"zone={zone}  in-game={clock(sc.get('hour')) or '-'}")
                     + ("  [posted]" if n in published else ""))
    SHEETS.mkdir(parents=True, exist_ok=True)
    out = SHEETS / f"{day}-sheet.jpg"
    sheet.save(out, "JPEG", quality=85)
    kind, why = day_kind(day)
    print(f"{day} is a {kind} day ({why}); {len(idx)} frame(s). Reply with the numbers to post "
          f"(e.g. `{day}: 1 3 5`), or `none`. A reply approves those images AND the caption below; "
          f"Bluesky posts at {SLOT[0]}:{SLOT[1]:02d} PT, up to 4 images per post.")
    print("\n".join(lines))
    print("Caption if you pick all photos / all devshots (the picked subset is rebuilt from your numbers):")
    for label, nums in (("photos", [n for n, s in idx.items() if not is_dev(s)]),
                        ("devshots", [n for n, s in idx.items() if is_dev(s)])):
        if nums:
            print(f"  [{label}] " + caption(day, [idx[n] for n in nums]).replace("\n", " / "))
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
        if is_dev(stem):
            print(f"#{n} is a devshot: Bluesky only, not staged for the site")
            continue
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


# ---- devshots + Bluesky drafts ------------------------------------------------------------------
def cmd_devshot(src: str, note: str) -> int:
    """Keep ONE coding-session screenshot for tomorrow's sheet. The note is the caption sentence."""
    from PIL import Image
    note = " ".join(note.split())
    if len(note) < 15 or len(note) > 200:
        raise SystemExit("note: one plain sentence (15-200 chars) saying what the frame shows or what got done")
    if re.search(r"\b(we|our|ours)\b|!", note, re.I):
        raise SystemExit("note: no 'we/our' and no '!' (studio voice, brand-kit §2)")
    sp = Path(src).expanduser()
    if not sp.exists():
        raise SystemExit(f"{sp} does not exist")
    now = dt.datetime.now()
    slug = re.sub(r"[^a-z0-9]+", "-", note.lower())[:30].strip("-")
    DEVSHOTS.mkdir(parents=True, exist_ok=True)
    stem = f"{now:%Y-%m-%d_%H-%M-%S}_{slug}"
    Image.open(sp).convert("RGB").save(DEVSHOTS / f"{stem}.png")
    (DEVSHOTS / f"{stem}.txt").write_text(note + "\n", encoding="utf-8")
    print(f"kept {DEVSHOTS / (stem + '.png')}\n  note: {note}\n  (look at the frame: no keys, mail, tokens, private paths)")
    return 0


def caption(day: str, stems: list[str]) -> str:
    """Mechanical caption for a pick: devshot notes, or place + in-game time. No links, no hype."""
    notes = [dev_note(s) for s in stems if is_dev(s) and dev_note(s)]
    photos = [s for s in stems if not is_dev(s)]
    parts = []
    if notes:
        parts.append(" ".join(dict.fromkeys(n.rstrip(".") + "." for n in notes)))
    if photos:
        zones = list(dict.fromkeys(zone_of(s).replace("-", " ").title() for s in photos if zone_of(s) not in ("", "tutorial")))
        c = clock(sidecar(photos[0]).get("hour")) if len(photos) == 1 else ""
        line = ", ".join(zones) if zones else "San Francisco"
        parts.append(line + (f", {c} in-game." if c else "."))
    tags = TAGS + (" #ScreenshotSaturday" if dt.date.fromisoformat(day).weekday() == 5 and photos else "")
    return " ".join(parts) + "\n\n" + tags


def export_jpeg(stem: str, out: Path) -> None:
    from PIL import Image
    im = Image.open(img_path(stem)).convert("RGB")
    if im.width > 1920:
        im = im.resize((1920, round(im.height * 1920 / im.width)), Image.LANCZOS)
    for q in (88, 80, 72, 64):
        im.save(out, "JPEG", quality=q)
        if out.stat().st_size <= 950_000:
            return
    raise SystemExit(f"{out} stays over the 1 MB Bluesky cap")


def slot(now: dt.datetime | None = None) -> str:
    """Today's slot if it is still ahead (else now+15 min before noon), otherwise tomorrow's slot."""
    now = now or dt.datetime.now()
    today = now.replace(hour=SLOT[0], minute=SLOT[1], second=0, microsecond=0)
    if now < today - dt.timedelta(minutes=15):
        at = today
    elif now.hour < 12:
        at = (now + dt.timedelta(minutes=20)).replace(second=0, microsecond=0)
    else:
        at = today + dt.timedelta(days=1)
    return f"{at:%Y-%m-%d %H:%M}"


def cmd_draft(day: str, refs: list[str], alts: list[str], text: str | None, at: str | None, pid: str | None = None) -> int:
    """refs are numbers on DAY, or DAY:n to borrow a frame from another day's sheet."""
    picks = []
    for r in refs:
        d, _, n = r.rpartition(":")
        d = d or day
        idx = index_for(d)
        if int(n) not in idx:
            raise SystemExit(f"{d} has no number {n}")
        picks.append((d, int(n), idx[int(n)]))
    if not 1 <= len(picks) <= 4:
        raise SystemExit("a Bluesky post holds 1-4 images: split the picks into two drafts")
    if len(alts) != len(picks) or any(len(a.split()) < 4 for a in alts):
        raise SystemExit("one --alt per picked frame, in order, each written from looking at the full frame")
    stems = [st for _, _, st in picks]
    media = ROOT.parent / "posts" / "media"
    media.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, str(Path.home() / ".hermes/scripts/studio_post.py"), "new",
           "--id", pid or f"photos-{day}", "--text", text or caption(day, stems), "--at", at or slot()]
    for (d, n, stem), alt in zip(picks, alts):
        out = media / f"{d}-{n}.jpg"
        export_jpeg(stem, out)
        cmd += ["--image", str(out), "--alt", alt]
    return subprocess.run(cmd).returncode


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
    if cmd == "morning":
        return cmd_sheet((today - dt.timedelta(days=1)).isoformat(), quiet_if_empty=True)
    if cmd == "devshot":
        return cmd_devshot(rest[0], " ".join(rest[1:]))
    if cmd == "draft":
        import argparse
        ap = argparse.ArgumentParser(prog="photo_dump.py draft")
        ap.add_argument("day"); ap.add_argument("nums", nargs="+"); ap.add_argument("--id")
        ap.add_argument("--alt", action="append", default=[]); ap.add_argument("--text"); ap.add_argument("--at")
        a = ap.parse_args(rest)
        return cmd_draft(a.day, a.nums, a.alt, a.text, a.at, a.id)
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
