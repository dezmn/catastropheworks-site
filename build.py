#!/usr/bin/env python3
"""Build the Catastrophe Works site: pages/*.html fragments -> public/*.html.

ONE job: wrap each page fragment in the shared <head>, header (nav) and footer, and copy the static
assets, so the nav and footer exist in exactly one place (this file). Stdlib only, no dependencies.

    python3 build.py          # writes public/, prints one line per page + the draft-marker count

Fragment format — the first line of pages/<name>.html is an HTML comment holding JSON:
    <!-- {"title": "Games", "desc": "...", "nav": "games"} -->
`nav` is the key of the NAV item to mark aria-current (omit for pages outside the nav).

Footguns:
- Edit pages/ and this file, never public/ — public/ is wiped and rewritten on every build.
- Cloudflare Pages serves public/ as-is (build command: none, output dir: public). Run this and
  commit public/ before pushing, or the live site lags the source.
- `class="draft"` marks copy that is not approved yet. The build prints the count; a deploy with a
  non-zero count ships visible DRAFT labels. That is deliberate: nothing unapproved goes out silently.
"""
import json, re, shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PAGES, OUT = ROOT / "pages", ROOT / "public"
STATIC = ["assets", "favicon.png", "favicon.svg", "_headers"]

NAV = [("games", "Games", "games.html"),
       ("tools", "Tools", "tools.html"),
       ("projects", "Other projects", "projects.html")]

HEAD = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{desc}">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{desc}">
<meta property="og:site_name" content="Catastrophe Works">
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
{nav}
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
        <p>Games and Godot tools. Built by hand, tested in-engine.</p>
        <p class="meta">AI-assisted where it helps (code, copy); art and audio hand-made; every claim
        verified by CI or by hand.</p>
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
        <p class="label">Elsewhere</p>
        <ul>
          <li><a href="https://catastropheworks.itch.io/" rel="me">itch.io</a></li>
          <li><a href="https://bsky.app/profile/catastropheworks.com" rel="me">Bluesky</a></li>
          <li><a href="press.html">Press kit</a></li>
        </ul>
      </div>
    </div>
    <p class="meta fine">Support: support@catastropheworks.com — replies within 2 working days.
    &nbsp;·&nbsp; © Catastrophe Works</p>
  </div>
</footer>
</body>
</html>
"""

META_RE = re.compile(r"\A\s*<!--\s*(\{.*?\})\s*-->\s*", re.S)


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")


def nav_html(current: str | None) -> str:
    rows = []
    for key, label, href in NAV:
        cur = ' aria-current="page"' if key == current else ""
        rows.append(f'      <a href="{href}"{cur}>{label}</a>')
    return "\n".join(rows)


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
    drafts = 0
    for page in sorted(PAGES.glob("*.html")):
        text = page.read_text(encoding="utf-8")
        m = META_RE.match(text)
        if not m:
            raise SystemExit(f"{page.name}: first line must be <!-- {{json meta}} -->")
        meta, body = json.loads(m.group(1)), text[m.end():]
        title = meta["title"] if meta.get("bare_title") else (
            f'{meta["title"]} — Catastrophe Works' if meta["title"] != "Catastrophe Works" else meta["title"])
        html = HEAD.format(title=esc(title), desc=esc(meta.get("desc", "")), nav=nav_html(meta.get("nav"))) \
            + body.rstrip() + "\n" + FOOT
        (OUT / page.name).write_text(html, encoding="utf-8")
        n = body.count('class="draft"')
        drafts += n
        print(f"{page.name:16} {len(html):6} B  drafts {n}")
    print(f"public/ written — {drafts} draft marker(s){' — NOT ready to deploy' if drafts else ''}")


if __name__ == "__main__":
    main()
