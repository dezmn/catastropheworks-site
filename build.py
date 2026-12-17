#!/usr/bin/env python3
"""Build the Catastrophe Works site: pages/*.html + data/*.txt -> public/*.html.

ONE job: wrap each page fragment in the shared head, nav and footer, and expand the data tokens, so
every table, list, image and one-liner lives in site/data/ as plain text and the HTML holds only
structure. Nav and footer exist in exactly one place (this file).

    python3 tools/export_shots.py && python3 build.py     # full pass: images, then pages
    python3 build.py                                      # pages only (data/text edits)

The same data also writes the itch.io copy: itch-pages/<slug>.html (structure + tokens, like pages/)
-> itch-out/<slug>.html (the description to paste) and itch-out/fields.json (title + short text per
project, with the itch game id). So a sentence edited in data/ changes the site AND every itch page;
nothing in itch-out/ or on itch is edited by hand. First line of an itch page:
    <!-- {"id": 5540249, "slug": "catastrophe", "title": "{{str:game.title}}", "short": "{{str:game.tagline}}"} -->
(`id`/`short` are omitted for profile.html, which is the creator-page bio.)

Page fragment format — the first line is an HTML comment holding JSON:
    <!-- {"title": "Games", "desc": "{{str:meta.games}}", "nav": "games"} -->
`nav` is the key of the NAV item to mark aria-current (omit on pages outside the nav).
`title` and `desc` take tokens too.

Tokens (all resolved from site/data/):
    {{str:key}}        one line from strings.txt
    {{facts:name}}     the key/value table from facts/<name>.txt
    {{list:name}}      the bullet list from lists/<name>.txt
    {{table:name}}     the pipe table from tables/<name>.txt  (@header = a | b for a real thead)
    {{fig:shot-id}}    one figure from shots.txt, numbered Fig. N; add :lead for the main image
    {{gallery:set}}    every shown shot whose sets include <set>, in manifest order
    {{links:name}}     the link rows from links/<name>.txt (the footer's Socials list is the
                       same socials file, so the page and the footer cannot disagree)
    {{releases}}       the landing release list from releases.txt
    {{press-files}}    the logo sheet from press-files.txt (also copies the files into public/)
    {{devlog:facts}}   the dev timeline's numbers (computed from data/devlog/timeline.txt)
    {{devlog:timeline}} the dev timeline itself: weeks -> days -> entries, CSS-only filter/order.
                       Images come from assets/devlog/ (tools/export_devlog.py); a missing one stops.
    {{devlog:photos}}  the daily photo dump from data/devlog/photos.txt (tools/photo_dump.py);
                       a row with alt TODO or a missing WebP stops the build.

Text in data files is plain: [label](url), **bold** and `code` render; everything else is literal.
Footguns:
- Edit pages/ and data/, never public/ — public/ is wiped and rewritten on every build.
- A token that names a missing file or key stops the build; a shown image with no alt text stops
  tools/export_shots.py. Both errors name the file and line.
- `class="draft"` marks copy that is not approved yet. The build prints the count; a deploy with a
  non-zero count ships visible DRAFT labels. That is deliberate: nothing unapproved goes out.
- itch pages take text tokens only (str/facts/list/table/pre/links): images are uploaded on itch, so
  fig/gallery/releases/press-files stop the build there. Relative links (games.html) are rewritten to
  SITE_URL, which 404s until the site is deployed. `{{facts:name!Key}}` drops the Key row (a status
  like "coming soon" that is true on the site but odd on the store page itself).
- itch short text is capped at ITCH_SHORT_MAX characters; a longer string stops the build.
- Cloudflare Pages serves public/ as-is (build command: none, output dir: public). Run this and
  commit public/ before pushing, or the live site lags the source.
"""
import json
import re
import shutil
import sys
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))

import catalog  # noqa: E402 — tools/ is on sys.path now

PAGES, OUT, DATA = ROOT / "pages", ROOT / "public", ROOT / "data"
ITCH_PAGES, ITCH_OUT = ROOT / "itch-pages", ROOT / "itch-out"
SITE_URL = "https://catastropheworks.com/"
ITCH_SHORT_MAX = 120
STATIC = ["assets", "favicon.png", "favicon.svg", "_headers"]
# Share card (og:image on every page). Composed in ../assets (spec assets/specs/og-card.json, picked
# 2026-12-09 from previews/og-card-r1) and copied in at build time, so the site never holds a second copy.
# PNG on purpose: link-card fetchers (Bluesky's included) want PNG/JPEG, not webp.
OG_IMAGE_SRC = ROOT.parent / "assets" / "out" / "og-card.png"
OG_IMAGE = "assets/og-card.png"
OG_IMAGE_ALT = ("The Catastrophe Works block-C mark and name in black on a pale paper field, above the line "
                "Games and Godot tools. Built by hand, tested in-engine.")

