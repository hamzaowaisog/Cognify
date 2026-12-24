"""Study 02: the simple project knowledge graph, wide retrieval and the context assembler.

Stdlib only, no model calls, no database. Everything is rebuilt from a git checkout of
the target repo at a cutoff commit, so a replay task never sees the change it asks for.

Pieces:
  snapshot(repo, commit)       files at the commit + commit history up to it, and the project profile (profile.py)
                               that says which files to read and how the repo is laid out
  build_corpus(...)            chunks: rules, decisions, docs, code, tests, history, memory
  Graph(corpus)                nodes (chunks + hubs: module, file, entity, symbol, ticket, scope)
                               and edges (in_file, in_module, mentions, defines, tests,
                               touches, applies_to, supersedes)
  wide_pack(...)               the control: top BM25 chunks up to the token budget
  cognify_pack(...)            the assembler: seeds -> two-hop walk -> priority -> budget
  render_pack(...)             the text the target model sees
"""
import json, math, os, re, subprocess
from collections import Counter, defaultdict

from . import profile as P

BUDGET_TOKENS = 12000
CHARS_PER_TOKEN = 4  # rough, same estimate for both packs, so the budget is fair


def tok_estimate(text):
    return max(1, len(text) // CHARS_PER_TOKEN)


# ---------------------------------------------------------------- snapshot

def _git(repo, *args, input=None):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, check=True,
                          input=input).stdout


def keep_path(path, profile):
    return profile.keep(path)


def snapshot(repo, commit, profile=None):
    """Files kept for the corpus, plus the commit log and the project profile, as of `commit`."""
    commit = _git(repo, "rev-parse", commit).strip()
    all_paths = _git(repo, "ls-tree", "-r", "--name-only", commit).splitlines()
    if profile is None:
        profile = P.Profile(all_paths, P._git_paths_reader(repo, commit))
    paths = [p for p in all_paths if profile.keep(p)]
    files = {}
    batch = "".join(f"{commit}:{p}\n" for p in paths)
    raw = subprocess.run(["git", "-C", repo, "cat-file", "--batch"], input=batch.encode(), capture_output=True,
                         check=True).stdout
    i = 0
    for p in paths:
        nl = raw.index(b"\n", i)
        header = raw[i:nl].decode().split()
        size = int(header[2])
        body = raw[nl + 1: nl + 1 + size]
        i = nl + 1 + size + 1
        if size > 200_000:
            continue
        files[p] = body.decode("utf-8", errors="replace")
    log = []
    fmt = "%x1e%H%x1f%P%x1f%aI%x1f%s%x1f%b"
    out = _git(repo, "log", commit, f"--format={fmt}", "--name-only")
    for rec in out.split("\x1e")[1:]:
        parts = rec.split("\x1f")
        sha, parents, date, subject = parts[0], parts[1], parts[2], parts[3]
        body_and_files = parts[4] if len(parts) > 4 else ""
        lines = body_and_files.strip("\n").split("\n")
        changed = [l for l in lines if l and "/" in l and " " not in l and profile.keep(l)]
        body = "\n".join(l for l in lines if l not in changed).strip()
        log.append({"sha": sha, "parents": parents.split(), "date": date, "subject": subject, "body": body,
                    "files": changed})
    date = _git(repo, "show", "-s", "--format=%aI", commit).strip()
    return {"commit": commit, "date": date, "files": files, "log": log, "profile": profile}


# ---------------------------------------------------------------- corpus

TICKET = re.compile(r"\b([A-Z][A-Z0-9]+-\d+)\b")
DATE_IN_NAME = re.compile(r"(\d{4}-\d{2}-\d{2})")


def _kind_for(path, profile):
    return profile.kind(path)


