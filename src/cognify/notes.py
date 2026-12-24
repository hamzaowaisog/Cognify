"""Decisions and memory notes, kept in the project's own repo (M3).

The notes live in `.cognify/notes.md` at the repo's root, so a decision travels with the code and is reviewed and
committed like any other change. `cognify note` and the MCP server's `record_note` tool add to it; it can also be
edited by hand. Each note is a `## ` section:

    ## d3 · decision · 2026-12-23 · Sum money exactly and round once at the end
    about: sale-returns, returnedAmount
    replaces: d1

    Lines are summed with Decimal and rounded once, half-up, to 2 places...

The header holds the note's id, its kind (decision or note), the day it was recorded and a title. `about:` names
modules, entities, files, fields or functions it is about; `replaces:` names an older note it replaces. A replaced
note stays in the file as history but never goes into a pack. A `## ` heading without an id is read as a note
named after its title.

Notes are read when a pack is put together, from the working tree, so a note is in the very next pack (uncommitted
or not) and the graph is not rebuilt. The ones that bear on the request go first in the pack, within their own
share of the budget. A note bears on a request when its words match the request at least as well as the
best-matching piece of the project does, or when it is about something the request names (a module, entity, money
field, function, file or ticket, given on its about: line or named exactly in its text) and its words match at
least a quarter as well. Stdlib only.
"""
import hashlib, math, os, re, subprocess, tempfile, time
from collections import Counter, defaultdict

from . import kg

NOTES_DIR = ".cognify/"
NOTES_PATH = ".cognify/notes.md"
KINDS = ("decision", "note")
NOTES_SHARE = 0.2   # notes may take up to this share of a pack's budget, before everything else
WORDS = 1.0         # a note whose words match the request at least as well as the best piece of the project does
LINKED = 0.25       # ... or that is about something the request names, and whose words match at least this well
SEED = 0.7          # hubs the request seeds at least this strongly count as named by it
_HUBS = ("module", "entity", "field", "symbol", "file", "ticket")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,40}")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_SEP = re.compile(r"\s+[·|]\s+")
_META = re.compile(r"^(about|replaces|source)\s*:\s*(.*)$", re.I)
_ESCAPED = re.compile(r"^(\s*)\\(?=#|(?:about|replaces|source)\s*:)", re.I | re.M)
MAX_FILE = 1_000_000  # bytes: a notes file larger than this is not read
MAX_NOTE = 8000       # characters in one note's text


class NotesError(Exception):
    """The notes file is there but can't be used: a symbolic link, outside the repo, too large or not UTF-8."""

HEADER = """# Cognify notes

Decisions and memory notes for this project, oldest first. Cognify puts the ones that bear on a request at the top
of its pack. `cognify note` adds to this file, and Claude can add to it with Cognify's record_note tool when you
agree. You can also edit it by hand: each note is a `## id · decision|note · date · title` section, with optional
`about:` and `replaces:` lines under the heading. A replaced note stays here as history and never goes into a pack.
"""


# ------------------------------------------------------------------ reading

def _slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40] or "note"


def parse(text):
    """Notes in file order: dicts with id, kind, date, title, about, replaces, source, body and replaced_by."""
    text = re.sub(r"<!--.*?-->", "", text or "", flags=re.S)
    notes, cur = [], None
    for line in text.split("\n"):
        if line.startswith("## "):
            cur = _header(line[3:].strip(), len(notes))
            notes.append(cur)
            continue
        if cur is None:
            continue
        m = _META.match(line.strip())
        if m and not cur["body"].strip():
            key, val = m.group(1).lower(), m.group(2).strip()
            if key == "about":
                cur["about"] += [a.strip() for a in val.split(",") if a.strip()]
            elif key == "replaces":
                cur["replaces"] += [r.strip() for r in re.split(r"[,\s]+", val) if r.strip()]
            else:
                cur["source"] = val
            continue
        cur["body"] += line + "\n"
    seen = Counter()
    for n in notes:
        n["body"] = _ESCAPED.sub(r"\1", n["body"].strip())
        n["orig"] = n["id"]
        seen[n["id"]] += 1
        if seen[n["id"]] > 1:  # the same id twice (two branches merged): keep both, apart
            n["id"] = f"{n['id']}-{seen[n['id']]}"
    _mark_replaced(notes)
    return [n for n in notes if n["body"] or n["title"]]


def _header(h, i):
    parts = _SEP.split(h)
    n = {"id": None, "kind": "note", "date": None, "title": "", "about": [], "replaces": [], "source": None,
         "body": "", "order": i}
    if len(parts) >= 2 and _ID.fullmatch(parts[0]) and parts[1].lower() in KINDS:
        n["id"], n["kind"] = parts[0], parts[1].lower()
        rest = parts[2:]
        if rest and _DATE.fullmatch(rest[0]):
            n["date"], rest = rest[0], rest[1:]
        n["title"] = " · ".join(rest).strip()
    else:
        n["title"] = h
        n["id"] = _slug(h)
    return n


