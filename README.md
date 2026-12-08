# site/ — catastropheworks.com

**One job:** the studio's home page and the source every other profile copies from. Page style A
(paper field, ink type, one coral accent — brand-kit §4.1), Titillium Web + Space Mono, both OFL and
served locally. No framework, no JavaScript, no external requests.

## Edit → build → look

```sh
cd ~/Documents/Catastrophe/site
python3 build.py                                  # pages/*.html -> public/, prints the draft count
cd public && python3 -m http.server 8099          # then open http://localhost:8099/
```

- **Edit `pages/` and `build.py`, never `public/`** — the build wipes and rewrites it.
- The header (nav: Games / Tools / Other projects) and footer exist only in `build.py`. Each page is a
  fragment whose first line is `<!-- {"title": …, "desc": …, "nav": "games|tools|projects"} -->`.
- `class="draft"` marks copy that is not approved. The build prints the count and says
  `NOT ready to deploy` while any remain.
- Images are real in-engine frames only (kit §5). They live in `assets/shots/` as WebP at 1600 and 800 px,
  made from `GodotParkourStarter/docs/itch/shots/` — never upscaled, never painted over.

## Pages

| page | what it is |
|---|---|
| `index.html` | landing: 01 studio (tagline, itch bio, facts), 02 six SF Beta stills, 03 thanks, 04 most recent releases (3 slots) |
| `games.html` | Catastrophe: loglines, SF Beta copy from `docs/itch/sf_beta.md`, controls, known limits, gallery |
| `tools.html` | Toon Ink, Tick Perfect, Headless Godot CI — copy from each product's own copy file/README |
| `projects.html` | Other projects — empty state, waiting on the list |
| `press.html` | usage terms + contact; files not served yet (footer link, not in the nav) |
| `404.html` | Cloudflare Pages serves it for unknown paths |

## Before deploy

1. Clear every `draft` marker (`python3 build.py` must print `0 draft marker(s)`).
2. Release slots on `index.html`: each itch page is a draft, so the links 404 for visitors. Swap
   "Coming soon" for the date as each page is published.
3. Commit `public/`, push the repo, then Cloudflare → Workers & Pages → Create → Pages → connect the repo;
   build command **none**, output directory **`public`**. Point the apex at the Pages project (never a
   home port).

`Done when:` `curl -sL https://catastropheworks.com` returns 200.