def _split_markdown(text, max_chars=3200):
    """Split by ## / ### headings; long sections are cut at paragraph breaks."""
    lines = text.split("\n")
    title = next((l.lstrip("# ").strip() for l in lines if l.startswith("#")), "")
    sections, cur, head = [], [], "intro"
    for l in lines:
        if re.match(r"^#{2,3} ", l) and cur:
            sections.append((head, "\n".join(cur)))
            cur, head = [], l.lstrip("# ").strip()
        elif re.match(r"^#{2,3} ", l):
            head = l.lstrip("# ").strip()
        cur.append(l)
    if cur:
        sections.append((head, "\n".join(cur)))
    out = []
    for head, body in sections:
        body = body.strip()
        if not body:
            continue
        while len(body) > max_chars:
            cut = body.rfind("\n\n", 0, max_chars)
            cut = cut if cut > max_chars // 3 else max_chars
            out.append((head, body[:cut].strip()))
            body = body[cut:].strip()
        out.append((head, body))
    return title, out


_BOUNDARY = re.compile(r"^(export |async |function |class |const |describe\(|  (async |private |public |protected |static )?[a-zA-Z_]\w*\(.*\)[^;]*\{\s*$|  it\(|  test\()")
_PY_BOUNDARY = re.compile(r"^(def |async def |class |@|    def |    async def |    @)")


def _split_code(text, target_lines=70, max_lines=120, boundary=_BOUNDARY):
    lines = text.split("\n")
    chunks, start = [], 0
    while start < len(lines):
        end = min(len(lines), start + target_lines)
        if end < len(lines):
            j = end
            while j < min(len(lines), start + max_lines) and not boundary.match(lines[j]):
                j += 1
            end = j if j < min(len(lines), start + max_lines) else min(len(lines), start + max_lines)
        chunks.append((start + 1, "\n".join(lines[start:end]).strip()))
        start = end
    return [(s, c) for s, c in chunks if c]


def load_prs(cache_path):
    if cache_path and os.path.exists(cache_path):
        return json.load(open(cache_path, encoding="utf-8"))
    return []


def load_memory(path):
    """The memory notes file: '## ' sections or '- ' bullets; HTML comments are ignored."""
    if not path or not os.path.exists(path):
        return []
    text = re.sub(r"<!--.*?-->", "", open(path, encoding="utf-8").read(), flags=re.S)
    notes = []
    _, secs = _split_markdown(text, max_chars=1600)
    for head, body in secs:
        if len(re.sub(r"[#\s-]", "", body)) > 20:
            notes.append((head, body))
    return notes


def build_corpus(snap, prs=(), memory_path=None):
    chunks = []
    profile = snap.get("profile") or P.from_files(snap["files"])

    def add(kind, cid, text, **meta):
        chunks.append({"id": cid, "kind": kind, "text": text, "tokens": tok_estimate(text), **meta})

    for path, text in sorted(snap["files"].items()):
        kind = profile.kind(path)
        m = DATE_IN_NAME.search(path)
        date = m.group(1) if m else None
        if path.endswith(".md") or path == "docs/protected-paths" or path.endswith("CODEOWNERS"):
            title, secs = _split_markdown(text)
            for i, (head, body) in enumerate(secs):
                add(kind, f"{path}#{i}", f"[{path}] {title} > {head}\n{body}" if i else f"[{path}]\n{body}",
                    path=path, section=head, title=title, date=date)
        else:
            for start, body in _split_code(text, boundary=_PY_BOUNDARY if path.endswith(".py") else _BOUNDARY):
                add(kind, f"{path}:{start}", f"[{path}:{start}]\n{body}", path=path, date=date)

    # history: one chunk per merged PR (its own commits) and per ticket; plus lone commits
    cutoff = snap["date"]
    merged = [c for c in snap["log"] if len(c["parents"]) > 1]
    by_pr_number = {}
    for c in merged:
        m = re.search(r"Merge pull request #(\d+)", c["subject"])
        if m:
            by_pr_number[int(m.group(1))] = c
    ticket_commits = defaultdict(list)
    for c in snap["log"]:
        for t in sorted(set(TICKET.findall(c["subject"] + " " + c["body"]))):
            ticket_commits[t].append(c)
    for t, cs in ticket_commits.items():
        files = sorted({f for c in cs for f in c["files"]})
        lines = "\n".join(f"- {c['date'][:10]} {c['subject']}" for c in sorted(cs, key=lambda c: c["date"]))
        add("history", f"ticket:{t}", f"[history: ticket {t}]\nCommits:\n{lines}\nFiles touched: {', '.join(files[:40])}",
            ticket=t, files=files, date=max(c["date"] for c in cs)[:10])
    for pr in prs:
        if not pr.get("merged_at") or pr["merged_at"] > _utc(cutoff):
            continue  # not merged as of the cutoff: unknown to the project then
        t = TICKET.findall(pr["title"] + " " + (pr.get("body") or ""))
        body = (pr.get("body") or "").strip()
        if body:
            add("decision", f"pr:{pr['number']}",
                f"[pull request #{pr['number']}: {pr['title']} (merged {pr['merged_at'][:10]})]\n{body}",
                ticket=t[0] if t else None, date=pr["merged_at"][:10], pr=pr["number"])
        threads = defaultdict(list)
        for cm in pr.get("comments", []):
            threads[cm.get("in_reply_to") or cm["id"]].append(cm)
        for root, cms in threads.items():
            cms = sorted(cms, key=lambda c: c["created_at"])
            path = cms[0].get("path") or ""
            text = "\n\n".join(("Reviewer: " if i == 0 else "Reply: ") + c["body"].strip() for i, c in enumerate(cms))
            add("decision", f"review:{pr['number']}:{root}",
                f"[review on pull request #{pr['number']} ({pr['title']}), file {path}]\n{text}",
                path=path or None, ticket=t[0] if t else None, date=pr["merged_at"][:10], pr=pr["number"])

    for i, (head, body) in enumerate(load_memory(memory_path)):
        add("memory", f"memory#{i}", f"[memory note: {head}]\n{body}", section=head)
    return chunks


