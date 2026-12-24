"""Phase 3: the study 02 knowledge graph, made faster, kept current, and with the four fixes from study 02.

Stdlib only, no model calls. It reuses study 02's snapshot reader, chunker and BM25 (kg.py), so a pack built
here with every fix switched off is the same pack study 02 sent (checked by `cognify eval`).

What is new:
  ChunkFeatures      what each chunk names (identifiers, tickets, paths, money-field writes), computed once
                     per chunk text and cached, so an update only re-reads the chunks that changed
  GraphV2            same nodes and links as study 02, built from cached features (no giant regex), plus:
    fix 1 code_floor          at least 35% of the budget goes to code and tests
    fix 2 decision_relevance  a PR or review thread only goes first if it shares a file, symbol, entity
                              or ticket with the request, not just words
    fix 3 usage_edges         call sites link to the helper they call, and the code that computes a
                              Decimal field (totalAmount, returnedAmount...) links to a field hub that
                              the prompt can name ("totals"), so "fix every total" finds every site
    fix 4 diff_aware          a review pack seeds from the files and symbols the diff touches and puts
                              the code around the changed lines first
  triage(...)        rules-first bypass for prompts that need no project context
  Updater            keeps a graph current commit by commit: re-reads only changed files from git
"""
import hashlib, math, os, re, subprocess
from collections import Counter, defaultdict

from . import code as K  # M2: code units, request types, route index
from . import kg  # study 02: snapshot, corpus, BM25, helpers
from . import profile as P

FIXES = ("code_floor", "decision_relevance", "usage_edges", "diff_aware", "partial_names", "file_map")
STUDY02_FIXES = FIXES[:4]  # the four from study 02's RESULTS.md; the last two are new in Phase 3
# M2 (code.py): whole code units found by name, module and call path; a route and role-check index; the request's
# type sets the code share. They change only how a pack is put together, never the graph, so a graph built with
# V1_FIXES equals one built with FIXES, and Phase 3's frozen numbers are measured with FIXES alone.
M2_FIXES = ("code_units", "route_index", "request_type")
# M5: a project that keeps its rules in its README or a design guide (a "Security rules" section, DESIGN.md) gets
# them always on, like CLAUDE.md, instead of as plain docs ranked by keyword (profile.rule_section). Pack-time only.
M5_FIXES = ("doc_rules",)
PACK_ONLY_FIXES = M2_FIXES + M5_FIXES
V1_FIXES = FIXES + M2_FIXES + M5_FIXES
FILE_MAP_SHARE = 0.06
CODE_FLOOR = 0.35
_IDENT = re.compile(r"\w+")
_ARITH = re.compile(r"\.reduce\(|\.plus\(|\.times\(|\.mul\(|toDecimalPlaces|Math\.round|toFixed|Number\(|\s\*\s")
_TYPE_DECL = re.compile(r"^\s*(readonly\s+)?\w+[!?]?\s*:\s*(string|number|boolean|Decimal|Prisma\.\w+|bigint)\b.*;?\s*$")
_NOT_ALIAS = {"unit", "line", "item", "price", "cost", "opening", "current", "amount", "total", "quantity", "qty"}


def _sha(text):
    return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()


# ---------------------------------------------------------------- per-chunk features (cached)

class FeatureCache:
    """Features of a chunk depend only on its text, its kind and the profile's path pattern, so they are cached by
    a hash of those."""

    def __init__(self):
        self.store, self.hits, self.misses = {}, 0, 0

    def get(self, c, path_re):
        key = (c["kind"], _sha(c["text"]), path_re.pattern)
        f = self.store.get(key)
        if f is None:
            self.misses += 1
            text = c["text"]
            f = {"idents": frozenset(_IDENT.findall(text)), "tickets": frozenset(kg.TICKET.findall(text)),
                 "paths": frozenset(path_re.findall(text)), "low": text.lower() if c["kind"] in
                 ("rule", "decision", "doc", "plan", "memory", "skill") else None,
                 "toks": Counter(kg.toks(text)), "lines": text.split("\n") if c["kind"] in ("code", "test") else None}
            self.store[key] = f
        else:
            self.hits += 1
        return f


_UNITS = ("paisa", "cents", "cent", "pence", "minor")


def _field_aliases(field):
    words = re.sub(r"(?<!^)([A-Z])", r" \1", field).lower().replace("_", " ").split()
    al = {" ".join(words)}
    if len(words) >= 2 and words[-1] in _UNITS and words[-2] not in ("limit", "max", "min"):
        al.add(" ".join(words[:-1]))  # "amount paisa" -> "amount": the unit is how it's stored, not what it is
    if len(words) == 2 and words[1] in ("amount", "total") and len(words[0]) >= 4 and words[0] not in _NOT_ALIAS:
        al.add(words[0])  # "returned amount" -> "returned"
    if len(words) == 2 and words[0] == "total":
        al.add("total")  # "total amount" -> "total" (prompts say "totals")
    return al


def field_writes(f, fields):
    """Fields a code chunk assigns or computes: `totalAmount = ...` / `totalAmount: x.reduce(...)`, not type declarations."""
    out = {}
    if not f["lines"] or not fields:
        return out
    hit = f["idents"] & fields
    if not hit:
        return out
    for i, line in enumerate(f["lines"]):
        if _TYPE_DECL.match(line):
            continue
        for fld in sorted(hit):
            if re.search(r"\b" + fld + r"\s*(?:=(?!=)|:)", line):
                window = "\n".join(f["lines"][i:i + 6])
                w = 1.0 if _ARITH.search(window) else 0.5
                out[fld] = max(out.get(fld, 0), w)
    return out


