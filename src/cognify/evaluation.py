"""`cognify eval`: the no-model regression suite.

A suite is a folder outside this repo (your projects' data stays on your machine) holding:

  suite.json     {"name", "head", "tasks": [...], "project_prompts": [...], "update": {...},
                  "prs": "prs.json", "memory": "notes.md"}  (prs and memory are optional, relative to the folder)
  baseline.json  the frozen numbers this suite must reproduce exactly

A task is {"id", "kind", "cutoff", "prompt", "needed": [[label, regex], ...]}, plus "ticket" for a replayed
ticket (its real fix's files, read from git history, are the touch sites) and "material": {"base", "head",
"paths"} for a review (the diff the user hands over).

The checks are the ones Phase 3 measured, with no model calls:

  same            with every fix off, the graph gives study 02's packs exactly (wide and Cognify)
  needed          facts each task needs, found in its Cognify pack
  touch_or_map    source files the real fix changed, in the pack as code or in its file map
  changed_code    diff hunks of review tasks covered by the pack
  project_context project prompts that the bypass sends to Cognify
  generic_bypass  general coding prompts that the bypass lets through untouched
  update          walk commit by commit with the updater; each commit's graph equals a fresh build
  pack_fingerprint  a hash of every task's packs as rendered (wide, Cognify, and the hook and MCP sizes), so any
                  change in what a pack holds or how it reads shows, even one that leaves the scores the same
"""
import hashlib, json, os, re, subprocess, time
from collections import Counter

from . import graph as C
from . import kg

SUITES_ROOT = os.environ.get("COGNIFY_SUITES") or os.path.join(os.path.expanduser("~"), ".cognify", "suites")

# General coding prompts: the bypass should add nothing to them. Tuned on the first list in Phase 3; the second
# was held out.
GENERIC_TUNE = [
    "how do I reverse a linked list in python", "what's the difference between let and const in javascript",
    "explain closures with a simple example", "write a regex that matches an email address",
    "how does binary search work", "what is a promise in javascript and how is it different from async await",
    "how do I center a div with css flexbox", "explain big O notation", "write a bash one-liner to count lines in all .py files",
    "what's the difference between useMemo and useCallback in react", "how do I deep clone an object in typescript",
    "explain how a hash map handles collisions",
]
GENERIC_TEST = [
    "how do I merge two sorted arrays", "what does the spread operator do", "write a function to debounce another function",
    "explain the difference between SQL inner join and left join", "how can I read a file line by line in node",
    "what are generics in typescript", "how do I write a unit test with jest", "explain git rebase vs merge",
    "what is dependency injection", "how do I paginate results in postgres", "convert a string to title case in js",
    "why is my react component rendering twice in strict mode", "how do decorators work in typescript",
    "what is the event loop", "write a python script that renames files by date",
]

CHECKS = ("same", "needed", "touch_or_map", "changed_code", "project_context", "generic_bypass", "generic_tune_bypass",
          "update_mismatches", "update_commits", "pack_fingerprint")
# M2 (v1 packs, Phase 3 fixes plus graph.M2_FIXES). answer_code: answers of "code" tasks (a line in the repo found
# by regex at the cutoff) and changed hunks of review tasks that the pack carries as code; _mcp is the same for the
# MCP server's smaller pack. The _p3 numbers are the same measure on Phase 3's packs, for comparison.
V1_CHECKS = ("v1_needed", "v1_touch_or_map", "v1_changed_code", "answer_code", "answer_code_mcp", "answer_code_p3",
             "answer_code_mcp_p3", "v1_pack_fingerprint")
# M3 (recorded decisions and notes): measured only on suites that give notes, suite-wide ("notes": file) or per
# task. Each task may name notes that must be in its packs ("expect_notes") and notes that must not
# ("absent_notes"). notes_hit, _mcp, _hook: expected notes found in the full, MCP and hook packs; notes_unwanted:
# absent-listed notes found, over the three sizes; notes_replaced: replaced notes found (never allowed);
# notes_v1_needed and notes_answer_code_mcp: the M1/M2 measures on the packs with notes, to show what notes cost.
NOTES_CHECKS = ("notes_hit", "notes_hit_mcp", "notes_hit_hook", "notes_unwanted", "notes_replaced", "notes_v1_needed",
                "notes_answer_code_mcp", "notes_pack_fingerprint")
ALL_CHECKS = CHECKS + V1_CHECKS + NOTES_CHECKS