NAV = [("games", "Games", "games.html"),
       ("tools", "Tools", "tools.html"),
       ("devlog", "Devlog", "devlog.html")]

HEAD = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>@TITLE@</title>
<meta name="description" content="@DESC@">
<meta property="og:title" content="@TITLE@">
<meta property="og:description" content="@DESC@">
<meta property="og:site_name" content="Catastrophe Works">
<meta property="og:type" content="website">
<meta property="og:url" content="@URL@">
<meta property="og:image" content="@OGIMG@">
<meta property="og:image:type" content="image/png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="@OGALT@">
<meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#ece6d8">
<link rel="icon" href="favicon.svg" type="image/svg+xml">
<link rel="icon" href="favicon.png" sizes="32x32">
<link rel="preload" href="assets/fonts/TitilliumWeb-SemiBold.ttf" as="font" type="font/ttf" crossorigin>
<link rel="stylesheet" href="assets/style.css">
</head>
<body>
<header class="site-head">
  <div class="wrap">
    <a class="brand" href="index.html"><img src="assets/lockup-ink.svg" width="1339" height="260"
       alt="Catastrophe Works — home"></a>
    <nav class="nav" aria-label="Main">
@NAV@
    </nav>
  </div>
</header>
<main>
"""

FOOT = """</main>
<footer class="site-foot">
  <div class="wrap">
    <div class="foot-grid">
      <div>
        <img src="assets/lockup-ink.svg" width="1339" height="260" alt="">
        <p>{{str:studio.tagline}}</p>
        <p class="meta">{{str:studio.ai}}</p>
      </div>
      <div>
        <p class="label">Contact</p>
        <ul>
          <li><a href="mailto:hello@catastropheworks.com">hello@catastropheworks.com</a></li>
          <li><a href="mailto:support@catastropheworks.com">support@catastropheworks.com</a></li>
          <li><a href="mailto:press@catastropheworks.com">press@catastropheworks.com</a></li>
        </ul>
      </div>
      <div>
        <p class="label">Socials</p>
        {{links:socials}}
        <p class="meta"><a href="press.html">Press kit</a></p>
      </div>
    </div>
    <p class="meta fine">Support: support@catastropheworks.com — {{str:studio.replies}}
    &nbsp;·&nbsp; © Catastrophe Works</p>
  </div>
