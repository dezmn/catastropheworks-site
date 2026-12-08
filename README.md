# site/ — the studio hub

Static HTML + one stylesheet, page style A (paper field, ink type, one coral accent — brand-kit §4.1).
No framework, no build step, no external requests, no JavaScript.

## Preview

```sh
cd ~/Documents/Catastrophe/site && python3 -m http.server 8099
# then open http://localhost:8099/
```

## Deploy (Cloudflare Pages)

The site is plain static files, so Pages serves it as-is:

1. Put this directory in a git repo (or point Pages at the repo path).
2. Cloudflare dashboard → Workers & Pages → Create → Pages → connect the repo; build command *none*,
   output directory `/` (the site root).
3. Point the zone's apex at the Pages project (A/AAAA or the Pages CNAME — never a home port).

`Done when:` `curl -sL https://catastropheworks.com` returns 200 and the hub links are tagged.

## Pages

| file | state |
|---|---|
| `index.html` | real — studio name, the approved tagline, the three products, support + AI lines. Two product one-liners are TODOs. |
| `press.html` | real, minus the file downloads (see TODOs) |
| `tick-perfect.html` | real copy sourced from `page-copy.md`; licence claim withheld (undecided) |
| `toon-ink.html` | stub — needs the pack's own copy file |
| `404.html` | real |

## TODO (copy slots — nothing here is invented, so these are marked in the page)

- **Catastrophe one-line job** — from the project's own copy file (`docs/itch/sf_beta.md`).
- **Toon Ink one-line job + short description** — from `docs/itch/shader_pack_page.md`.
- **GitHub link** — no public repository exists yet (API said 0 public repos on 2026-12-07).
- **itch profile URL** — assumed `https://catastropheworks.itch.io/`; verify before deploy.
- **Press downloads** — the kit in `../press/` is not served here yet.
- **UTM rule (kit §8)** — every outbound link on a *post* is tagged `?utm_source=<platform>_<post>`; the
  site's own outbound links should carry `?utm_source=site` once they exist.

## Known gaps

- **Space Mono's licence file is not in the repo** (`fonts/OFL.txt` does not exist). Titillium's OFL was
  copied alongside its TTF into `assets/fonts/`. Rule from the kit: a font without its licence is a font
  nobody may ship — fetch and commit Space Mono's OFL before this is deployed.
- **No visual check yet.** The pages were verified by fetching them locally and reading the served bytes;
  the browser route in this session was unavailable (`browser_exec` needs a Chromium default), so nobody has
  looked at the rendered page. Look at it once in a real browser before pointing DNS at it.