# The Claude Code pack sizes (cc.PROFILES), without the character cap, which depends on the header text.
_PROFILES = {"hook": {"budget": 2000, "code_floor": 0.25, "map_share": 0.20},
             "mcp": {"budget": 6000, "code_floor": 0.30, "map_share": 0.12}}
_EXCLUDE = ("CLAUDE.md", ".claude/rules/")


def find_suite(name_or_path):
    """A folder path, or the name of a folder under ~/.cognify/suites."""
    p = os.path.expanduser(name_or_path)
    if os.path.isdir(p):
        return os.path.abspath(p)
    q = os.path.join(SUITES_ROOT, name_or_path)
    if os.path.isdir(q):
        return q
    raise FileNotFoundError(f"no eval suite at {p} or {q}")


_REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/@{}~^-]*")


def _check_ref(r, where):
    if not isinstance(r, str) or not _REF.fullmatch(r):
        raise ValueError(f"suite: {where} {r!r} is not a plain git commit or ref")
    return r


def load_suite(folder):
    with open(os.path.join(folder, "suite.json"), encoding="utf-8") as f:
        s = json.load(f)
    # every commit or ref goes to git as an argument, so none may look like an option
    _check_ref(s["head"], "head")
    for t in s["tasks"]:
        t.setdefault("needed", [])
        for a in t.get("answer", []):
            if not (isinstance(a, list) and len(a) == 3 and all(isinstance(x, str) for x in a)):
                raise ValueError(f"suite: {t['id']} answer {a!r} is not [label, path, regex]")
            re.compile(a[2], re.M)
        _check_ref(t["cutoff"], f"{t['id']} cutoff")
        if t.get("ticket"):
            _check_ref(t["ticket"], f"{t['id']} ticket")
        for k in ("base", "head"):
            if t.get("material"):
                _check_ref(t["material"][k], f"{t['id']} material {k}")
        for p in (t.get("material") or {}).get("paths", []):
            if not isinstance(p, str) or p.startswith("-"):
                raise ValueError(f"suite: {t['id']} path {p!r}")
    if s.get("update"):
        _check_ref(s["update"]["start"], "update start")
        _check_ref(s["update"]["end"], "update end")
        for c in s["update"].get("commits", []):
            _check_ref(c, "update commit")
    for key in ("prs", "memory", "notes"):
        if s.get(key):
            s[key] = os.path.join(folder, s[key])
    for t in s["tasks"]:
        if t.get("notes"):
            t["notes"] = os.path.join(folder, t["notes"])
        for k in ("expect_notes", "absent_notes"):
            if not all(isinstance(x, str) for x in t.get(k, [])):
                raise ValueError(f"suite: {t['id']} {k} must be a list of note ids")
    return s


def load_baseline(folder):
    path = os.path.join(folder, "baseline.json")
    if not os.path.exists(path):
        with open(os.path.join(folder, "suite.json"), encoding="utf-8") as f:
            return json.load(f).get("baseline")  # a one-file suite may carry its frozen numbers inside
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class _Ctx:
    def __init__(self, suite, repo):
        self.suite, self.repo = suite, repo
        self.prs = kg.load_prs(suite.get("prs"))
        self.memory = suite.get("memory")
        self._snaps, self._graphs = {}, {}

    def snap(self, cutoff):
        if cutoff not in self._snaps:
            self._snaps[cutoff] = kg.snapshot(self.repo, cutoff)
        return self._snaps[cutoff]

    def corpus(self, cutoff):
        s = self.snap(cutoff)
        return kg.build_corpus(s, self.prs, self.memory)

    def graph(self, cutoff, fixes=C.FIXES):
        key = (cutoff, tuple(fixes))
        if key not in self._graphs:
            base = set(fixes) - set(C.PACK_ONLY_FIXES)
            if base != set(fixes) and set(C.FIXES) <= base:
                # M2's and M5's fixes leave the graph as it is: share the Phase 3 graph, with their switches on
                g = object.__new__(C.GraphV2)
                g.__dict__.update(self.graph(cutoff, C.FIXES).__dict__)
                g.fixes = set(fixes)
                self._graphs[key] = g
            else:
                s = self.snap(cutoff)
                self._graphs[key] = C.GraphV2(self.corpus(cutoff), s["files"], fixes, profile=s["profile"])
        return self._graphs[key]

    def diff(self, task):
        m = task.get("material")
        if not m:
            return ""
        return subprocess.run(["git", "-C", self.repo, "diff", f"{m['base']}..{m['head']}", "--", *m["paths"]],
                              capture_output=True, text=True, check=True).stdout

    def touch_sites(self, task):
        """Source files the real fix for a replayed ticket changed and that already existed at the cutoff.
        From git history up to the suite's head, so neither the graph nor its author chose them."""
        if task.get("kind") != "replay" or not task.get("ticket"):
            return None
        out = subprocess.run(["git", "-C", self.repo, "log", self.suite["head"], "--format=", "--name-only",
                              f"--grep={task['ticket']}"], capture_output=True, text=True, check=True).stdout
        s = self.snap(task["cutoff"])
        have, prof = s["files"], s["profile"]
        return sorted({f for f in out.split("\n") if f and f in have and prof.kind(f) == "code"})