</footer>
</body>
</html>
"""

META_RE = re.compile(r"\A\s*<!--\s*(\{.*?\})\s*-->\s*", re.S)
TOKEN_RE = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")
CODE_RE = re.compile(r"`([^`]+)`")
BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")
LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")

LEAD_SIZES = "(max-width: 74rem) 100vw, 72rem"
GALLERY_SIZES = "(max-width: 600px) 100vw, (max-width: 900px) 50vw, 33vw"


# ---- text ------------------------------------------------------------------------------------
def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")


def md(s: str) -> str:
    """The three pieces of markup data files are allowed, applied to already-escaped text."""
    s = CODE_RE.sub(lambda m: f"<code>{m.group(1)}</code>", s)
    s = BOLD_RE.sub(lambda m: f"<b>{m.group(1)}</b>", s)
    return LINK_RE.sub(lambda m: f'<a href="{m.group(2)}">{m.group(1)}</a>', s)


def t(s: str) -> str:
    return md(esc(s))


# ---- data ------------------------------------------------------------------------------------
@lru_cache(maxsize=None)
def strings() -> dict:
    items, _ = catalog.load_kv(DATA / "strings.txt")
    return dict(items)


@lru_cache(maxsize=None)
def shots():
    return catalog.load_shots(DATA / "shots.txt")


@lru_cache(maxsize=None)
def shot_by_id(sid: str) -> dict:
    for row in shots()[0]:
        if row["id"] == sid:
            return row
    raise SystemExit(f"shots.txt: no row with id {sid!r}")


def widths_for(dims_w: int) -> list[int]:
    return sorted({w for w in (dims_w, 800, 1600) if w <= dims_w})


class Ctx:
    def __init__(self, page: str, mode: str = "site"):
        self.page = page
        self.mode = mode  # "site" (public/) or "itch" (itch-out/: text only, itch's HTML subset)
        self.figs = 0
        self.used = {"str": set(), "facts": set(), "list": set(), "table": set(), "pre": set(),
                     "shot": set(), "links": set()}

    def head(self, text: str) -> str:
        return text


# ---- renderers -------------------------------------------------------------------------------
def site_only(ctx: Ctx, what: str) -> None:
    if ctx.mode != "site":
        raise SystemExit(f"{ctx.page}: {what} is site-only — itch images are uploaded on itch, not pasted")


def figure(row: dict, ctx: Ctx, lead: bool = False, wide: bool = False) -> str:
    site_only(ctx, "{{fig}}")
    ctx.used["shot"].add(row["id"])
    if row["status"] != "use":
        raise SystemExit(f"{ctx.page}: figure {row['id']} is status=hold — flip it to use first")
    dw, dh = (int(v) for v in row["dims"].split("x"))
    widths = widths_for(dw)
    src, big = widths[0], widths[-1]
    srcset = ", ".join(f"assets/shots/{row['id']}-{w}.webp {w}w" for w in widths)
    cls = " ".join(c for c in (row["cls"], "wide" if wide else "") if c)
    cls_attr = f' class="{cls}"' if cls else ""
    sizes = LEAD_SIZES if (lead or row["cls"] == "strip") else GALLERY_SIZES
    prio = ' fetchpriority="high"' if lead else ' loading="lazy"'
    ctx.figs += 1
    cap = f' — {t(row["caption"])}' if row["caption"] else ""
    return (
        f'<figure{cls_attr}>\n'
        f'  <a href="assets/shots/{row["id"]}-{big}.webp">'
        f'<img src="assets/shots/{row["id"]}-{src}.webp" srcset="{srcset}" sizes="{sizes}"\n'
        f'       width="{src}" height="{round(dh * src / dw)}"{prio} alt="{esc(row["alt"])}"></a>\n'
        f'  <figcaption><b>Fig. {ctx.figs}</b>{cap}</figcaption>\n'
        f'</figure>')


def gallery(name: str, ctx: Ctx) -> str:
    site_only(ctx, "{{gallery}}")
    rows = [r for r in shots()[0] if r["status"] == "use" and name in r["sets"]]
    if not rows:
        raise SystemExit(f"{ctx.page}: no shown shots in set {name!r}")
    # Two half-width plates on top (span 3 of 6), then thirds: tidy for 5 or 8 frames, and for
    # any count of 3n the grid is plain thirds. Avoids a ragged last row.
    plain = [r for r in rows if r["cls"] != "strip"]
    wide_first = len(plain) % 3 == 2
    parts = [figure(r, ctx, wide=(wide_first and i < 2 and r["cls"] != "strip"))
             for i, r in enumerate(rows)]
    return '<div class="gallery">\n' + "\n".join(parts) + "\n</div>"


def facts(name: str, ctx: Ctx) -> str:
    name, *drop = name.split("!")
    ctx.used["facts"].add(name)
    items, meta = catalog.load_kv(DATA / "facts" / f"{name}.txt")
    items = [(k, v) for k, v in items if k not in drop]
    if ctx.mode == "itch":
        return "<ul>\n" + "\n".join(f"<li><strong>{esc(k)}:</strong> {t(v)}</li>" for k, v in items) + "\n</ul>"
    aria = f' aria-label="{esc(meta["aria"])}"' if meta.get("aria") else ""
    rows = "\n".join(f'  <div><dt>{esc(k)}</dt><dd>{t(v)}</dd></div>' for k, v in items)
    return f'<dl class="kv"{aria}>\n{rows}\n</dl>'


def bullet_list(name: str, ctx: Ctx) -> str:
    ctx.used["list"].add(name)
    items = catalog.load_list(DATA / "lists" / f"{name}.txt")
    tag = "ol" if name.endswith("-steps") else "ul"
    return f"<{tag}>\n" + "\n".join(f"  <li>{t(i)}</li>" for i in items) + f"\n</{tag}>"


def pre_block(name: str, ctx: Ctx) -> str:
    """A literal monospace block (exit codes, a pipeline). Lines starting ';;' are file comments."""
    ctx.used["pre"].add(name)
    path = DATA / "pre" / f"{name}.txt"
    lines = [l.rstrip() for l in path.read_text(encoding="utf-8").splitlines()
             if not l.startswith(";;")]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "<pre>" + "\n".join(esc(l) for l in lines) + "</pre>"


def table(name: str, ctx: Ctx) -> str:
    ctx.used["table"].add(name)
    header, rows = catalog.load_table(DATA / "tables" / f"{name}.txt")
    if header:
        head = "".join(f"<th>{t(c)}</th>" for c in header)
        body = "\n".join("  <tr>" + "".join(f"<td>{t(c)}</td>" for c in cells) + "</tr>"
                         for cells in rows)
        return (f'<table class="spec">\n  <thead><tr>{head}</tr></thead>\n' 
                f'  <tbody>\n{body}\n  </tbody>\n</table>')
    if ctx.mode == "itch":  # itch has no table styling: one short list per group
        out, group = [], None
        for cells in rows:
            grp, keys, action = (cells + ["", ""])[:3]
            if grp and grp != group:
                if group is not None:
                    out.append("</ul>")
                out += [f"<p><strong>{t(grp)}</strong></p>", "<ul>"]
                group = grp
            out.append(f"<li><strong>{t(keys)}</strong> — {t(action)}</li>")
        return "\n".join(out + ["</ul>"])
    out, group = ['<table class="keys">', "  <tbody>"], None
    for cells in rows:
        grp, keys, action = (cells + ["", ""])[:3]
        if grp and grp != group:
            out.append(f'    <tr class="grp"><th colspan="2">{t(grp)}</th></tr>')
            group = grp
        out.append(f'    <tr><th scope="row">{t(keys)}</th><td>{t(action)}</td></tr>')
    out += ["  </tbody>", "</table>"]
    return "\n".join(out)


def term_card(rid: str) -> str:
    lines = []
    for raw in (DATA / "term" / f"{rid}.txt").read_text(encoding="utf-8").splitlines():
        s = raw.rstrip()
        if not s or s.lstrip().startswith("#"):
            continue
        if s.startswith("~"):
            lines.append(f'<span class="dim">{esc(s[1:].lstrip())}</span>')
        elif s.startswith("!"):
            lines.append(f'<span class="ok">{esc(s[1:].lstrip())}</span>')
        else:
            lines.append(esc(s))
    return '<div class="term"><code>' + "\n".join(lines) + "</code></div>"


def releases(ctx: Ctx) -> str:
    site_only(ctx, "{{releases}}")
    out = ['<ol class="releases">']
    for r in catalog.load_releases(DATA / "releases.txt"):
        if r["cover"] == "term":
            thumb = term_card(r["id"])
        else:
            row = shot_by_id(r["cover"])
            ctx.used["shot"].add(row["id"])
            dw, dh = (int(v) for v in row["dims"].split("x"))
            widths = widths_for(dw)
            srcset = ", ".join(f"assets/shots/{row['id']}-{w}.webp {w}w" for w in widths)
            thumb = (f'<img src="assets/shots/{row["id"]}-{widths[0]}.webp" srcset="{srcset}"\n'
                     f'             sizes="(max-width: 900px) 40vw, 25vw" width="{dw}" '
                     f'height="{dh}" loading="lazy" alt="{esc(row["alt"])}">')
        more = (f'      <a class="more" href="{esc(r["more"])}">Read more</a>\n'
                if r["more"] else "")
        out.append(
            f'  <li class="release">\n'
            f'    <a class="thumb" href="{esc(r["link"])}">{thumb}</a>\n'
            f'    <div>\n'
            f'      <span class="status">{t(r["status"])}</span>\n'
            f'      <h3><a href="{esc(r["link"])}">{t(r["title"])}</a></h3>\n'
            f'      <p>{expand(r["blurb"], ctx) if "{{" in r["blurb"] else t(r["blurb"])}</p>\n'
            f'{more}'
            f'    </div>\n'
            f'    {facts(r["facts"], ctx)}\n'
            f'  </li>')
    out.append("</ol>")
    return "\n".join(out)


def links(name: str, ctx: Ctx) -> str:
    """One row per destination: the label is the link text, the note is the quiet second column."""
    ctx.used["links"].add(name)
    rows = catalog.load_links(DATA / "links" / f"{name}.txt")
    if ctx.mode == "itch":
        return "<ul>\n" + "\n".join(
            f'<li><a href="{esc(r["url"])}">{esc(r["label"])}</a>{" — " + t(r["note"]) if r["note"] else ""}</li>'
            for r in rows) + "\n</ul>"
    out = ['<ul class="links">']
    for r in rows:
        rel = ' rel="me"' if r["rel"].strip() == "me" else ""
        note = f'<span class="note">{t(r["note"])}</span>' if r["note"] else ""
        out.append(f'  <li><a href="{esc(r["url"])}"{rel}>{esc(r["label"])}</a>{note}</li>')
    out.append("</ul>")
    return "\n".join(out)


def press_files(ctx: Ctx) -> str:
    site_only(ctx, "{{press-files}}")
    out_dir = OUT / "assets" / "press"
    out_dir.mkdir(parents=True, exist_ok=True)
    items = catalog.load_press(DATA / "press-files.txt")
    li = []
    for r in items:
        src = (ROOT / r["source"]).resolve()
        if not src.exists():
            raise SystemExit(f"{ctx.page}: press-files.txt row {r['id']}: missing {src}")
        shutil.copy2(src, out_dir / src.name)
        href = f"assets/press/{src.name}"
        li.append(
            f'  <li>\n'
            f'    <a class="swatch" href="{href}" download>'
            f'<img src="{href}" alt="{esc(r["label"])}" loading="lazy"></a>\n'
            f'    <p class="label">{t(r["label"])}</p>\n'
            f'    <p class="meta">{esc(r["dims"])} · <a href="{href}" download>download</a></p>\n'
            f'    <p class="meta">{t(r["note"])}</p>\n'
            f'  </li>')
    return '<ul class="logo-grid">\n' + "\n".join(li) + "\n</ul>"


# ---- devlog: the dev timeline (data/devlog/timeline.txt) -------------------------------------
@lru_cache(maxsize=None)
def devlog_data():
    return catalog.load_devlog(DATA / "devlog" / "timeline.txt")


def _day(d: str):
    import datetime
    return datetime.date.fromisoformat(d)


def _md(d, year=False) -> str:
    return f"{d:%b} {d.day}" + (f", {d.year}" if year else "")


def devlog_facts(ctx: Ctx) -> str:
    """The summary table: counts are computed from the rows, so they cannot drift from them."""
    rows, meta = devlog_data()
    first, last = _day(rows[0]["date"]), _day(rows[-1]["date"])
    items = [("Entries", f"{len(rows)}"),
             ("Features & fixes", f"{sum(r['kind'] == 'task' for r in rows)}"),
             ("Design calls", f"{sum(r['kind'] == 'design' for r in rows)}"),
             ("Active days", f"{len({r['date'] for r in rows})}"),
             ("Images", f"{sum(bool(r['image']) for r in rows)}"),
             ("Span", f"{_md(first)} – {_md(last, year=True)}")]
    body = "\n".join(f"  <div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in items)
    return f'<dl class="kv" aria-label="Dev timeline in numbers">\n{body}\n</dl>'


def devlog_timeline(ctx: Ctx) -> str:
    """Newest weeks first. Native disclosures remain usable without the search script."""
    rows, _ = devlog_data()
    import datetime
    tags = sorted({r["tag"] for r in rows})
    weeks: dict = {}
    for r in rows:
        d = _day(r["date"])
        wk = d - datetime.timedelta(days=d.weekday())
        weeks.setdefault(wk, {}).setdefault(d, []).append(r)

    out = ['<div class="filters"><input type="search" id="searchBox" aria-label="Search entries" placeholder="Search notes, e.g. wall-run">',
           '<select id="topic" aria-label="Topic"><option value="">All topics</option>']
    out.extend(f'<option>{esc(tag)}</option>' for tag in tags)
    out.append('</select><button id="clearBtn">Reset</button></div><p id="result" role="status"></p>')
    for i, wk in enumerate(sorted(weeks, reverse=True)):
        days = weeks[wk]
        count = sum(map(len, days.values()))
        opened = ' open' if i == 0 else ''
        out.append(f'<details class="set" id="week-{wk}"{opened}><summary>Week {len(weeks)-i:02d} — {_md(wk)} · <span>{count} entries</span></summary>')
        for d in sorted(days, reverse=True):
            out.append(f'<div id="day-{d}">')
            for row in days[d]:
                tag = esc(row['tag'])
                title = t(row['title'])
                prefix = 'git · ' if row['kind'] == 'commit' else ''
                image = ''
                if row['image']:
                    path = Path('assets/devlog') / catalog.devlog_webp(row)
                    if not (ROOT / path).exists():
                        raise SystemExit(f'Missing {path}: run tools/export_devlog.py')
                    ctx.figs += 1
                    label = esc(row['title'])
                    image = (f'<a class="zoom" href="{path}"><img loading="lazy" src="{path}" '
                             f'data-caption="{label}" alt="Work-in-progress capture: {label}"></a>')
                out.append(f'<div class="entry" data-tag="{tag}"><small>{_md(d)} · {tag}</small>'
                           f'<div><h3>{prefix}{title}</h3><p>{t(row["summary"])}</p></div>{image}</div>')
            out.append('</div>')
        out.append('</details>')
    return "\n".join(out)


def _webp_size(path: Path) -> tuple[int, int]:
    """Width/height from a WebP header (VP8 / VP8L / VP8X), so build.py stays stdlib."""
    b = path.read_bytes()[:40]
    fourcc = b[12:16]
    if fourcc == b"VP8 ":
        return int.from_bytes(b[26:28], "little") & 0x3FFF, int.from_bytes(b[28:30], "little") & 0x3FFF
    if fourcc == b"VP8L":
        v = int.from_bytes(b[21:25], "little")
        return (v & 0x3FFF) + 1, ((v >> 14) & 0x3FFF) + 1
    if fourcc == b"VP8X":
        return int.from_bytes(b[24:27], "little") + 1, int.from_bytes(b[27:30], "little") + 1
    raise SystemExit(f"{path}: not a WebP")


def devlog_photos(ctx: Ctx) -> str:
    """The daily photo dump (data/devlog/photos.txt, written by tools/photo_dump.py): days newest
    first, each a grid of the in-game photos the user picked from that night's sheet."""
    path = DATA / "devlog" / "photos.txt"
    if not path.exists():
        return '<p id="photos">No photos yet.</p></section>'
    rows = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        c = [x.strip() for x in line.split("|")]
        r = dict(zip(["day", "n", "stem", "zone", "hour", "alt"], c + [""] * (6 - len(c))))
        if not r["alt"] or r["alt"] == "TODO":
            raise SystemExit(f"devlog/photos.txt:{n}: {r['stem']} has no alt text — "
                             f"tools/photo_dump.py alt {r['day']} {r['n']} \"...\"")
        rows.append(r)
    if not rows:
        return '<p id="photos">No photos yet.</p></section>'
    days: dict = {}
    for r in rows:
        days.setdefault(r["day"], []).append(r)
    out = []
    for day in sorted(days, reverse=True):
        d = _day(day)
        figs = []
        for r in sorted(days[day], key=lambda r: int(r["n"])):
            small, big = (ROOT / "assets" / "devlog" / "photos" / f"{r['stem']}-{w}.webp" for w in (800, 1600))
            for p in (small, big):
                if not p.exists():
                    raise SystemExit(f"devlog/photos.txt: no {p.relative_to(ROOT)} — run tools/photo_dump.py export")
            w, h = _webp_size(small)
            bw, _ = _webp_size(big)
            cap = [x for x in (r["zone"].replace("-", " ").title(),
                               _clock(r["hour"]) and f"{_clock(r['hour'])} in-game") if x]
            ctx.figs += 1
            label = esc(' · '.join([f'Fig. {ctx.figs}', *cap]))
            full = esc(big.relative_to(ROOT).as_posix())
            thumb = esc(small.relative_to(ROOT).as_posix())
            src = full if ctx.figs == 1 else thumb
            loading = 'eager' if ctx.figs == 1 else 'lazy'
            figs.append(f'<figure><a class="zoom" href="{full}"><img src="{src}" data-full="{full}" '
                        f'data-caption="{label}" loading="{loading}" alt="{esc(r["alt"])}"></a>'
                        f'<figcaption>{label}</figcaption></figure>')
        first = not out
        if first:
            out.append(figs.pop(0) + '</section>')
            out.append(f'<div class="facts" id="photos"><span><b>Photo diary</b>{d:%B %Y}</span>'
                       '<span>Times shown in-game</span><a href="games.html">Try the movement sandbox</a></div><section class="unit">')
        if not figs:
            out.append(f'<span id="photos-{day}"></span>')
            continue
        opened = ' open' if first else ''
        subtitle = 'More from this day' if first else str(len(figs)) + (' photo' if len(figs)==1 else ' photos')
        out.append(f'<details id="photos-{day}"{opened}><summary>{_md(d)} · {subtitle}</summary>'
                   '<div class="gallery set">' + "\n".join(figs) + '</div></details>')
    return "\n".join(out) + '</section>'