# ---------------------------------------------------------------- the graph

class GraphV2:
    def __init__(self, chunks, files, fixes=FIXES, cache=None, profile=None):
        self.profile = profile or P.from_files(files)
        self.chunks, self.files = chunks, files
        self.fixes = set(fixes)
        self.cache = cache or FeatureCache()
        self.by_id = {c["id"]: c for c in chunks}
        self.feat = {c["id"]: self.cache.get(c, self.profile.path_re) for c in chunks}
        self.adj = defaultdict(lambda: defaultdict(float))
        self.bm25 = _BM25Cached(chunks, self.feat)
        self.aliases = {}
        self._hubs()
        self._edges()

    def __getstate__(self):  # so a built graph can be saved and loaded (the Claude Code tools cache it per commit)
        d = self.__dict__.copy()
        d["adj"] = {k: dict(v) for k, v in self.adj.items()}
        d["cache"] = None
        return d

    def __setstate__(self, d):
        adj = d.pop("adj")
        self.__dict__.update(d)
        self.adj = defaultdict(lambda: defaultdict(float))
        for k, v in adj.items():
            self.adj[k].update(v)
        self.cache = FeatureCache()

    # same helper names as kg.Graph so kg.render_pack and kg.graph_stats work unchanged
    def _edge(self, a, b, w=1.0):
        if a == b:
            return
        if w > self.adj[a][b]:
            self.adj[a][b] = w
            self.adj[b][a] = w

    def _hubs(self):
        files = self.files
        mods = sorted({m for p in files for m in [self.profile.module(p)] if m})
        for m in mods:
            for phrase in kg.module_aliases(m):
                self.aliases[phrase] = f"module:{m}"
        self.entities = self.profile.entities(files)
        for e in self.entities:
            for a in kg.entity_aliases(e):
                if e.islower() and a in self.aliases:
                    continue  # a SQL table named like a module (dishes): the module keeps the plural
                self.aliases[a] = f"entity:{e}"
        self.partial = defaultdict(set)  # "returns" -> sales-returns and purchase-returns modules (fix 5)
        if "partial_names" in self.fixes:
            for m in mods:
                words = m.replace("pkg-", "").replace("_", "-").split("-")
                if len(words) > 1 and len(words[-1]) >= 5:
                    self.partial[words[-1]].add(f"module:{m}")
            for e in self.entities:
                words = re.sub(r"(?<!^)([A-Z])", r" \1", e).lower().replace("_", " ").split()
                if len(words) > 1 and len(words[-1]) >= 5 and words[-1] not in ("item", "items", "entry"):
                    self.partial[words[-1]].add(f"entity:{e}")
            for a in list(self.partial):
                if a in self.aliases:
                    del self.partial[a]
        self.fields = self.profile.money_fields(files) if "usage_edges" in self.fixes else set()
        self.field_alias = {}
        for fld in sorted(self.fields):
            for a in _field_aliases(fld):
                self.field_alias.setdefault(a, f"field:{fld}")
        self.symbols = kg.symbols_of(files, self.profile)

    def _edges(self):
        files = self.files
        symset, entset = set(self.symbols), set(self.entities)
        base_index = defaultdict(list)
        for p in sorted(files):  # sorted, so "the first three files with this name" never depends on read order
            base_index[os.path.basename(p)].append(p)
        alias_items = sorted(self.aliases.items(), key=lambda kv: -len(kv[0]))
        alias_re = re.compile(r"\b(" + "|".join(re.escape(a) for a, _ in alias_items) + r")s?\b", re.I)
        usage = "usage_edges" in self.fixes
        self.calls = defaultdict(set)  # symbol -> chunk ids that call it (fix 3)
        for c in self.chunks:
            cid, f = c["id"], self.feat[c["id"]]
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
            for fl in c.get("files", []):
                self._edge(cid, f"file:{fl}", 0.5)
            # sets in sorted order, so edges (and so score sums) never depend on Python's hash seed
            for t in sorted(f["tickets"]):
                self._edge(cid, f"ticket:{t}", 0.8)
            for s in sorted(f["idents"] & symset):
                w = 0.7
                if usage and c["kind"] == "code" and self.symbols[s] != p and (s + "(") in c["text"]:
                    w = 1.0  # a call site, not just a mention
                    self.calls[s].add(cid)
                self._edge(cid, f"symbol:{s}", w)
            for e in sorted(f["idents"] & entset):
                self._edge(cid, f"entity:{e}", 0.5)
            for ref in sorted(f["paths"]):
                targets = [ref] if ref in files else base_index.get(os.path.basename(ref), [])
                for t in targets[:3]:
                    if t != p:
                        self._edge(cid, f"file:{t}", 0.8)
            if f["low"] is not None:
                for a in sorted(set(m.lower() for m in alias_re.findall(c["text"]))):
                    hub = self.aliases.get(a) or self.aliases.get(a.rstrip("s"))
                    if hub:
                        self._edge(cid, hub, 0.4)
            if usage and c["kind"] == "code":
                for fld, w in field_writes(f, self.fields).items():
                    self._edge(cid, f"field:{fld}", w)
        for s, p in self.symbols.items():
            self._edge(f"symbol:{s}", f"file:{p}", 1.0)
        for p in files:
            m = self.profile.module(p)
            if m:
                self._edge(f"file:{p}", f"module:{m}", 0.5)
            src = re.sub(r"\.(spec|test)\.(tsx?)$", r".\2", p)
            if src == p and p.endswith(".py"):  # tests/test_kg.py or kg_test.py -> any kg.py, nested or at the root
                m2 = re.match(r"(?:.*/)?(?:test_(\w+)|(\w+)_test)\.py$", p)
                if m2:
                    name = (m2.group(1) or m2.group(2)) + ".py"
                    src = next((q for q in sorted(files) if (q == name or q.endswith("/" + name)) and q != p), p)
            if src != p and src in files:
                self._edge(f"file:{p}", f"file:{src}", 0.8)
        fam = defaultdict(list)
        for c in self.chunks:
            c.pop("superseded_by", None)
            if c["kind"] in ("doc", "plan") and c.get("date") and c.get("section") not in (None, "intro"):
                family = c["path"].split("/")[-2]
                fam[(family, c["section"].lower())].append(c)
        for group in fam.values():
            if len(group) > 1:
                group.sort(key=lambda c: c["date"])
                for old in group[:-1]:
                    old["superseded_by"] = group[-1]["id"]
                    self._edge(group[-1]["id"], old["id"], 0.2)

    # ------------------------------------------------------------ seeding and walking

    def seeds(self, prompt, diff=None):
        seeds = defaultdict(float)
        query = prompt + ("\n" + diff[:12000] if diff else "")  # as in study 02, names count in the diff too
        low = query.lower()
        for a, hub in self.aliases.items():
            if re.search(r"\b" + re.escape(a) + r"s?\b", low):
                seeds[hub] = max(seeds[hub], 1.0)
        for a, hub in self.field_alias.items():
            if re.search(r"\b" + re.escape(a) + r"s?\b", low):
                seeds[hub] = max(seeds[hub], 1.0)
        for a, hubs in self.partial.items():
            if re.search(r"\b" + re.escape(a) + r"s?\b", low):
                for hub in sorted(hubs):
                    seeds[hub] = max(seeds[hub], 0.7)
        pids = set(_IDENT.findall(query))
        for s in sorted(pids & set(self.symbols)):
            seeds[f"symbol:{s}"] = 1.0
        for t in kg.TICKET.findall(query):
            seeds[f"ticket:{t}"] = 1.0
        ranked = self.bm25.ranked(query)[:25]
        if ranked:
            top = ranked[0][1]
            for c, v in ranked:
                seeds[c["id"]] = max(seeds[c["id"]], v / top)
        if "usage_edges" in self.fixes:
            # a field the prompt names ("totals") pulls in the code that computes it, undiluted by the hub's size
            for hub in [h for h, v in list(seeds.items()) if h.startswith("field:") and v >= 1.0]:
                for cid, w in self.adj[hub].items():
                    if w >= 1.0:
                        seeds[cid] = max(seeds[cid], 0.8)
        if diff and "diff_aware" in self.fixes:
            d = parse_diff(diff)
            for path, ranges in d["files"].items():
                if f"file:{path}" in self.adj:
                    seeds[f"file:{path}"] = max(seeds[f"file:{path}"], 1.0)
                for cid in self.chunks_at(path, ranges):
                    seeds[cid] = max(seeds[cid], 1.0)
            for s in sorted(d["idents"] & set(self.symbols)):
                seeds[f"symbol:{s}"] = max(seeds[f"symbol:{s}"], 0.8)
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
                share = s * decay / math.sqrt(len(nb))
                for m, w in nb.items():
                    nxt[m] += share * w
            for m, s in nxt.items():
                score[m] += s
            frontier = nxt
        return score

    def chunks_at(self, path, ranges):
        """Code chunks of `path` (as of this graph's commit) that overlap any (start, end) line range."""
        out = []
        cs = sorted((c for c in self.chunks if c.get("path") == path and ":" in c["id"]),
                    key=lambda c: int(c["id"].rsplit(":", 1)[1]))
        for i, c in enumerate(cs):
            start = int(c["id"].rsplit(":", 1)[1])
            end = int(cs[i + 1]["id"].rsplit(":", 1)[1]) - 1 if i + 1 < len(cs) else 10 ** 9
            if any(a <= end and b >= start for a, b in ranges):
                out.append(c["id"])
        return out

    def _anchors(self, seeds, score):
        """What the request itself names: modules, entities, money fields, symbols, tickets and files named in the
        prompt or touched by its diff. Used by fix 2. (Files of code the walk pulled in are not anchors: in
        study 02 that made big shared files like a large service file vouch for every decision.)"""
        return {n for n, v in seeds.items() if v >= 1.0 and n.split(":")[0] in
                ("module", "file", "symbol", "entity", "ticket", "field")}

    def decision_relevance(self, prompt, seeds):
        """Fix 2: a decision goes first only if it is about the request: it links to something the request names,
        or its own words match the prompt nearly as well as the best-matching decision does (60%)."""
        anchors = self._anchors(seeds, None)
        dec = [c for c in self.chunks if c["kind"] == "decision"]
        kw = self.bm25.scores(prompt)
        idx = {c["id"]: i for i, c in enumerate(self.chunks)}
        best = max((kw.get(idx[c["id"]], 0) for c in dec), default=0)
        rel = {}
        for c in dec:
            linked = any(n in anchors for n in self.adj[c["id"]] if n.split(":")[0] in
                         ("module", "file", "symbol", "entity", "ticket", "field"))
            words = best > 0 and kw.get(idx[c["id"]], 0) >= 0.3 * best
            rel[c["id"]] = linked or words
        return rel