def answer_lines(ctx, task):
    """(label, path, line) of each answer of a code task: the first line matching its regex at the task's cutoff."""
    out = []
    files = ctx.snap(task["cutoff"])["files"]
    for label, path, rx in task.get("answer", []):
        text = files.get(path)
        if text is None:
            raise ValueError(f"suite: {task['id']} answer {label!r}: {path} is not in the repo at {task['cutoff']}")
        m = re.search(rx, text, re.M)
        if not m:
            raise ValueError(f"suite: {task['id']} answer {label!r}: no line matches {rx!r} in {path}")
        out.append((label, path, text.count("\n", 0, m.start()) + 1))
    return out


def answer_hits(graph, pack, answers, diff):
    """[found, total] for a code task's answers (a piece of code from that file covering that line) plus a review's
    changed hunks, and the labels missed."""
    ranges = {}
    for c in pack["chunks"]:
        if c["kind"] in ("code", "test") and c.get("path"):
            r = c.get("lines") or C._chunk_range(graph, c)
            ranges.setdefault(c["path"], []).append(r)
    found, missed = 0, []
    for label, path, line in answers:
        if any(a <= line <= b for a, b in ranges.get(path, [])):
            found += 1
        else:
            missed.append(label)
    total = len(answers)
    if diff:
        d = C.parse_diff(diff)
        for p, rs in d["files"].items():
            if not graph.profile.keep(p) or p not in graph.files:
                continue  # a file the diff creates can't be in a pack built from the commit before it
            for a0, b0 in rs:
                a0, b0 = max(1, a0), max(1, a0, b0)  # a hunk that only adds lines at the top says "-0,0"
                total += 1
                if any(a <= b0 and a0 <= b for a, b in ranges.get(p, [])):
                    found += 1
                else:
                    missed.append(f"{p}:{a0}")
    return [found, total], missed


def pack_metrics(graph, pack, needed, touch, diff):
    text = kg.render_pack(pack, grouped=True)
    hits = [lab for lab, rx in needed if re.search(rx, text)]
    toks = Counter()
    for c in pack["chunks"]:
        toks[c["kind"]] += c["tokens"]
    total = max(1, sum(toks.values()))
    pack_files = {c.get("path") for c in pack["chunks"] if c["kind"] in ("code", "test")}
    mapped = {f for c in pack["chunks"] if c["id"] == "file-map" for f in c["files"]}
    m = {"needed": [len(hits), len(needed)], "missing": [lab for lab, _ in needed if lab not in hits],
         "tokens": pack["tokens"], "code_share": round((toks["code"] + toks["test"]) / total, 3)}
    if touch is not None:
        m["touch"] = [sum(1 for f in touch if f in pack_files), len(touch)]
        m["touch_or_map"] = [sum(1 for f in touch if f in pack_files or f in mapped), len(touch)]
    if diff:
        d = C.parse_diff(diff)
        hunks = [(p, r) for p, rs in d["files"].items() for r in rs if graph.profile.keep(p)]
        ids = {c["id"] for c in pack["chunks"]}
        spans_in = {}  # M2's code units and diff pieces carry their own line ranges
        for c in pack["chunks"]:
            if c.get("lines"):
                spans_in.setdefault(c["path"], []).append(c["lines"])
        m["changed_code"] = [sum(1 for p, r in hunks if set(graph.chunks_at(p, [r])) & ids or any(
            a <= max(1, r[1]) and max(1, r[0]) <= b for a, b in spans_in.get(p, []))), len(hunks)]
    return m


def _add(a, b):
    return [a[0] + b[0], a[1] + b[1]]