def _mark_replaced(notes):
    """replaced_by: the newest note that replaces this one, followed to the end of the chain; successors: every note
    still in use that replaces it, directly or through others. A `replaces:` naming an id that two merged branches
    both used replaces both copies. Notes in a replacement loop are all kept in use (loop: True), since no one of
    them is the newest."""
    ids = {n["id"] for n in notes}
    by_orig = defaultdict(list)
    for n in notes:
        by_orig[n["orig"]].append(n["id"])
    succ = defaultdict(list)  # id -> ids of the notes that replace it
    for n in notes:
        for r in n["replaces"]:
            for t in by_orig.get(r) or ([r] if r in ids else []):
                if t != n["id"] and n["id"] not in succ[t]:
                    succ[t].append(n["id"])
    order = {n["id"]: n["order"] for n in notes}

    def ends(i, path):
        if i in path:
            return None  # a loop
        if not succ[i]:
            return [i]
        out = []
        for j in succ[i]:
            e = ends(j, path | {i})
            if e is None:
                return None
            out += [x for x in e if x not in out]
        return out

    for n in notes:
        e = ends(n["id"], frozenset())
        n["loop"] = e is None
        n["successors"] = [] if not e or e == [n["id"]] else sorted(e, key=lambda x: -order[x])
        n["replaced_by"] = n["successors"][0] if n["successors"] else None


def live(notes):
    return [n for n in notes if not n["replaced_by"]]


def summary(repo):
    """One line on the recorded notes, for `cognify status`, project_status and `cognify doctor`."""
    try:
        ns = read(repo)
    except NotesError as e:
        return f"Recorded notes can't be read: {e}."
    if not ns:
        return f"No recorded decisions or notes yet ({NOTES_PATH})."
    lv = live(ns)
    d = sum(1 for n in lv if n["kind"] == "decision")
    return (f"Recorded in {NOTES_PATH}: {d} decision(s) and {len(lv) - d} note(s) in use, "
            f"{len(ns) - len(lv)} replaced.")


def notes_file(repo):
    return os.path.join(repo, NOTES_PATH)


def _safe_path(repo):
    """The notes file's path, refusing a .cognify folder or notes file that is a symbolic link or that resolves
    outside the repo (a checkout could otherwise point Cognify at any file on the machine)."""
    p = notes_file(repo)
    for x in (os.path.dirname(p), p):
        if os.path.islink(x):
            raise NotesError(f"{x} is a symbolic link; Cognify only reads and writes a real file inside the repo")
    root = os.path.realpath(repo)
    if not os.path.realpath(p).startswith(root + os.sep):
        raise NotesError(f"{p} resolves outside the repo")
    return p


def _read_text(repo):
    p = _safe_path(repo)
    if not os.path.exists(p):
        return None
    try:
        if os.path.getsize(p) > MAX_FILE:
            raise NotesError(f"{p} is larger than {MAX_FILE // 1000} kB, so it is not read")
        with open(p, encoding="utf-8") as f:
            return f.read()
    except UnicodeDecodeError:
        raise NotesError(f"{p} is not UTF-8 text")
    except OSError as e:
        raise NotesError(f"{p} can't be read ({e.strerror or e})")


def read(repo):
    """The notes as they are in the working tree (committed or not); none if the file is missing. Raises NotesError
    when the file is there but can't be used, so a broken file is never mistaken for no notes."""
    text = _read_text(repo)
    return parse(text) if text is not None else []


def read_at(repo, commit):
    """The notes as committed at `commit` (for checks that replay a commit)."""
    r = subprocess.run(["git", "-C", repo, "show", f"{commit}:{NOTES_PATH}"], capture_output=True, text=True)
    return parse(r.stdout) if r.returncode == 0 else []


# ------------------------------------------------------------------ writing

def _clean_line(s, limit=200):
    return re.sub(r"\s+", " ", str(s or "")).strip()[:limit]