def parse_diff(diff):
    """Files a unified diff touches, with the old-side line ranges of each hunk, and identifiers on changed lines."""
    files, idents, cur = defaultdict(list), set(), None
    for line in diff.split("\n"):
        if line.startswith("--- "):
            p = line[4:].strip()
            cur = p[2:] if p.startswith("a/") else None
        elif line.startswith("+++ ") and cur is None:
            p = line[4:].strip()
            cur = p[2:] if p.startswith("b/") else None
        elif line.startswith("@@") and cur:
            m = re.match(r"@@ -(\d+)(?:,(\d+))? ", line)
            if m:
                a, n = int(m.group(1)), int(m.group(2) or 1)
                files[cur].append((a, a + max(n, 1) - 1))
        elif line[:1] in "+-" and not line.startswith(("+++", "---")):
            idents |= set(_IDENT.findall(line[1:]))
    return {"files": dict(files), "idents": idents}


class _BM25Cached(kg.BM25):
    """kg.BM25 with token counts taken from the feature cache (same numbers, no re-tokenising)."""

    def __init__(self, chunks, feat, k1=1.2, b=0.75):
        self.chunks, self.k1, self.b = chunks, k1, b
        self.tf = [feat[c["id"]]["toks"] for c in chunks]
        self.len = [sum(t.values()) for t in self.tf]
        self.avg = sum(self.len) / max(1, len(self.len))
        df = Counter(t for tf in self.tf for t in tf)
        n = len(chunks)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.post = defaultdict(list)
        for i, tf in enumerate(self.tf):
            for t in tf:
                self.post[t].append(i)