def run_eval(suite, repo, skip_update=False, log=print):
    ctx = _Ctx(suite, repo)
    tasks = suite["tasks"]
    res = {"suite": suite.get("name"), "tasks": {}, "summary": {}}
    S = res["summary"]
    t0 = time.perf_counter()

    # same: with every fix off, GraphV2 packs equal study 02's kg.Graph packs
    same = [0, 0]
    g1s = {}
    for t in tasks:
        cut, d = t["cutoff"], ctx.diff(t)
        if cut not in g1s:
            g1s[cut] = kg.Graph(ctx.corpus(cut), ctx.snap(cut)["files"], ctx.snap(cut)["profile"])
        g1, g2 = g1s[cut], ctx.graph(cut, ())
        q = t["prompt"] + ("\n" + d[:12000] if d else "")
        ok = ([c["id"] for c in kg.cognify_pack(g1, q)["chunks"]] ==
              [c["id"] for c in C.cognify_pack(g2, t["prompt"], d)["chunks"]] and
              [c["id"] for c in kg.wide_pack(g1, q)["chunks"]] ==
              [c["id"] for c in C.wide_pack(g2, t["prompt"], d)["chunks"]])
        same = _add(same, [int(ok), 1])
        res["tasks"].setdefault(t["id"], {})["same"] = ok
    S["same"] = same
    log(f"same: {same[0]}/{same[1]} tasks give study 02's packs with every fix off")

    # retrieval with every fix on
    tot = {"needed": [0, 0], "touch": [0, 0], "touch_or_map": [0, 0], "changed_code": [0, 0]}
    fp = hashlib.sha256()
    for t in tasks:
        g, d = ctx.graph(t["cutoff"]), ctx.diff(t)
        pack = C.cognify_pack(g, t["prompt"], d)
        fp.update(_ids(t["id"], "cognify", pack))
        fp.update(_ids(t["id"], "wide", C.wide_pack(g, t["prompt"], d)))
        for name, pr in _PROFILES.items():
            fp.update(_ids(t["id"], name, C.cognify_pack(g, t["prompt"], d, budget=pr["budget"], exclude=_EXCLUDE,
                                                         code_floor=pr["code_floor"], map_share=pr["map_share"])))
        m = pack_metrics(g, pack, t["needed"], ctx.touch_sites(t), d)
        res["tasks"][t["id"]].update(m)
        for k in tot:
            if k in m:
                tot[k] = _add(tot[k], m[k])
        extra = "".join(f"  {k} {m[k][0]}/{m[k][1]}" for k in ("touch_or_map", "changed_code") if k in m)
        log(f"  {t['id']:5} needed {m['needed'][0]}/{m['needed'][1]}{extra}")
    S.update(needed=tot["needed"], touch=tot["touch"], touch_or_map=tot["touch_or_map"], changed_code=tot["changed_code"],
             pack_fingerprint=fp.hexdigest()[:16])
    log(f"needed {_pct(S['needed'])}, touch_or_map {_pct(S['touch_or_map'])}, changed_code {_pct(S['changed_code'])}")

    # M2: v1 packs (Phase 3 fixes plus code units, route index and request types)
    run_v1(ctx, tasks, res, log)

    # M3: recorded decisions and notes
    if suite.get("notes") or any(t.get("notes") for t in tasks):
        run_notes(ctx, tasks, res, log)

    # triage at the suite's head
    g = ctx.graph(suite["head"])
    project = [t["prompt"] for t in tasks] + list(suite.get("project_prompts", []))
    S["project_context"] = [sum(1 for p in project if C.triage(g, p)[0]), len(project)]
    S["generic_bypass"] = [sum(1 for p in GENERIC_TEST if not C.triage(g, p)[0]), len(GENERIC_TEST)]
    S["generic_tune_bypass"] = [sum(1 for p in GENERIC_TUNE if not C.triage(g, p)[0]), len(GENERIC_TUNE)]
    log(f"bypass: project prompts with context {S['project_context'][0]}/{S['project_context'][1]}, "
        f"generic held-out bypassed {S['generic_bypass'][0]}/{S['generic_bypass'][1]} "
        f"(tuning set {S['generic_tune_bypass'][0]}/{S['generic_tune_bypass'][1]})")

    # update == fresh build, commit by commit
    up = suite.get("update")
    if up and not skip_update:
        S["update_mismatches"], S["update_commits"] = check_update(ctx, up, tasks, log)
        log(f"update: {S['update_commits']} commits, {S['update_mismatches']} differ from a fresh build")
    res["seconds"] = round(time.perf_counter() - t0, 1)
    return res