def _short(s, limit=100):
    s = _clean_line(s, 1000)
    return s if len(s) <= limit else s[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "..."


def _clean_body(s):
    lines = str(s or "").replace("\r\n", "\n").strip().split("\n")
    # a body line that starts with '#' would read as a new heading (a new note), and one that starts with about:,
    # replaces: or source: as the note's own details: escape them (parse takes the escape off again)
    return "\n".join(("\\" + ln) if ln.lstrip().startswith("#") or _META.match(ln.strip()) else ln
                     for ln in lines).strip()


class _Lock:
    """One writer at a time for a repo's notes file (an advisory lock in the temp folder, never in the repo)."""

    def __init__(self, repo):
        key = hashlib.sha1(os.path.realpath(repo).encode()).hexdigest()[:12]
        self.path = os.path.join(tempfile.gettempdir(), f"cognify-notes-{key}.lock")

    def __enter__(self):
        self.f = open(self.path, "a")
        try:
            import fcntl
            fcntl.flock(self.f, fcntl.LOCK_EX)
        except (ImportError, OSError):
            pass  # no fcntl (Windows): appends are still all-or-nothing
        return self

    def __exit__(self, *exc):
        self.f.close()


def _write(path, text):
    """Replace the file in one step, keeping its permissions (a new file gets the usual ones)."""
    folder = os.path.dirname(path)
    try:
        mode = os.stat(path).st_mode & 0o777
    except OSError:
        um = os.umask(0)
        os.umask(um)
        mode = 0o666 & ~um
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".tmp-", suffix=".md")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def ignored(repo):
    """True when git ignores .cognify/notes.md in this repo, so the notes would not be committed."""
    r = subprocess.run(["git", "-C", repo, "check-ignore", "-q", NOTES_PATH], capture_output=True)
    return r.returncode == 0


def add(repo, text, kind="note", title=None, about=(), replaces=(), source=None, today=None):
    """Append a note to the repo's notes file (made if missing) and return it as parsed, with "ignored" set when git
    ignores the file. The file is rewritten in one step under a lock, so a failed write leaves it as it was and two
    writers never take the same id. The same note recorded twice (a retried call) is returned, not added again
    ("duplicate"). Nothing is committed."""
    kind = (kind or "note").lower()
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    body = _clean_body(text)
    if len(re.sub(r"\W", "", body)) < 3:
        raise ValueError("the note is empty")
    if len(body) > MAX_NOTE:
        raise ValueError(f"the note is longer than {MAX_NOTE} characters; keep it to what was decided and why")
    reps = [_clean_line(r, 40) for r in (replaces or []) if _clean_line(r, 40)]
    path = _safe_path(repo)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    path = _safe_path(repo)  # again, now that the folder exists
    with _Lock(repo):
        old = _read_text(repo)
        existing = parse(old) if old is not None else []
        ids = {n["id"] for n in existing} | {n["orig"] for n in existing}
        for r in reps:
            if r not in ids:
                raise ValueError(f"no note {r!r} to replace (ids: {', '.join(sorted(ids)) or 'none yet'})")
        plain = _ESCAPED.sub(r"\1", body)
        for n in existing:
            if not n["replaced_by"] and n["kind"] == kind and n["body"] == plain and sorted(n["replaces"]) == sorted(reps):
                return {**n, "duplicate": True, "ignored": ignored(repo)}
        prefix = "d" if kind == "decision" else "n"
        nums = [int(m.group(1)) for n in existing for m in [re.fullmatch(prefix + r"(\d+)(?:-\d+)?", n["id"])] if m]
        nid = f"{prefix}{max(nums, default=0) + 1}"
        title = _clean_line(title, 120) or _short(re.split(r"(?<=[.!?])\s", body.replace("\n", " "))[0])
        title = title.replace(" · ", " - ").replace(" | ", " - ")
        lines = [f"## {nid} · {kind} · {today or time.strftime('%Y-%m-%d')} · {title}"]
        about = [_clean_line(a, 80).replace(",", " ") for a in (about or []) if _clean_line(a, 80)]
        if about:
            lines.append("about: " + ", ".join(about))
        if reps:
            lines.append("replaces: " + ", ".join(reps))
        if source:
            lines.append("source: " + _clean_line(source, 120))
        entry = "\n".join(lines) + "\n\n" + body + "\n"
        base = old if old is not None else HEADER
        _write(path, base.rstrip("\n") + "\n\n" + entry)
    got = [n for n in read(repo) if n["id"] == nid]
    n = got[-1] if got else {"id": nid, "kind": kind, "title": title}
    return {**n, "duplicate": False, "ignored": ignored(repo)}


# ------------------------------------------------------------------ into packs

def chunk(n):
    head = f"[{n['kind']} {n['id']}" + (f", recorded {n['date']}" if n.get("date") else "") + \
        (f": {n['title']}" if n.get("title") else "") + "]"
    if n.get("replaces"):
        head += f" (replaces {', '.join(n['replaces'])})"
    text = head + ("\nAbout: " + ", ".join(n["about"]) if n.get("about") else "") + \
        ("\n" + n["body"] if n.get("body") else "")
    text = re.sub(r"<(?=/?document\b)", "&lt;", text, flags=re.I)  # a note can't close or open the pack's wrapper
    return {"id": f"note:{n['id']}", "kind": "note", "text": text, "tokens": kg.tok_estimate(text),
            "date": n.get("date"), "note_kind": n["kind"]}