# ---------------------------------------------------------------- packs

def wide_pack(graph, prompt, diff="", budget=kg.BUDGET_TOKENS):
    query = prompt + ("\n" + diff[:12000] if diff else "")
    chunks, used = kg._fill([c for c, _ in graph.bm25.ranked(query)], budget)
    return {"chunks": chunks, "tokens": used}


def cognify_pack(graph, prompt, diff="", budget=kg.BUDGET_TOKENS, trace=False, exclude=(), code_floor=None,
                 map_share=None, notes=None):
    """The pack for a request. With no notes this is _pack below exactly. M3: recorded decisions and notes (notes.py)
    that bear on the request go first, within their own share of the budget, and the rest of the pack is put
    together as before from what is left."""
    if not notes:
        return _pack(graph, prompt, diff, budget, trace, exclude, code_floor, map_share)
    from . import notes as N
    picked, used, why = N.select(graph, notes, prompt, diff, budget)
    out = _pack(graph, prompt, diff, budget - used, trace, exclude, code_floor, map_share)
    out["chunks"] = picked + out["chunks"]
    out["tokens"] += used
    if trace:
        out["trace"] = [{"id": c["id"], "kind": c["kind"], "tokens": c["tokens"], "why": why[c["id"]], "score": None}
                        for c in picked] + out["trace"]
    return out