def _utc(iso):
    """'2026-11-25T23:30:07+05:00' -> '2026-11-25T18:30:07Z' for comparison with GitHub times."""
    from datetime import datetime, timezone
    if iso.endswith("Z"):  # newer git prints UTC as Z, which Python before 3.11 can't parse
        iso = iso[:-1] + "+00:00"
    return datetime.fromisoformat(iso).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------- BM25

_TOK = re.compile(r"[A-Za-z][a-z0-9]+|[A-Z]+(?![a-z])|[0-9]+")
_STOP = set("a an the of to and or for in on is are be we our us it that this with as by at from how what which do does "
            "can if not no it's its i you your when then than so all any be been was were will would should could "
            "import export const return new from type async await".split())


def toks(s):
    """Lower-case word tokens; camelCase and kebab-case are split, and simple plurals folded."""
    out = []
    for t in _TOK.findall(s):
        t = t.lower()
        if t in _STOP or len(t) < 2:
            continue
        if len(t) > 4 and t.endswith("ies"):
            t = t[:-3] + "y"
        elif len(t) > 3 and t.endswith("s") and not t.endswith("ss"):
            t = t[:-1]
        out.append(t)
    return out


class BM25:
    def __init__(self, chunks, k1=1.2, b=0.75):
        self.chunks, self.k1, self.b = chunks, k1, b
        self.tf = [Counter(toks(c["text"])) for c in chunks]
        self.len = [sum(t.values()) for t in self.tf]
        self.avg = sum(self.len) / max(1, len(self.len))
        df = Counter(t for tf in self.tf for t in tf)
        n = len(chunks)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.post = defaultdict(list)
        for i, tf in enumerate(self.tf):
            for t in tf:
                self.post[t].append(i)

    def scores(self, query):
        q = Counter(toks(query))
        s = defaultdict(float)
        for t, qn in q.items():
            idf = self.idf.get(t)
            if idf is None:
                continue
            for i in self.post[t]:
                f = self.tf[i][t]
                s[i] += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.len[i] / self.avg))
        return s

    def ranked(self, query):
        s = self.scores(query)
        return [(self.chunks[i], v) for i, v in sorted(s.items(), key=lambda kv: -kv[1]) if v > 0]


# ---------------------------------------------------------------- graph

PRIORITY = {"rule": 1.6, "decision": 1.5, "memory": 1.4, "skill": 0.8, "doc": 1.0, "plan": 0.6, "code": 1.0,
            "test": 0.8, "history": 0.9, "workflow": 0.7}