def run_v1(ctx, tasks, res, log=print):
    S = res["summary"]
    tot = {k: [0, 0] for k in ("v1_needed", "v1_touch_or_map", "v1_changed_code", "answer_code", "answer_code_mcp",
                               "answer_code_p3", "answer_code_mcp_p3")}
    fp = hashlib.sha256()
    mcp = _PROFILES["mcp"]
    for t in tasks:
        d = ctx.diff(t)
        answers = answer_lines(ctx, t)
        row = res["tasks"].setdefault(t["id"], {})
        for tag, fixes in (("", C.V1_FIXES), ("_p3", C.FIXES)):
            g = ctx.graph(t["cutoff"], fixes)
            pack = C.cognify_pack(g, t["prompt"], d)
            small = C.cognify_pack(g, t["prompt"], d, budget=mcp["budget"], exclude=_EXCLUDE,
                                   code_floor=mcp["code_floor"], map_share=mcp["map_share"])
            a, missed = answer_hits(g, pack, answers, d)
            am, missed_m = answer_hits(g, small, answers, d)
            tot["answer_code" + tag] = _add(tot["answer_code" + tag], a)
            tot["answer_code_mcp" + tag] = _add(tot["answer_code_mcp" + tag], am)
            row["answer_code" + tag], row["answer_code_mcp" + tag] = a, am
            if not tag:
                row["answer_missed"], row["answer_missed_mcp"] = missed, missed_m
                fp.update(_ids(t["id"], "v1", pack))
                fp.update(_ids(t["id"], "v1-mcp", small))
                fp.update(_ids(t["id"], "v1-hook", C.cognify_pack(
                    g, t["prompt"], d, budget=_PROFILES["hook"]["budget"], exclude=_EXCLUDE,
                    code_floor=_PROFILES["hook"]["code_floor"], map_share=_PROFILES["hook"]["map_share"])))
                m = pack_metrics(g, pack, t["needed"], ctx.touch_sites(t), d)
                row["v1"] = m
                for k in ("needed", "touch_or_map", "changed_code"):
                    if k in m:
                        tot["v1_" + k] = _add(tot["v1_" + k], m[k])
        if answers or d:
            log(f"  {t['id']:5} answer code {row['answer_code'][0]}/{row['answer_code'][1]} "
                f"(mcp {row['answer_code_mcp'][0]}/{row['answer_code_mcp'][1]}; Phase 3 packs "
                f"{row['answer_code_p3'][0]}/{row['answer_code_p3'][1]}, mcp {row['answer_code_mcp_p3'][0]}/"
                f"{row['answer_code_mcp_p3'][1]})" + (f"  missed {row['answer_missed_mcp']}" if row['answer_missed_mcp']
                                                      else ""))
    S.update(tot)
    S["v1_pack_fingerprint"] = fp.hexdigest()[:16]
    log(f"v1 packs: needed {_pct(S['v1_needed'])}, touch_or_map {_pct(S['v1_touch_or_map'])}, changed_code "
        f"{_pct(S['v1_changed_code'])}, answer code {_pct(S['answer_code'])} (mcp {_pct(S['answer_code_mcp'])}); "
        f"Phase 3 packs: answer code {_pct(S['answer_code_p3'])} (mcp {_pct(S['answer_code_mcp_p3'])})")


def _read_notes(path, cache={}):
    from . import notes as N
    if path not in cache:
        with open(path, encoding="utf-8") as f:
            cache[path] = N.parse(f.read())
    return cache[path]