def _pack(graph, prompt, diff="", budget=kg.BUDGET_TOKENS, trace=False, exclude=(), code_floor=None, map_share=None):
    """With no fixes on, this is study 02's assembler exactly. Each fix changes one step.

    exclude: path prefixes to leave out (Claude Code already loads CLAUDE.md and .claude/rules by itself).
    code_floor, map_share: override the shares of the budget for code and for the file map."""
    fx = graph.fixes
    CODE_FLOOR_ = CODE_FLOOR if code_floor is None else code_floor
    MAP_SHARE_ = FILE_MAP_SHARE if map_share is None else map_share
    seeds = graph.seeds(prompt, diff or None)
    score = graph.walk(seeds)
    if exclude:
        for cid in [cid for cid in score if (graph.by_id.get(cid) or {}).get("path", "") and
                    str(graph.by_id[cid].get("path")).startswith(tuple(exclude))]:
            del score[cid]
    always = [c for c in graph.chunks if c.get("path") in graph.profile.always
              and not str(c.get("path")).startswith(tuple(exclude))]
    if "doc_rules" in fx:
        # rule sections of the README and design guides, after the rule files, the ones the request reached first
        have = {c["id"] for c in always}
        extra = [c for c in doc_rule_chunks(graph) if c["id"] not in have
                 and not str(c.get("path")).startswith(tuple(exclude))]
        extra.sort(key=lambda c: (-score.get(c["id"], 0), c["id"]))
        always += [dict(c, kind="rule") for c in extra]
    always_ids = {c["id"] for c in always}
    why = {}

    if "usage_edges" in fx:
        # sibling call sites: when a strong code chunk calls a helper, the helper's other callers come too
        # only from code the request reached directly (named, computed field, diff), not from keyword noise
        top_code = sorted((c for c in graph.chunks if c["kind"] == "code" and seeds.get(c["id"], 0) >= 0.8),
                          key=lambda c: -score[c["id"]])[:10]
        boost = defaultdict(float)
        for c in top_code:
            for s, callers in graph.calls.items():
                # helpers are functions (lower-case names); classes such as modules and DTOs are everywhere
                if s[0].islower() and c["id"] in callers and len(callers) <= 40:
                    for o in sorted(callers):
                        if o != c["id"]:
                            boost[o] = max(boost[o], 0.5 * score[c["id"]])
        for o, v in boost.items():
            if v > score.get(o, 0):
                why[o] = "calls the same helper"
            score[o] = max(score.get(o, 0), v)

    relevant = graph.decision_relevance(prompt, seeds) if "decision_relevance" in fx else None
    changed = set()
    if diff and "diff_aware" in fx:
        for path, ranges in parse_diff(diff)["files"].items():
            changed |= set(graph.chunks_at(path, ranges))

    cands = []
    for cid, s in score.items():
        c = graph.by_id.get(cid)
        if not c or cid in always_ids:
            continue
        w = s * kg.PRIORITY.get(c["kind"], 1.0)
        if c.get("superseded_by"):
            w *= 0.3
        off_topic = False
        if relevant is not None and c["kind"] == "decision" and not relevant.get(cid, True):
            w *= 0.3
            off_topic = True
            why[cid] = "decision not about what the request names: pushed down"
        if cid in changed:
            w = w * 3 + 10
            why[cid] = "code around the diff's changed lines"
        cands.append((w, c.get("date") or "", c, off_topic))
    cands.sort(key=lambda x: x[1], reverse=True)
    cands.sort(key=lambda x: -x[0])

    head, used = kg._fill(always, budget // 4)
    ranked = [c for _, _, c, _ in cands]
    first_pool = [c for _, _, c, off in cands if c["kind"] in kg.FIRST and not off]
    if "code_units" in fx:
        chunks, total = _v1_assemble(graph, prompt, diff, budget, seeds, score, ranked, first_pool, head, used, changed,
                                     why, CODE_FLOOR_, MAP_SHARE_, exclude)
    elif "code_floor" in fx:
        reserve = int(budget * CODE_FLOOR_) + (int(budget * MAP_SHARE_) if "file_map" in fx else 0)
        cap = min(int(budget * kg.RULES_SHARE), budget - used - reserve)
        first, used2 = kg._fill(first_pool, max(0, cap))
        taken = {c["id"] for c in first}
        # the floor favours breadth (at most two chunks per file) and source code over tests (tests get the last
        # third), so more of the files a change touches get in
        per_file, pool = Counter(), {"code": [], "test": []}
        for c in ranked:
            if c["kind"] in ("code", "test") and c["id"] not in taken:
                if per_file[c.get("path")] < 2 or c["id"] in changed:
                    per_file[c.get("path")] += 1
                    pool[c["kind"]].append(c)
        floor = int(budget * CODE_FLOOR_)
        code_d, ud = kg._fill([c for c in ranked if c["id"] in changed and c["id"] not in taken], floor)  # diff first
        got = {c["id"] for c in code_d}
        code_a, ua = kg._fill([c for c in pool["code"] if c["id"] not in got], max(0, floor * 2 // 3 - ud))
        code_b, ub = kg._fill([c for c in pool["test"] if c["id"] not in got], max(0, floor - ud - ua))
        code, used_c = code_d + code_a + code_b, ud + ua + ub
        taken |= {c["id"] for c in code}
        fmap, used_m = [], 0
        if "file_map" in fx:
            have = {c.get("path") for c in head + first + code}
            fmap, used_m = file_map(graph, score, int(budget * MAP_SHARE_), skip=have)
        rest, used3 = kg._fill([c for c in ranked if c["id"] not in taken], budget - used - used2 - used_c - used_m)
        chunks = head + first + code + fmap + rest
        total = used + used2 + used_c + used_m + used3
    else:
        first, used2 = kg._fill(first_pool, int(budget * kg.RULES_SHARE))
        taken = {c["id"] for c in first}
        rest, used3 = kg._fill([c for c in ranked if c["id"] not in taken], budget - used - used2)
        chunks = head + first + rest
        total = used + used2 + used3
    out = {"chunks": chunks, "tokens": total}
    if trace:
        out["trace"] = [{"id": c["id"], "kind": c["kind"], "tokens": c["tokens"],
                         "why": "always-on project rule" if c["id"] in always_ids else why.get(
                             c["id"], "named in the request" if seeds.get(c["id"], 0) >= 1.0 else "linked to the request"),
                         "score": round(score.get(c["id"], 0), 3)} for c in chunks]
    return out


def _v1_assemble(graph, prompt, diff, budget, seeds, score, ranked, first_pool, head, used, changed, why,
                 code_floor, map_share, exclude):
    """M2's assembly. The request's type sets the code share; the code share is filled with the diff's changed
    code, then a route and role-check index, then whole code units (code.find), then Phase 3's chunks; rules and
    decisions get what is left up to their cap. Returns (chunks, tokens)."""
    fx = graph.fixes
    rtype = K.request_type(prompt, diff) if "request_type" in fx else "question"
    share = max(code_floor, K.CODE_SHARE[rtype]) if "request_type" in fx else max(code_floor, 0.5)
    reserve = int(budget * share) + (int(budget * map_share) if "file_map" in fx else 0)
    cap = min(int(budget * kg.RULES_SHARE), budget - used - reserve)
    first, used2 = kg._fill(first_pool, max(0, cap))
    taken = {c["id"] for c in first}
    map_budget = int(budget * map_share) if "file_map" in fx else 0
    code_budget = min(int(budget * share), max(0, budget - used - used2 - map_budget))
    pieces, used_c = [], 0
    covered = defaultdict(list)  # path -> line ranges already in the pack

    def add(c):
        nonlocal used_c
        if used_c + c["tokens"] > code_budget:
            return False
        pieces.append(c)
        used_c += c["tokens"]
        taken.add(c["id"])
        if c.get("lines"):
            covered[c["path"]].append(c["lines"])
        elif c.get("path") and ":" in c["id"]:
            covered[c["path"]].append(_chunk_range(graph, c))
        return True

    # 1. the diff's changed code: each changed source line's whole method or function where it is short enough,
    # else a window around the change; tests get a tighter window, after the source
    if diff:
        for piece in K.diff_pieces(graph, diff, exclude, max_lines=max(30, min(160, budget // 75))):
            if not any(a <= piece["lines"][0] and piece["lines"][1] <= b for a, b in covered.get(piece["path"], [])):
                if add(piece):
                    why[piece["id"]] = piece["why"]
    # 2. routes and the roles they allow (who can..., and a new field's endpoints)
    if "route_index" in fx and rtype in ("permission", "feature"):
        r = K.route_index(graph, prompt, seeds, rtype, int(budget * 0.06))
        if r and add(r):
            why[r["id"]] = "routes and role checks of the modules the request names"
    # 3. whole code units that answer the request
    max_lines = max(30, min(160, budget // 75))
    units_budget = int(code_budget * (0.8 if rtype != "review" else 0.5))
    found = K.find(graph, prompt, seeds, score, rtype, diff)
    for u, s_, reason in found:
        if exclude and str(u["path"]).startswith(tuple(exclude)):
            continue
        if any(a <= u["start"] and u["end"] <= b for a, b in covered.get(u["path"], [])):
            continue  # already in the pack inside a bigger piece
        piece = K.unit_piece(u, reason, max_lines)
        if used_c + piece["tokens"] > units_budget:
            continue
        if add(piece):
            why[piece["id"]] = reason
    # 4. Phase 3's chunks fill what is left of the code share (at most two per file, source before tests)
    per_file = Counter()
    for kind in ("code", "test"):
        for c in ranked:
            if c["kind"] != kind or c["id"] in taken or per_file[c.get("path")] >= 2:
                continue
            a, b = _chunk_range(graph, c)
            if any(x <= a and b <= y or (x <= a <= y and b - y < 15) for x, y in covered.get(c.get("path"), [])):
                continue  # mostly in the pack already as a code unit
            per_file[c.get("path")] += 1
            add(c)
    fmap, used_m = [], 0
    if "file_map" in fx:
        have = {c.get("path") for c in head + first + pieces}
        fmap, used_m = file_map(graph, score, map_budget, skip=have)
    rest, used3 = kg._fill([c for c in ranked if c["id"] not in taken], budget - used - used2 - used_c - used_m)
    return head + first + pieces + fmap + rest, used + used2 + used_c + used_m + used3


def doc_rule_chunks(graph):
    """Doc chunks that are project rules by their place and heading (profile.rule_section), in corpus order."""
    got = graph.__dict__.get("_doc_rules")
    if got is None:
        got = [c for c in graph.chunks if c["kind"] == "doc" and c.get("path")
               and graph.profile.rule_section(c["path"], c.get("section") or "")]
        graph.__dict__["_doc_rules"] = got
    return got


def _chunk_range(graph, c):
    """Lines a corpus chunk covers: from its start to the line before the next chunk of the same file."""
    rng = getattr(graph, "_chunk_ranges", None)
    if rng is None:
        rng = {}
        by = defaultdict(list)
        for x in graph.chunks:
            tail = x["id"].rsplit(":", 1)[-1]
            if x.get("path") and ":" in x["id"] and tail.isdigit():
                by[x["path"]].append((int(tail), x["id"]))
        for p, xs in by.items():
            xs.sort()
            for i, (st, cid) in enumerate(xs):
                rng[cid] = (st, xs[i + 1][0] - 1 if i + 1 < len(xs) else 10 ** 9)
        graph._chunk_ranges = rng
    return rng.get(c["id"], (0, -1))


def file_map(graph, score, budget, skip=()):
    """Fix 6 (new in Phase 3): a compact map of the best-scoring source files that didn't fit as code, with the
    functions and methods each defines and their line numbers, so the model knows every place a change may touch
    without spending the budget on whole chunks."""
    best = defaultdict(float)
    for c in graph.chunks:
        if c["kind"] == "code" and (c.get("path") or "").endswith((".ts", ".tsx", ".py")) and score.get(c["id"]):
            best[c["path"]] = max(best[c["path"]], score[c["id"]])
    lines, used, files = [], 0, []
    for path in sorted(best, key=lambda p: -best[p]):
        if path in skip:
            continue
        defs = _outline(graph.files.get(path, ""), python=path.endswith(".py"))
        if not defs:
            continue
        line = f"- {path}: " + ", ".join(f"{n} ({ln})" for n, ln in defs[:8])
        t = kg.tok_estimate(line)
        if used + t > budget:
            break
        lines.append(line)
        files.append(path)
        used += t
    if not lines:
        return [], 0
    text = ("[file map: other files related to the request, with the functions each defines and their line]\n"
            + "\n".join(lines))
    return [{"id": "file-map", "kind": "code", "text": text, "tokens": kg.tok_estimate(text), "files": files,
             "path": None}], kg.tok_estimate(text)


_DEF = re.compile(r"^(?:export (?:async )?(?:function|class|const) (\w+)|  (?:async |private |public |protected |static )*"
                  r"([a-z]\w{3,})\([^;]*\)[^;]*\{\s*$)")


_PY_DEF = re.compile(r"^(?:(?:async )?(?:def|class) (\w+)|    (?:async )?def ([a-z]\w{3,})\()")


def _outline(text, python=False):
    out = []
    rx = _PY_DEF if python else _DEF
    for i, line in enumerate(text.split("\n"), 1):
        m = rx.match(line)
        if m:
            name = m.group(1) or m.group(2)
            if name not in ("constructor", "if", "for", "while", "switch", "catch"):
                out.append((name, i))
    return out


# ---------------------------------------------------------------- triage

def triage(graph, prompt):
    """Rules first, no model call. Returns (needs_context, reason).

    A prompt needs project context if it names something the graph knows (a module, entity, money field,
    ticket, file, or a code symbol that isn't a plain English word), or uses a project word: a word that the
    project's own docs, rules and decisions use, that is rare in general code (Python's standard library is
    the yardstick), and that isn't the name of a tool the project depends on (react, jest, typescript...)."""
    low = prompt.lower()
    names = [hub for a, hub in list(graph.aliases.items()) + list(graph.field_alias.items())
             if re.search(r"\b" + re.escape(a) + r"s?\b", low)]
    names += [f"symbol:{s}" for s in set(_IDENT.findall(prompt)) & set(graph.symbols)
              if re.search(r"[A-Z_]", s) or len(s) >= 10]
    names += [f"ticket:{t}" for t in kg.TICKET.findall(prompt)]
    names += [f"file:{p}" for p in graph.profile.path_re.findall(prompt)]
    names += [f"topic:{t}" for t in doc_topics(graph) if re.search(r"\b" + re.escape(t) + r"s?\b", low)]
    if names:
        return True, f"names {sorted(set(names))[:4]}"
    words = project_words(graph, prompt)
    if words:
        return True, f"project words {words[:5]}"
    return False, "no project names or project words"


def doc_topics(graph):
    """Topic phrases from the project's own design docs, read off their file names:
    docs/specs/2026-01-01-guest-checkout-design.md -> "guest checkout"."""
    if not hasattr(graph, "_topics"):
        tops = set()
        for p in graph.files:
            if p.startswith("docs/") and p.endswith(".md"):
                slug = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", os.path.basename(p)[:-3])
                words = [w for w in slug.split("-") if w not in ("design", "plan", "spec", "notes", "and")
                         and not re.match(r"^(sprint|v)?\d+$", w)]
                if 2 <= len(words) <= 3:
                    tops.add(" ".join(words))
        graph._topics = sorted(tops)
    return graph._topics


def project_words(graph, prompt):
    if not hasattr(graph, "_domain_df"):
        dom = Counter()
        for c in graph.chunks:
            if c["kind"] in ("rule", "doc", "decision", "memory", "plan", "skill"):
                dom.update(set(graph.feat[c["id"]]["toks"]))
        graph._domain_df = dom
        graph._stack = stack_words(graph.files)
    bg_n, bg = background_df()
    return sorted({t for t in kg.toks(prompt) if len(t) >= 4 and graph._domain_df[t] >= 2 and t not in graph._stack
                   and t not in GENERIC_WORDS and bg.get(t, 0) / bg_n < 0.002})


def stack_words(files):
    """Word pieces of every dependency the project's package.json and pyproject.toml files name: the stack, not the
    project."""
    out = set()
    for p, t in files.items():
        if p.endswith("package.json"):
            for name in re.findall(r'"(@?[\w./-]+)"\s*:\s*"[\^~]?[\d*w]', t):
                out |= set(kg.toks(name.replace("@", " ").replace("/", " ").replace("-", " ")))
        elif p.endswith("pyproject.toml"):
            for name in re.findall(r'^\s*"([A-Za-z][\w.\-]*)\s*(?:[<>=~!;\[]|")', t, re.M):
                out |= set(kg.toks(name.replace("-", " ").replace("_", " ").replace(".", " ")))
    return out | {"postgre", "postgres", "postgresql", "node", "typescript", "javascript", "react", "nest", "prisma"}


_BG = []


def background_df():
    """Document frequency of words in Python's own standard library: a fixed sample of general code and comments,
    present on any machine with Python. Cached in ~/.cache/cognify/background.json."""
    if _BG:
        return _BG[0]
    import json, sysconfig
    path = os.path.join(os.path.expanduser("~"), ".cache", "cognify", "background.json")
    if os.path.exists(path):
        d = json.load(open(path))
    else:
        df, n = Counter(), 0
        root = sysconfig.get_paths()["stdlib"]
        for dirpath, _, names in os.walk(root):
            if "site-packages" in dirpath:
                continue
            for nm in names:
                if nm.endswith(".py"):
                    try:
                        df.update(set(kg.toks(open(os.path.join(dirpath, nm), errors="ignore").read())))
                        n += 1
                    except OSError:
                        pass
        d = {"n": n, "df": {k: v for k, v in df.items() if v >= 2}}
        os.makedirs(os.path.dirname(path), exist_ok=True)
        json.dump(d, open(path, "w"))
    _BG.append((max(1, d["n"]), d["df"]))
    return _BG[0]


# Words common in any software question; they say nothing about this project.
GENERIC_WORDS = set("""
function functions variable variables array arrays list lists string strings object objects class classes method
methods loop loops code error errors bug bugs test tests python javascript typescript java rust golang react hook hooks
component components state props api apis http request response json sql query queries database index indexes
regex regular expression recursion recursive async await promise promises closure closures type types interface
interfaces generic generics difference between explain example simple best practice practices performance memory
sort sorting search binary tree trees graph graphs linked node nodes hash map set dictionary key value file files
""".split())


# ---------------------------------------------------------------- keeping the graph current

class Updater:
    """Keeps a graph current as the repository moves. On each new commit it asks git which files changed,
    re-reads only those blobs, re-chunks only those files, rebuilds the history and PR chunks (cheap, from the
    log), and builds the graph from cached chunk features, so unchanged chunks are never re-analysed."""

    def __init__(self, repo, prs=(), memory_path=None, fixes=FIXES):
        self.repo, self.prs, self.memory_path, self.fixes = repo, prs, memory_path, fixes
        self.cache = FeatureCache()
        self.commit, self.files, self.graph, self.profile = None, {}, None, None
        self.file_chunks = {}

    def build(self, commit):
        snap = kg.snapshot(self.repo, commit)
        self.commit, self.files, self.profile = snap["commit"], dict(snap["files"]), snap["profile"]
        self.file_chunks = {p: self._chunk_file(p, t) for p, t in self.files.items()}
        return self._assemble(snap)

    def update(self, commit):
        """Move the graph to `commit`. Returns stats on what was re-read. If the commit changes the project's
        profile (a new workspace, a .cognify.toml, a first Python package), every file is read again."""
        new = kg._git(self.repo, "rev-parse", commit).strip()
        prof = P.detect(self.repo, new)
        if prof.key != self.profile.key:
            before = self.cache.misses
            self.build(new)
            return {"files_changed": len(self.files), "files_removed": 0, "profile_changed": True,
                    "chunks_reanalysed": self.cache.misses - before, "chunks": len(self.graph.chunks)}
        self.profile = prof
        out = kg._git(self.repo, "diff", "--name-status", "--no-renames", self.commit, new)
        changed, removed = [], []
        for line in out.splitlines():
            st, path = line.split("\t", 1)
            if not prof.keep(path):
                continue
            (removed if st.startswith("D") else changed).append(path)
        blobs = _read_blobs(self.repo, new, changed)
        for p in removed:
            self.files.pop(p, None)
            self.file_chunks.pop(p, None)
        for p, text in blobs.items():
            if text is None:
                self.files.pop(p, None)
                self.file_chunks.pop(p, None)
                continue
            self.files[p] = text
            self.file_chunks[p] = self._chunk_file(p, text)
        snap = {"commit": new, "date": kg._git(self.repo, "show", "-s", "--format=%aI", new).strip(),
                "files": self.files, "log": _log(self.repo, new, prof), "profile": prof}
        self.commit = new
        before = self.cache.misses
        self._assemble(snap)
        return {"files_changed": len(changed), "files_removed": len(removed),
                "chunks_reanalysed": self.cache.misses - before, "chunks": len(self.graph.chunks)}

    def _chunk_file(self, path, text):
        one = kg.build_corpus({"files": {path: text}, "log": [], "date": "1970-01-01T00:00:00+00:00",
                               "profile": self.profile})
        return one

    def _assemble(self, snap):
        chunks = []
        for p in sorted(self.files):
            chunks.extend(dict(c) for c in self.file_chunks[p])
        extra = kg.build_corpus({"files": {}, "log": snap["log"], "date": snap["date"], "profile": self.profile},
                                self.prs, self.memory_path)
        chunks.extend(extra)
        self.graph = GraphV2(chunks, self.files, self.fixes, self.cache, self.profile)
        return self.graph


def _read_blobs(repo, commit, paths):
    out = {}
    if not paths:
        return out
    batch = "".join(f"{commit}:{p}\n" for p in paths)
    raw = subprocess.run(["git", "-C", repo, "cat-file", "--batch"], input=batch.encode(), capture_output=True,
                         check=True).stdout
    i = 0
    for p in paths:
        nl = raw.index(b"\n", i)
        header = raw[i:nl].decode().split()
        if len(header) < 3 or header[1] != "blob":
            out[p] = None
            i = nl + 1
            continue
        size = int(header[2])
        body = raw[nl + 1: nl + 1 + size]
        i = nl + 1 + size + 1
        out[p] = None if size > 200_000 else body.decode("utf-8", errors="replace")
    return out


def _log(repo, commit, profile):
    """The commit log part of kg.snapshot, without reading any file."""
    log = []
    fmt = "%x1e%H%x1f%P%x1f%aI%x1f%s%x1f%b"
    out = kg._git(repo, "log", commit, f"--format={fmt}", "--name-only")
    for rec in out.split("\x1e")[1:]:
        parts = rec.split("\x1f")
        sha, parents, date, subject = parts[0], parts[1], parts[2], parts[3]
        body_and_files = parts[4] if len(parts) > 4 else ""
        lines = body_and_files.strip("\n").split("\n")
        changed = [l for l in lines if l and "/" in l and " " not in l and profile.keep(l)]
        body = "\n".join(l for l in lines if l not in changed).strip()
        log.append({"sha": sha, "parents": parents.split(), "date": date, "subject": subject, "body": body,
                    "files": changed})
    return log


def graph_fingerprint(graph):
    """Everything a pack depends on: chunk ids and texts, supersede marks, hubs and every weighted edge."""
    h = hashlib.sha256()
    for c in sorted(graph.chunks, key=lambda c: c["id"]):
        h.update(f"{c['id']}\x1f{_sha(c['text'])}\x1f{c.get('superseded_by')}\x1e".encode())
    for a in sorted(graph.adj):
        for b, w in sorted(graph.adj[a].items()):
            if a < b:
                h.update(f"{a}\x1f{b}\x1f{w:.4f}\x1e".encode())
    return h.hexdigest()[:16]