def _clock(hour: str) -> str:
    if not hour:
        return ""
    h = float(hour) % 24
    hh, mm = int(h), int(round((h - int(h)) * 60)) % 60
    return f"{(hh % 12) or 12}:{mm:02d} {'am' if hh < 12 else 'pm'}"


def devlog(arg: str, ctx: Ctx) -> str:
    site_only(ctx, "{{devlog}}")
    if arg == "facts":
        return devlog_facts(ctx)
    if arg == "timeline":
        return devlog_timeline(ctx)
    if arg == "photos":
        return devlog_photos(ctx)
    raise SystemExit(f"{ctx.page}: {{{{devlog:{arg}}}}} — expected devlog:facts, devlog:timeline or devlog:photos")


def expand(text: str, ctx: Ctx) -> str:
    """Replace every token in one pass; unknown or malformed tokens stop the build."""
    def repl(m: re.Match) -> str:
        kind, _, arg = m.group(1).partition(":")
        kind, arg = kind.strip(), arg.strip()
        if kind == "str":
            ctx.used["str"].add(arg)
            if arg not in strings():
                raise SystemExit(f"{ctx.page}: no string {arg!r} in data/strings.txt")
            return t(strings()[arg])
        if kind == "facts":
            return facts(arg, ctx)
        if kind == "list":
            return bullet_list(arg, ctx)
        if kind == "table":
            return table(arg, ctx)
        if kind == "pre":
            return pre_block(arg, ctx)
        if kind == "fig":
            sid, _, mode = arg.partition(":")
            return figure(shot_by_id(sid), ctx, lead=(mode.strip() == "lead"))
        if kind == "gallery":
            return gallery(arg, ctx)
        if kind == "links":
            return links(arg, ctx)
        if kind == "releases":
            return releases(ctx)
        if kind == "press-files":
            return press_files(ctx)
        if kind == "devlog":
            return devlog(arg, ctx)
        raise SystemExit(f"{ctx.page}: unknown token {{{{{m.group(1)}}}}}"
                         f" — expected str/facts/list/table/pre/fig/gallery/links/releases/press-files")
    return TOKEN_RE.sub(repl, text)