FIRST = ("rule", "decision", "memory")
SECTION_ORDER = ["note", "rule", "decision", "memory", "doc", "plan", "skill", "workflow", "code", "test", "history"]
SECTION_TITLE = {"note": "Recorded decisions and notes", "rule": "Project rules and conventions", "decision": "Decisions and review history",
                 "memory": "Team memory", "doc": "Design docs", "plan": "Older sprint plans", "skill": "Skills",
                 "workflow": "Workflow and config", "code": "Relevant code", "test": "Relevant tests",
                 "history": "Change history"}
RULES_SHARE = 0.45  # after the always-on rules, rules/decisions/memory may take up to this share of the budget first
# The always-on rules (short, project-wide rules that apply to any change), modules, scopes and rule scopes come
# from the project profile (profile.py): graph.profile.always, .module(path), .scope(path), .rule_scopes(path).


def module_aliases(m):
    name = m.replace("pkg-", "")
    return sorted({name.replace("-", " ").replace("_", " "), name})


def entity_aliases(e):
    """CamelCase models (SaleOrder -> "sale order") and snake_case tables (expense_shares -> "expense shares",
    "expense share")."""
    words = re.sub(r"(?<!^)([A-Z])", r" \1", e).lower().replace("_", " ")
    out = [words, e.lower()]
    if e.islower() and words.endswith("s") and not words.endswith("ss") and len(words) > 3:
        if words.endswith("ies"):
            out.append(words[:-3] + "y")  # categories -> category
        elif words.endswith(("ches", "shes", "sses", "xes")):
            out.append(words[:-2])  # dishes -> dish
        else:
            out.append(words[:-1])  # votes -> vote
    return out


def symbols_of(files, profile, order=None):
    """Code names a prompt or a chunk can mention: TypeScript exports and methods, Python functions and classes.
    The first file that defines a name wins, in `order` (default: sorted, so a full build and an update agree)."""
    symbols = {}
    for p in (order if order is not None else sorted(files)):
        t = files[p]
        if profile.kind(p) == "test":
            continue
        if p.endswith((".ts", ".tsx")):
            for s in re.findall(r"export (?:async )?(?:function|class|const|type|interface|enum) (\w+)", t):
                if len(s) > 5:
                    symbols.setdefault(s, p)
            for s in re.findall(r"^  (?:async |private |public |protected )*([a-z]\w{5,})\(", t, re.M):
                if s not in ("constructor",):
                    symbols.setdefault(s, p)
        elif p.endswith(".py"):
            for s in re.findall(r"^(?:async )?(?:def|class) (\w+)", t, re.M):
                if len(s) > 5:
                    symbols.setdefault(s, p)
            for s in re.findall(r"^    (?:async )?def ([a-z]\w{5,})\(", t, re.M):
                symbols.setdefault(s, p)
    return symbols


