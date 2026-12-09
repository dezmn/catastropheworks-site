#!/usr/bin/env python3
"""Paste the generated itch copy (itch-out/) onto the live itch pages, then prove it by reload.

ONE job: make an itch page show exactly what `build.py` rendered — title, short text and description for
a project, or the bio for the creator page. It never publishes, never touches covers, screenshots,
uploads, price or theme, and never writes copy of its own.

    python3 build.py                                  # always render first
    python3 tools/itch_apply.py --check               # read-only: which pages differ (same as atlas.py itch)
    python3 tools/itch_apply.py catastrophe profile   # apply these slugs (after the user's OK)

Drives the user's signed-in :0 browser through ~/.hermes/scripts/cdp_tab.py (its own work tab).

Footguns:
- Live changes wait for the user's OK. The user also edits itch directly: run --check first and move any
  hand edit worth keeping into data/ before applying, or this overwrites it.
- The description editor is Redactor: the textarea alone is ignored on Save, so both the textarea and the
  editor layer are written, then the top-bar Save. Done = a fresh load of the edit page whose textarea,
  title and short text equal itch-out (whitespace and &nbsp; normalised); anything else exits 1.
- The creator bio lives on /user/settings (`data[profile]`). Clicking that form's Save does NOT keep a
  scripted value (Redactor re-syncs from its own model), so the bio is POSTed as the form's own FormData.
"""
import html as htmllib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "itch-out"
CDP = ["/usr/bin/python3",  # has `websockets`
       str(Path.home() / ".hermes/scripts/cdp_tab.py")]


def cdp(*args) -> str:
    r = subprocess.run([*CDP, *args], capture_output=True, text=True, timeout=120)
    if r.returncode:
        raise SystemExit(f"cdp_tab.py {args[0]} failed: {r.stderr.strip()[-300:]}")
    return r.stdout.strip()


def norm(h: str) -> str:
    h = htmllib.unescape(h or "").replace("\u00a0", " ")
    h = re.sub(r"<(/?)b>", r"<\1strong>", h)
    h = re.sub(r"<pre>\s+", "<pre>", h)  # itch stores <pre> with a leading newline
    h = re.sub(r"\s+", " ", h)
    return re.sub(r">\s+<", "><", h).strip()


READ_GAME = r"""JSON.stringify({title:(document.querySelector('[name="game[title]"]')||{}).value,
 short:(document.querySelector('[name="game[short_text]"]')||{}).value,
 desc:(document.querySelector('[name="game[description]"]')||{}).value})"""
READ_BIO = r"""JSON.stringify({desc:(document.querySelector('[name="data[profile]"]')||{}).value})"""


def write_js(field: str, body: str, extra: dict, button: str) -> str:
    return f"""(async()=>{{
 const ta=document.querySelector('[name="{field}"]'); if(!ta) return 'no field';
 const html={json.dumps(body)};
 ta.value=html; ta.dispatchEvent(new Event('input',{{bubbles:true}})); ta.dispatchEvent(new Event('change',{{bubbles:true}}));
 const box=ta.closest('.redactor-box'); const ed=box&&box.querySelector('.redactor-in');
 if(ed){{ ed.innerHTML=html; ed.dispatchEvent(new Event('input',{{bubbles:true}})); ed.dispatchEvent(new Event('keyup',{{bubbles:true}})); ta.value=html; }}
 for(const [n,v] of Object.entries({json.dumps(extra)})){{ const e=document.querySelector(`[name="${{n}}"]`); if(e){{e.value=v; e.dispatchEvent(new Event('change',{{bubbles:true}}));}} }}
 const b={button}; if(!b) return 'no save button'; b.click(); return 'saved';
}})()"""


def targets():
    fields = json.loads((OUT / "fields.json").read_text())
    for slug, f in fields.items():
        if slug == "profile":
            yield slug, "https://itch.io/user/settings", READ_BIO, None
        else:
            yield slug, f"https://itch.io/game/edit/{f['id']}", READ_GAME, f


def state(url, reader):
    cdp("nav", url)
    time.sleep(4)
    return json.loads(cdp("eval", reader))


def differs(slug, f, live):
    want = (OUT / f"{slug}.html").read_text(encoding="utf-8")
    bad = []
    if norm(live.get("desc")) != norm(want):
        bad.append("description")
    if f and live.get("title") != f["title"]:
        bad.append("title")
    if f and live.get("short") != f["short"]:
        bad.append("short text")
    return bad, want


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    check = argv[0] == "--check"
    pick = set() if check else set(argv)
    known = {s for s, *_ in targets()}
    if pick - known:
        raise SystemExit(f"unknown slug(s) {sorted(pick - known)}; known: {sorted(known)}")
    failed = 0
    for slug, url, reader, f in targets():
        if not check and slug not in pick:
            continue
        bad, want = differs(slug, f, state(url, reader))
        if check or not bad:
            print(f"{slug:20} {'in sync' if not bad else 'differs: ' + ', '.join(bad)}")
            continue
        if slug == "profile":
            # Redactor on /user/settings re-syncs the textarea from its own model on submit, so a
            # written field is overwritten by the old bio. POST the form's own FormData instead.
            js = f"""(async()=>{{const t=document.querySelector('[name="data[profile]"]');
 const fd=new FormData(t.form); fd.set('data[profile]', {json.dumps(want)});
 const r=await fetch(t.form.action,{{method:'POST',body:fd,credentials:'include'}}); return 'POST '+r.status}})()"""
        else:
            assert f is not None
            js = write_js("game[description]", want, {"game[title]": f["title"], "game[short_text]": f["short"]},
                          "document.querySelector('button.save_btn')")
        print(f"{slug:20} writing {', '.join(bad)} → {cdp('eval', js)}")
        time.sleep(5)
        bad2, _ = differs(slug, f, state(url, reader))
        print(f"{slug:20} after reload: {'in sync' if not bad2 else 'STILL DIFFERS: ' + ', '.join(bad2)}")
        failed += bool(bad2)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