# ---- build -----------------------------------------------------------------------------------
def nav_html(current: str | None) -> str:
    rows = []
    for key, label, href in NAV:
        cur = ' aria-current="page"' if key == current else ""
        rows.append(f'      <a href="{href}"{cur}>{label}</a>')
    return "\n".join(rows)


REL_HREF_RE = re.compile(r'href="(?!https?:|mailto:|#)([^"]+)"')


def build_itch(seen: dict) -> int:
    """itch-pages/*.html -> itch-out/<slug>.html + itch-out/fields.json. Returns the draft count."""
    if ITCH_OUT.exists():
        shutil.rmtree(ITCH_OUT)
    ITCH_OUT.mkdir()
    fields, drafts = {}, 0
    for page in sorted(ITCH_PAGES.glob("*.html")):
        raw = page.read_text(encoding="utf-8")
        m = META_RE.match(raw)
        if not m:
            raise SystemExit(f"itch-pages/{page.name}: first line must be <!-- {{json meta}} -->")
        ctx = Ctx(f"itch-pages/{page.name}", mode="itch")
        meta = {k: (plain_field(expand(v, ctx)) if isinstance(v, str) else v)
                for k, v in json.loads(m.group(1)).items()}
        body = expand(raw[m.end():], ctx).strip() + "\n"
        body = REL_HREF_RE.sub(lambda mm: f'href="{SITE_URL}{mm.group(1)}"', body)
        if len(meta.get("short", "")) > ITCH_SHORT_MAX:
            raise SystemExit(f"{ctx.page}: short text is {len(meta['short'])} chars, itch caps it at "
                             f"{ITCH_SHORT_MAX}: {meta['short']!r}")
        slug = meta.get("slug", page.stem)
        (ITCH_OUT / f"{slug}.html").write_text(body, encoding="utf-8")
        fields[slug] = {k: v for k, v in meta.items() if k != "slug"}
        n = body.count('class="draft"')
        drafts += n
        for k in seen:
            seen[k] |= ctx.used[k]
        print(f"itch {slug:18} {len(body):6} B  drafts {n}")
    (ITCH_OUT / "fields.json").write_text(json.dumps(fields, indent=1, ensure_ascii=False) + "\n",
                                         encoding="utf-8")
    return drafts