class Graph:
    def __init__(self, chunks, files, profile=None):
        self.profile = profile or P.from_files(files)
        self.chunks = chunks
        self.by_id = {c["id"]: c for c in chunks}
        self.adj = defaultdict(lambda: defaultdict(float))
        self.bm25 = BM25(chunks)
        self.aliases = {}  # phrase -> hub node
        self._hubs(files)
        self._edges(files)

    def _edge(self, a, b, w=1.0):
        if a == b:
            return
        self.adj[a][b] = max(self.adj[a][b], w)
        self.adj[b][a] = max(self.adj[b][a], w)

    def _hubs(self, files):
        mods = sorted({m for p in files for m in [self.profile.module(p)] if m})
        for m in mods:
            for phrase in module_aliases(m):
                self.aliases[phrase] = f"module:{m}"
        self.entities = self.profile.entities(files)
        for e in self.entities:
            for a in entity_aliases(e):
                if e.islower() and a in self.aliases:
                    continue  # a SQL table named like a module (dishes): the module keeps the plural
                self.aliases[a] = f"entity:{e}"
        self.symbols = symbols_of(files, self.profile, order=list(files))  # study 02 read files in snapshot order

    def _edges(self, files):
        sym_re = re.compile(r"\b(" + "|".join(sorted(map(re.escape, self.symbols), key=len, reverse=True)) + r")\b") \
            if self.symbols else None
        path_re = self.profile.path_re
        ent_re = re.compile(r"\b(" + "|".join(self.entities) + r")\b") if self.entities else None
        base_index = defaultdict(list)
        for p in files:
            base_index[os.path.basename(p)].append(p)
        alias_items = sorted(self.aliases.items(), key=lambda kv: -len(kv[0]))
        alias_re = re.compile(r"\b(" + "|".join(re.escape(a) for a, _ in alias_items) + r")s?\b", re.I)

        for c in self.chunks:
            cid, text = c["id"], c["text"]
            p = c.get("path")
            if p and c["kind"] in ("code", "test", "workflow"):
                self._edge(cid, f"file:{p}", 1.0)
            if p:
                m = self.profile.module(p)
                if m:
                    self._edge(cid, f"module:{m}", 0.6)
                sc = self.profile.scope(p)
                if sc:
                    self._edge(cid, sc, 0.15)
            for sc in self.profile.rule_scopes(p):
                self._edge(cid, sc, 0.3)
            if c.get("ticket"):
                self._edge(cid, f"ticket:{c['ticket']}", 1.0)
            for f in c.get("files", []):
                self._edge(cid, f"file:{f}", 0.5)
            # sets are walked in sorted order: the order edges are added sets the order scores are summed in, and a
            # set's own order changes with Python's hash seed, so packs would differ from one process to the next
            for t in sorted(set(TICKET.findall(text))):
                self._edge(cid, f"ticket:{t}", 0.8)
            if sym_re:
                for s in sorted(set(sym_re.findall(text))):
                    self._edge(cid, f"symbol:{s}", 0.7)
            if ent_re:
                for e in sorted(set(ent_re.findall(text))):
                    self._edge(cid, f"entity:{e}", 0.5)
            for ref in sorted(set(path_re.findall(text))):
                targets = [ref] if ref in files else base_index.get(os.path.basename(ref), [])
                for t in targets[:3]:
                    if t != p:
                        self._edge(cid, f"file:{t}", 0.8)
            if c["kind"] in ("rule", "decision", "doc", "plan", "memory", "skill"):
                for a in sorted(set(m.lower() for m in alias_re.findall(text))):
                    hub = self.aliases.get(a) or self.aliases.get(a.rstrip("s"))
                    if hub:
                        self._edge(cid, hub, 0.4)
        # symbol defined in a file; file in module; a test covers its source file
        for s, p in self.symbols.items():
            self._edge(f"symbol:{s}", f"file:{p}", 1.0)
        for p in files:
            m = self.profile.module(p)
            if m:
                self._edge(f"file:{p}", f"module:{m}", 0.5)
            src = re.sub(r"\.(spec|test)\.(tsx?)$", r".\2", p)
            if src != p and src in files:
                self._edge(f"file:{p}", f"file:{src}", 0.8)
        # supersedes: the same heading in two dated docs of one family; the newer one wins
        fam = defaultdict(list)
        for c in self.chunks:
            if c["kind"] in ("doc", "plan") and c.get("date") and c.get("section") not in (None, "intro"):
                family = c["path"].split("/")[-2]
                fam[(family, c["section"].lower())].append(c)
        for group in fam.values():
            if len(group) > 1:
                group.sort(key=lambda c: c["date"])
                for old in group[:-1]:
                    old["superseded_by"] = group[-1]["id"]
                    self._edge(group[-1]["id"], old["id"], 0.2)

    # ------------------------------------------------------------ assembly

    def seeds(self, prompt):
        """Hub nodes named in the prompt, plus the top BM25 chunks (hybrid seeding)."""
        seeds = defaultdict(float)
        low = prompt.lower()
        for a, hub in self.aliases.items():
            if re.search(r"\b" + re.escape(a) + r"s?\b", low):
                seeds[hub] = max(seeds[hub], 1.0)
        for s in self.symbols:
            if re.search(r"\b" + re.escape(s) + r"\b", prompt):
                seeds[f"symbol:{s}"] = 1.0
        for t in TICKET.findall(prompt):
            seeds[f"ticket:{t}"] = 1.0
        ranked = self.bm25.ranked(prompt)[:25]
        if ranked:
            top = ranked[0][1]
            for c, v in ranked:
                seeds[c["id"]] = max(seeds[c["id"]], v / top)
        return seeds

    def walk(self, seeds, hops=2, decay=0.5):
        score = defaultdict(float, seeds)
        frontier = dict(seeds)
        for _ in range(hops):
            nxt = defaultdict(float)
            for n, s in frontier.items():
                nb = self.adj.get(n, {})
                if not nb:
                    continue
                share = s * decay / math.sqrt(len(nb))  # hubs with many edges spread thinner
                for m, w in nb.items():
                    nxt[m] += share * w
            for m, s in nxt.items():
                score[m] += s
            frontier = nxt
        return score