def run_notes(ctx, tasks, res, log=print):
    S = res["summary"]
    tot = {k: [0, 0] for k in NOTES_CHECKS if k != "notes_pack_fingerprint"}
    fp = hashlib.sha256()
    sizes = (("", {"budget": kg.BUDGET_TOKENS, "exclude": (), "code_floor": None, "map_share": None}),
             ("_mcp", {"exclude": _EXCLUDE, **_PROFILES["mcp"]}), ("_hook", {"exclude": _EXCLUDE, **_PROFILES["hook"]}))
    for t in tasks:
        path = t.get("notes") or ctx.suite.get("notes")
        if not path:
            continue
        notes = _read_notes(path)
        replaced = {n["id"] for n in notes if n["replaced_by"]}
        g, d = ctx.graph(t["cutoff"], C.V1_FIXES), ctx.diff(t)
        want, absent = t.get("expect_notes", []), t.get("absent_notes", [])
        row = res["tasks"].setdefault(t["id"], {})
        got = {}
        for tag, kw in sizes:
            pack = C.cognify_pack(g, t["prompt"], d, notes=notes, **kw)
            fp.update(_ids(t["id"], "notes" + tag, pack))
            ids = [c["id"][5:] for c in pack["chunks"] if c["kind"] == "note"]
            got[tag or "_full"] = ids
            tot["notes_hit" + tag] = _add(tot["notes_hit" + tag], [sum(1 for i in want if i in ids), len(want)])
            tot["notes_unwanted"] = _add(tot["notes_unwanted"], [sum(1 for i in absent if i in ids), len(absent)])
            tot["notes_replaced"] = _add(tot["notes_replaced"], [sum(1 for i in ids if i in replaced), len(ids)])
            if not tag:
                m = pack_metrics(g, pack, t["needed"], ctx.touch_sites(t), d)
                tot["notes_v1_needed"] = _add(tot["notes_v1_needed"], m["needed"])
            if tag == "_mcp":
                a, _ = answer_hits(g, pack, answer_lines(ctx, t), d)
                tot["notes_answer_code_mcp"] = _add(tot["notes_answer_code_mcp"], a)
        row["notes"] = got
        miss = [i for i in want if i not in got["_full"] or i not in got["_mcp"] or i not in got["_hook"]]
        bad = sorted({i for i in absent for ids in got.values() if i in ids})
        log(f"  {t['id']:5} notes full {got['_full'] or '-'} mcp {got['_mcp'] or '-'} hook {got['_hook'] or '-'}"
            + (f"  expected {want}" if want else "") + (f"  MISSING {miss}" if miss else "")
            + (f"  UNWANTED {bad}" if bad else ""))
    S.update(tot)
    S["notes_pack_fingerprint"] = fp.hexdigest()[:16]
    log(f"notes: expected in full packs {_pct(S['notes_hit'])}, mcp {_pct(S['notes_hit_mcp'])}, hook "
        f"{_pct(S['notes_hit_hook'])}; unwanted {S['notes_unwanted'][0]} of {S['notes_unwanted'][1]} checks; "
        f"replaced notes in packs {S['notes_replaced'][0]}; with notes: needed {_pct(S['notes_v1_needed'])}, "
        f"answer code (mcp) {_pct(S['notes_answer_code_mcp'])}")


def check_update(ctx, up, tasks, log=print):
    if up.get("commits"):  # the exact commits to walk, in order (an imported suite replays its source's list)
        commits = [kg._git(ctx.repo, "rev-parse", "--verify", f"{c}^{{commit}}").strip() for c in up["commits"]]
    else:
        args = ["rev-list", "--reverse"] + (["--first-parent"] if up.get("first_parent", True) else []) + \
            [f"{up['start']}..{up['end']}"]
        commits = kg._git(ctx.repo, *args).split()
    upd = C.Updater(ctx.repo, ctx.prs, ctx.memory, C.FIXES)
    upd.build(up["start"])
    probe = [(t["prompt"], ctx.diff(t)) for t in tasks]
    bad = 0
    for i, sha in enumerate(commits, 1):
        upd.update(sha)
        s = kg.snapshot(ctx.repo, sha)
        fresh = C.GraphV2(kg.build_corpus(s, ctx.prs, ctx.memory), s["files"], C.FIXES, profile=s["profile"])
        ok = C.graph_fingerprint(fresh) == C.graph_fingerprint(upd.graph) and all(
            [c["id"] for c in C.cognify_pack(fresh, p, d)["chunks"]] ==
            [c["id"] for c in C.cognify_pack(upd.graph, p, d)["chunks"]] for p, d in probe)
        bad += not ok
        if not ok or i % 20 == 0 or i == len(commits):
            log(f"  update {i}/{len(commits)} {sha[:7]} {'OK' if ok else 'MISMATCH'}")
    return bad, len(commits)


def _ids(tid, kind, pack):
    return f"{tid}\x1f{kind}\x1f{kg.render_pack(pack, grouped=(kind != 'wide'))}\x1e".encode()


def _pct(x):
    return f"{x[0]}/{x[1]} ({100 * x[0] / max(1, x[1]):.0f}%)"


def compare(summary, baseline):
    """Differences between a run and the frozen numbers; empty means the run reproduces them exactly."""
    out = []
    for k, want in baseline.items():
        if k not in summary:
            out.append(f"{k}: not measured (frozen {want})")
        elif summary[k] != want:
            out.append(f"{k}: got {summary[k]}, frozen {want}")
    return out


def freeze(summary):
    return {k: summary[k] for k in ALL_CHECKS if k in summary}