def plain_field(html: str) -> str:
    """itch title/short fields are plain text: drop tags, unescape the three entities esc() writes."""
    s = re.sub(r"<[^>]+>", "", html)
    return s.replace("&quot;", '"').replace("&lt;", "<").replace("&amp;", "&")


# Shared editorial shell. Retain the original press, projects and error page layouts.
EDITORIAL = {
    'index': ('', ['studio']),
    'games': (' id="catastrophe"', ['studio', 'games']),
    'tools': (' class="tools"', ['studio', 'games', 'explore']),
    'devlog': (' class="journal"', ['studio', 'games', 'explore']),
}


def editorial_shell(slug):
    attrs, sheets = EDITORIAL[slug]
    head = HEAD.split('<link rel="stylesheet"')[0]
    head += ''.join(f'<link rel="stylesheet" href="assets/{sheet}.css">\n' for sheet in sheets)
    head += ('</head><body id="top"><header><a href="index.html">'
             '<img src="assets/lockup-ink.svg" alt="Catastrophe Works"></a>'
             f'<nav aria-label="Main">@NAV@</nav></header>\n<main{attrs}>\n')
    foot = '</main>\n'
    if 'explore' in sheets:
        foot += '<dialog><img alt=""><div><button id=prev>← Previous</button><span></span><button id=next>Next →</button><button id=closeBtn>Close ×</button></div></dialog>'
        foot += '<script src="assets/explore.js"></script>\n'
    foot += '<footer><span>© Catastrophe Works · Built by hand, tested in-engine.</span><a href="press.html">Press kit</a><a href="mailto:support@catastropheworks.com">Support</a><a href="#top">Back to top ↑</a></footer></body></html>'
    return head, foot


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    for name in STATIC:
        src = ROOT / name
        if src.is_dir():
            shutil.copytree(src, OUT / name)
        elif src.exists():
            shutil.copy2(src, OUT / name)
    if not OG_IMAGE_SRC.exists():
        raise SystemExit(f"share card missing: {OG_IMAGE_SRC} (run assets/compose.py assets/specs/og-card.json)")
    shutil.copy2(OG_IMAGE_SRC, OUT / OG_IMAGE)

    drafts = 0
    seen = {k: set() for k in Ctx("none").used}
    foot_ctx = Ctx("footer")
    foot = expand(FOOT, foot_ctx)
    for k in seen:
        seen[k] |= foot_ctx.used[k]
    for page in sorted(PAGES.glob("*.html")):
        raw = page.read_text(encoding="utf-8")
        m = META_RE.match(raw)
        if not m:
            raise SystemExit(f"{page.name}: first line must be <!-- {{json meta}} -->")
        ctx = Ctx(page.name)
        meta = json.loads(m.group(1))
        meta = {k: (expand(v, ctx) if isinstance(v, str) else v) for k, v in meta.items()}
        body = expand(raw[m.end():], ctx)
        title = meta["title"] if meta.get("bare_title") else (
            f'{meta["title"]} — Catastrophe Works' if meta["title"] != "Catastrophe Works"
            else meta["title"])
        head, tail = editorial_shell(page.stem) if page.stem in EDITORIAL else (HEAD, foot)
        html = (head.replace("@TITLE@", esc(title)).replace("@DESC@", esc(meta.get("desc", "")))
                .replace("@NAV@", nav_html(meta.get("nav")))
                .replace("@URL@", SITE_URL + ("" if page.name == "index.html" else page.name))
                .replace("@OGIMG@", SITE_URL + OG_IMAGE).replace("@OGALT@", esc(OG_IMAGE_ALT))
                + body.rstrip() + "\n" + tail)
        (OUT / page.name).write_text(html, encoding="utf-8")
        n = body.count('class="draft"')
        drafts += n
        for k in seen:
            seen[k] |= ctx.used[k]
        print(f"{page.name:18} {len(html):6} B  figs {ctx.figs}  drafts {n}")

    drafts += build_itch(seen)
    rows = shots()[0]
    shown = {r["id"] for r in rows if r["status"] == "use"}
    held = [r for r in rows if r["status"] == "hold"]
    unused_shots = sorted(shown - seen["shot"])
    unused = {
        "strings.txt": sorted(set(strings()) - seen["str"]),
        "facts/": sorted({p.stem for p in (DATA / "facts").glob("*.txt")} - seen["facts"]),
        "lists/": sorted({p.stem for p in (DATA / "lists").glob("*.txt")} - seen["list"]),
        "tables/": sorted({p.stem for p in (DATA / "tables").glob("*.txt")} - seen["table"]),
        "pre/": sorted({p.stem for p in (DATA / "pre").glob("*.txt")} - seen["pre"]),
        "links/": sorted({p.stem for p in (DATA / "links").glob("*.txt")} - seen["links"]),
    }
    print(f"images: {len(shown)} shown, {len(seen['shot'])} referenced, {len(held)} held · "
          f"{len(shown) - len(seen['shot'])} shown but not on any page")
    for name, leftovers in unused.items():
        if leftovers:
            print(f"unused in {name}: {', '.join(leftovers)}")
    print(f"public/ + itch-out/ written — {drafts} draft marker(s)"
          f"{' — NOT ready to deploy' if drafts else ''}")


if __name__ == "__main__":
    main()