def _fill(ranked_chunks, budget):
    out, used = [], 0
    for c in ranked_chunks:
        if used + c["tokens"] > budget:
            continue
        out.append(c)
        used += c["tokens"]
        if used > budget - 200:
            break
    return out, used


def wide_pack(graph, prompt, budget=BUDGET_TOKENS):
    """Control: plain keyword retrieval over the same corpus, best first, up to the budget."""
    chunks, used = _fill([c for c, _ in graph.bm25.ranked(prompt)], budget)
    return {"chunks": chunks, "tokens": used}


def cognify_pack(graph, prompt, budget=BUDGET_TOKENS):
    """Assembler: always-on conventions, then graph-ranked chunks with rules and decisions first."""
    score = graph.walk(graph.seeds(prompt))
    always = [c for c in graph.chunks if c.get("path") in graph.profile.always]
    always_ids = {c["id"] for c in always}
    cands = []
    for cid, s in score.items():
        c = graph.by_id.get(cid)
        if not c or cid in always_ids:
            continue
        w = s * PRIORITY.get(c["kind"], 1.0)
        if c.get("superseded_by"):
            w *= 0.3
        cands.append((w, c.get("date") or "", c))
    cands.sort(key=lambda x: x[1], reverse=True)  # newest first on equal score ("newest wins")
    cands.sort(key=lambda x: -x[0])
    head, used = _fill(always, budget // 4)
    ranked = [c for _, _, c in cands]
    first, used2 = _fill([c for c in ranked if c["kind"] in FIRST], int(budget * RULES_SHARE))
    taken = {c["id"] for c in first}
    rest, used3 = _fill([c for c in ranked if c["id"] not in taken], budget - used - used2)
    return {"chunks": head + first + rest, "tokens": used + used2 + used3}


def render_pack(pack, grouped):
    """Grouped (Cognify) puts chunks under section titles in a fixed order; flat (wide) keeps rank order."""
    out = []
    if grouped:
        by = defaultdict(list)
        for c in pack["chunks"]:
            by[c["kind"]].append(c)
        for k in SECTION_ORDER:
            if by[k]:
                out.append(f"### {SECTION_TITLE[k]}")
                for c in by[k]:
                    note = " (an older version; a newer document replaces it)" if c.get("superseded_by") else ""
                    out.append(f'<document source="{c["id"]}"{note}>\n{c["text"]}\n</document>')
    else:
        for c in pack["chunks"]:
            out.append(f'<document source="{c["id"]}">\n{c["text"]}\n</document>')
    return "\n\n".join(out)


def graph_stats(graph):
    kinds = Counter(c["kind"] for c in graph.chunks)
    hubs = Counter(n.split(":")[0] for n in graph.adj if ":" in n and n.split(":")[0] in
                   ("module", "file", "entity", "symbol", "ticket", "scope"))
    edges = sum(len(v) for v in graph.adj.values()) // 2
    return {"chunks": dict(kinds), "hubs": dict(hubs), "edges": edges,
            "superseded": sum(1 for c in graph.chunks if c.get("superseded_by"))}
