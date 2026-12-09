# site/ — catastropheworks.com

**One job:** the studio's home page and the source every other profile copies from. Page style A
(paper field, ink type, one coral accent — brand-kit §4.1), Titillium Web + Space Mono, both OFL and
served locally. No framework, no JavaScript, no external requests.

## Edit → build → look

```sh
cd ~/Documents/Catastrophe/site
python3 tools/export_shots.py                     # masters in shots.txt -> assets/shots/*.webp
python3 tools/export_shots.py --check             # just list each row and its master's date
python3 build.py                                  # data/ + pages/ -> public/, prints the draft count
cd public && python3 -m http.server 8099          # then open http://localhost:8099/
```

Only the image step needs Pillow. `build.py` is stdlib, and `python3 build.py` alone is enough when
you changed text — run the exporter too whenever `data/shots.txt` or a master PNG changes.

## itch.io copy is built here too

Every itch description, title and short text is rendered from the same `data/` by the same build, so one
edit changes the site and itch together:

| file | role |
|---|---|
| `itch-pages/<slug>.html` | structure + tokens for one itch page (`catastrophe`, `toon-ink-godot`, `toon-ink-demo`, `headless-godot-ci`, `profile` = the creator-page bio); first line is JSON with the itch game `id`, `title` and `short` tokens |
| `itch-out/<slug>.html` | **generated** — paste into the itch description field (`game[description]`, or the profile bio) |
| `itch-out/fields.json` | **generated** — title and short text per page (short is capped at 120 characters; the build stops past it) |

Text tokens only (images are uploaded on itch). Relative links are rewritten to `https://catastropheworks.com/`.
Check and apply: `python3 tools/itch_apply.py --check` (read-only), then `python3 tools/itch_apply.py <slug>…`
after the user's OK — it pastes title, short text and description (or the creator bio) and exits 1 unless a
reload shows exactly the generated text. It never publishes or touches art, uploads or price.
A change made on itch by hand belongs back in `data/`, or the next paste undoes it.

## Where the text lives

**Every word, table and image on the site is a line in `data/`.** The files in `pages/` hold structure
and headings only, plus `{{tokens}}` that pull the content in. Edit the data, not the HTML.

| file | holds | token in a page |
|---|---|---|
| `data/strings.txt` | the reusable one-liners and meta descriptions (`studio.bio`, `game.logline`, `toon-ink.short`, `meta.games` …) | `{{str:game.logline}}` |
| `data/facts/*.txt` | key/value spec tables, `key = value` one per line | `{{facts:toon-ink}}` |
| `data/lists/*.txt` | bullet lists, one item per line | `{{list:sf-limits}}` |
| `data/tables/*.txt` | pipe tables: `data/tables/controls.txt` is the controls sheet | `{{table:controls}}` |
| `data/pre/*.txt` | literal monospace blocks (exit codes, the pipeline) | `{{pre:ticks}}` |
| `data/shots.txt` | **the image manifest** — which captures exist, which ship, alt text, captions | `{{fig:id}}`, `{{gallery:set}}` |
| `data/releases.txt` | the landing release list (link, cover, blurb, spec table) | `{{releases}}` |
| `data/links/*.txt` | one row per destination — `label \| URL \| note \| rel`. `socials.txt` feeds both the landing Socials block **and** the footer, so the two cannot disagree; `toon-ink.txt` holds the pack page + the free demo | `{{links:socials}}` |
| `data/press-files.txt` | the logo sheet, copied into `public/assets/press/` | `{{press-files}}` |

Text in data files is plain: `[label](url)`, `**bold**` and `` `code` `` render; everything else is
literal. Figures number themselves (`Fig. N`) per page. A token naming a missing file or key stops
the build and names the file and line — a typo points at itself.

## Images

Real in-engine frames only (kit §5). `data/shots.txt` is the single list; a row is one capture:

- **`status = use`** — exported to `assets/shots/<id>-800.webp` and `-1600.webp` and shown.
- **`status = hold`** — kept in the file but not exported and not shown; the `note` column says why.

Adding a capture: add the master PNG, add one row, run the exporter. Hiding one: flip `use` to `hold`.
The exporter deletes webps no row asks for, so the deployed site never carries an orphan image, and
it refuses a shown image with no alt text. The held rows today are the heavier-ink `hero_*` street
set (a different shader preset from the shipped photo-mode stills), the WIP character close-up,
one bug repro, and the three pre-city-only Toon Ink captures (the platformer corner that was removed
from the demo scene is in frame) — flip them in one edit if you want a second gallery.

**A capture that predates a scene change is stale even when its row says `use`.** This manifest
curates by hand; nothing picks the newest file for you. The Toon Ink rows sat on pre-fix captures
for a day after the demo went city-only. Before trusting a `use` row, check the master's date
against the project's last visual change, and open the frame.

## Pages

| page | what it is |
|---|---|
| `index.html` | landing: 01 studio (tagline, bio, facts, the lead still), 02 most recent releases (3 slots), 03 socials (the studio's accounts), 04 thanks |
| `games.html` | Catastrophe: loglines, SF Beta copy, the controls table, known limits, gallery + day-cycle strip |
| `tools.html` | Toon Ink (with the demo off/on pair), Tick Perfect, Headless Godot CI |
| `projects.html` | Other projects — empty state, waiting on the list |
| `press.html` | usage terms, the logo sheet, the stills gallery (footer link, not in the nav) |
| `404.html` | Cloudflare Pages serves it for unknown paths |

The controls table is generated from the game's own `project.godot` and scripts, not remembered:
`Shift` crouches (the scripts also accept Ctrl), `Tab` dives, `Esc` pauses, `F12` saves a photo.
When a binding changes in the game, change the row in `data/tables/controls.txt`.

## Before deploy

1. Clear every `draft` marker (`python3 build.py` must print `0 draft marker(s)`).
2. Release slots on `index.html`: each itch page is a draft, so the links 404 for visitors. Swap
   "Coming soon" for the date as each page is published. Tick Perfect has no build yet, so its card
   carries "In development" and points at `tools.html#tick-perfect` instead of a store page.
3. `data/links/socials.txt`: X and Reddit are printed as **placeholders** (the reserved handle
   pattern, note `placeholder`) until the accounts exist — swap in the real profile URL, or comment
   the row out. YouTube and Discord stay commented out; a row without a URL stops the build on purpose.
4. Commit `public/`, push the repo, then Cloudflare → Workers & Pages → Create → Pages → connect the repo;
   build command **none**, output directory **`public`**. Point the apex at the Pages project (never a
   home port).

`Done when:` `curl -sL https://catastropheworks.com` returns 200.