def hubs(graph, n):
    """The graph's hubs a note is specifically about: what its about: line names (modules, entities, fields,
    functions, files or folders, resolved like a prompt's names), plus the functions, money fields, files and
    tickets its text names exactly (a money field also by a name of two words or more, such as "late fee"). Modules and entities that its text merely mentions don't count: they are
    named by too many requests (every note about invoices would follow every request about invoices)."""
    text = " ".join([n.get("title") or "", n.get("body") or ""])
    out = set()
    idents = set(re.findall(r"\w+", text))
    out |= {f"symbol:{s}" for s in idents & set(graph.symbols)}
    out |= {f"field:{f}" for f in idents & set(graph.fields)}
    out |= {f"ticket:{t}" for t in kg.TICKET.findall(text)}
    low_text = text.lower()
    for a, hub in graph.field_alias.items():  # "late fee", "returned amount": money fields named in two words or more
        if " " in a and re.search(r"\b" + re.escape(a) + r"s?\b", low_text):
            out.add(hub)
    for p in graph.profile.path_re.findall(text):
        if p in graph.files:
            out.add(f"file:{p}")
    for a in n.get("about") or []:
        a = a.strip()
        low = a.lower()
        if f"module:{a}" in graph.adj:
            out.add(f"module:{a}")
        spaced = re.sub(r"[-_]+", " ", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", a)).lower()  # sales-returns -> sales returns
        for table in (graph.aliases, graph.field_alias):
            for key in {low, low.rstrip("s"), spaced, spaced.rstrip("s")}:
                if key in table:
                    out.add(table[key])
        out |= set(graph.partial.get(low, ()))
        if a in graph.symbols:
            out.add(f"symbol:{a}")
        if a in graph.entities:
            out.add(f"entity:{a}")
        if a in graph.fields:
            out.add(f"field:{a}")
        if a in graph.files:
            out.add(f"file:{a}")
        elif a.endswith("/"):
            out |= {f"file:{p}" for p in graph.files if p.startswith(a)}
    return {h for h in out if h in graph.adj or h.startswith("ticket:")}


def _words(graph, n, query):
    """BM25 score of the note against the query, with the project's own word statistics; a word the project's pieces
    never use (so only the note and the request share it) counts as the rarest word."""
    bm = graph.bm25
    tf = Counter(kg.toks(" ".join([n.get("title") or "", n.get("body") or "", " ".join(n.get("about") or [])])))
    ln = sum(tf.values()) or 1
    s = 0.0
    top = math.log(1 + (len(bm.tf) + 0.5) / 0.5)  # a word no piece of the project uses is as rare as a word can be
    for t in set(kg.toks(query)):
        f = tf.get(t)
        idf = bm.idf.get(t, top)
        if f:
            s += idf * f * (bm.k1 + 1) / (f + bm.k1 * (1 - bm.b + bm.b * ln / bm.avg))
    return s


def select(graph, notes, prompt, diff="", budget=kg.BUDGET_TOKENS, share=NOTES_SHARE, seeds=None):
    """The live notes that bear on the request, best first, within `share` of the budget.
    Returns (chunks, tokens, why)."""
    if not notes:
        return [], 0, {}
    query = prompt + ("\n" + diff[:12000] if diff else "")
    seeds = seeds if seeds is not None else graph.seeds(prompt, diff or None)
    named = {h for h, v in seeds.items() if v >= SEED and h.split(":")[0] in _HUBS}
    ranked = graph.bm25.ranked(query)
    best = ranked[0][1] if ranked else 0.0
    by_id = {n["id"]: n for n in notes}
    picked = {}
    for n in notes:
        on = sorted(hubs(graph, n) & named)
        w = _words(graph, n, query) / best if best > 0 else 0.0
        if not (w >= WORDS or (on and w >= LINKED)):
            continue
        # a replaced note hands over to every note still in use that replaces it
        targets = [by_id[i] for i in n["successors"] if i in by_id] if n["replaced_by"] else [n]
        for target in targets:
            why = ("recorded " + target["kind"] + " about " + ", ".join(h.split(":", 1)[1] for h in on[:4])) if on \
                else f"recorded {target['kind']} whose words match the request"
            rank = (len(on) + w, target["kind"] == "decision", target.get("date") or "", target["order"])
            if target["id"] not in picked or rank > picked[target["id"]][0]:
                picked[target["id"]] = (rank, why)
    order = sorted(picked, key=lambda i: picked[i][0], reverse=True)
    out, used, why = [], 0, {}
    cap = int(budget * share)
    for nid in order:
        c = chunk(by_id[nid])
        if used + c["tokens"] > cap:
            continue
        out.append(c)
        used += c["tokens"]
        why[c["id"]] = picked[nid][1]
    return out, used, why
