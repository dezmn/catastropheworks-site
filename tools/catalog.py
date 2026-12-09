"""Readers for site/data/*.txt — the one place that knows the plain-text formats.

Both build.py and tools/export_shots.py import this, so a manifest row is parsed the same way by
the page builder and the image exporter. Every file is either a pipe table or `key = value` lines;
blank lines and `#` comments are skipped, and `@word = value` lines are file-level settings.

A malformed line raises DataError naming file and line number, so a typo in a text file points at
itself instead of failing somewhere in the HTML.
"""
from pathlib import Path


class DataError(Exception):
    pass


def _rows(path: Path):
    """Yield (line number, stripped text) for every content line of a data file."""
    for n, raw in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        s = raw.strip()
        if s and not s.startswith("#"):
            yield n, s


def load_kv(path: Path):
    """`key = value` lines -> ([(key, value)], {meta}) . `@aria = x` lands in meta."""
    items, meta = [], {}
    for n, s in _rows(path):
        if s.startswith("@"):
            k, eq, v = s[1:].partition("=")
            if not eq:
                raise DataError(f"{path}:{n}: '@setting' needs '= value'")
            meta[k.strip()] = v.strip()
            continue
        k, eq, v = s.partition("=")
        if not eq or not k.strip():
            raise DataError(f"{path}:{n}: expected 'key = value', got {s!r}")
        items.append((k.strip(), v.strip()))
    return items, meta


def load_list(path: Path):
    """Bullet list -> [item]. A leading '- ' is optional."""
    out = []
    for n, s in _rows(path):
        if s.startswith("@"):
            continue
        out.append(s[2:].strip() if s.startswith("- ") else s)
        if not out[-1]:
            raise DataError(f"{path}:{n}: empty list item")
    return out


def _table(path: Path):
    header, rows = None, []
    for n, s in _rows(path):
        if s.startswith("@header"):
            header = [c.strip() for c in s.partition("=")[2].split("|")]
            continue
        if s.startswith("@"):
            continue
        rows.append((n, [c.strip() for c in s.split("|")]))
    return header, rows


def load_table(path: Path):
    """Pipe table -> (header or None, [[cell, ...]]). Trailing empty cells are dropped."""
    header, rows = _table(path)
    out = []
    for n, cells in rows:
        if len(cells) > 1 and cells[-1] == "":  # tolerate a trailing pipe
            cells = cells[:-1]
        if len(cells) < 2:
            raise DataError(f"{path}:{n}: a table row needs at least 2 cells")
        out.append(cells)
    return header, out


SHOT_COLS = ["id", "status", "sets", "source", "fit", "dims", "cls", "alt", "caption", "note"]
RELEASE_COLS = ["id", "link", "cover", "status", "title", "blurb", "facts", "more"]
PRESS_COLS = ["id", "source", "label", "dims", "note"]
LINK_COLS = ["label", "url", "note", "rel"]


def _records(path: Path, cols: list[str]):
    header, rows = _table(path)
    if header and [c.lower() for c in header] != cols:
        raise DataError(f"{path}: @header must be exactly: {' | '.join(cols)}")
    out = []
    for n, cells in rows:
        cells = cells + [""] * (len(cols) - len(cells))
        if len(cells) > len(cols):
            raise DataError(f"{path}:{n}: {len(cells)} cells, {len(cols)} expected "
                            f"(a '|' inside a caption? there is no escaping)")
        out.append(dict(zip(cols, cells), _line=n))
    return out


def load_shots(path: Path):
    """shots.txt -> (rows, roots). Rows keep file order; each set name is a list."""
    rows = _records(path, SHOT_COLS)
    roots = {"": Path(path).resolve().parent.parent}  # site/ itself
    for n, s in _rows(path):
        if s.startswith("@root"):
            name, eq, val = s.partition("=")
            roots[name.split()[1].strip()] = Path(path).resolve().parent.parent / val.strip()
    ids = [r["id"] for r in rows]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        raise DataError(f"{path}: duplicate shot id(s): {', '.join(sorted(dupes))}")
    for r in rows:
        r["sets"] = [s.strip() for s in r["sets"].split(",") if s.strip()]
        if r["status"] not in ("use", "hold"):
            raise DataError(f"{path}:{r['_line']}: status must be 'use' or 'hold'")
        if r["status"] == "use" and r["fit"] not in ("16:9", "63:50", "native", "strip"):
            raise DataError(f"{path}:{r['_line']}: fit must be 16:9, 63:50, native or strip")
        if r["status"] == "use" and not r["alt"]:
            raise DataError(f"{path}:{r['_line']}: every shown image needs alt text")
    return rows, roots


def load_releases(path: Path):
    return _records(path, RELEASE_COLS)


def load_press(path: Path):
    return _records(path, PRESS_COLS)


def load_links(path: Path):
    """links/<name>.txt -> rows {label, url, note, rel}. A row without a URL is an error: the file
    is a list of live destinations, not a wish list (planned ones stay commented out)."""
    rows = _records(path, LINK_COLS)
    for r in rows:
        if not r["url"]:
            raise DataError(f"{path}:{r['_line']}: row {r['label']!r} has no URL — comment it out "
                            f"until the account exists")
    return rows


DEVLOG_COLS = ["date", "kind", "tag", "id", "title", "summary", "image"]
DEVLOG_KINDS = ("task", "commit", "design")


def load_devlog(path: Path):
    """devlog/timeline.txt -> (rows in date order, {meta}). `@commits` / `@built` land in meta."""
    import re
    rows = _records(path, DEVLOG_COLS)
    meta = {}
    for n, s in _rows(path):
        if s.startswith("@") and not s.startswith("@header"):
            k, _, v = s[1:].partition("=")
            meta[k.strip()] = v.strip()
    for r in rows:
        where = f"{path}:{r['_line']}"
        if not re.fullmatch(r"\d{4}-\d\d-\d\d", r["date"]):
            raise DataError(f"{where}: date must be YYYY-MM-DD, got {r['date']!r}")
        if r["kind"] not in DEVLOG_KINDS:
            raise DataError(f"{where}: kind must be one of {', '.join(DEVLOG_KINDS)}")
        if not (r["tag"] and r["title"] and r["summary"]):
            raise DataError(f"{where}: tag, title and summary are required")
        if not re.fullmatch(r"[A-Za-z]+", r["tag"]):
            raise DataError(f"{where}: tag is one word (it becomes a CSS class and a filter)")
    rows.sort(key=lambda r: r["date"])  # stable: order within a day is kept
    return rows, meta


def devlog_webp(row: dict) -> str:
    """Public file name for a devlog row's image: date + title slug, never the source id
    (ids are internal spec names and must not show on the site, URLs included)."""
    import re
    slug = re.sub(r"[^a-z0-9]+", "-", row["title"].lower()).strip("-")[:48].rstrip("-")
    return f"{row['date']}-{slug}.webp"


def source_path(row: dict, roots: dict) -> Path:
    """Resolve a shot row's source: 'root:rel/path' against @root, or a plain relative path."""
    src = row["source"]
    head, sep, rest = src.partition(":")
    if sep and head in roots:
        return (roots[head] / rest).resolve()
    return (roots[""] / src).resolve()