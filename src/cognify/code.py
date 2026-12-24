"""M2: getting the code that answers a request into the pack.

Phase 3's packs were built from fixed 70-line chunks, ranked by a graph walk that favours decisions and rules. That
found the right history, but on "add a due date to loans", "how is the loan limit checked when a book is
borrowed?" or "who can approve damaged returns?" it rarely carried the method, model or role check that answers
the question. This module finds that code directly. Stdlib only, no model calls, computed at pack time from the
files the graph already holds, so the graph itself (and every frozen Phase 3 number) is unchanged.

  spans(path, text)      whole code units with their line ranges: TypeScript functions, classes and methods
                         (with their decorators), Python defs and classes, SQL functions, policies and tables,
                         Prisma models
  request_type(prompt)   question, feature, fix, permission or review; it sets how much of the pack is code
  CodeIndex(graph)       every unit, with what it calls, its module, the route it serves and the role checks it
                         makes; built once per graph
  find(...)              the units that answer a request: matched by name and words, by the modules and entities
                         the request names, then followed along the call path (controller -> service -> helper),
                         and for a new field, the model, its DTOs and the service that writes it
  route_index(...)       routes, server actions and database functions of the modules a request names, with the
                         roles each allows (Nest @Roles, requireAdmin(), require_admin(), RLS policies)
"""
import math, os, posixpath, re, subprocess
from collections import Counter, defaultdict

from . import kg

# ---------------------------------------------------------------- request types

REQUEST_TYPES = ("review", "permission", "fix", "feature", "question", "general")
_REVIEW = re.compile(r"\b(review|my (uncommitted |staged |local )?changes|uncommitted|staged|this diff|the diff|"
                     r"look over|check my (code|changes|work))\b", re.I)
_PERMISSION = re.compile(r"\b(who (can|may|is allowed|is able|gets to)|allowed to|permission|permissions|"
                         r"authori[sz]\w*|access control|which roles?|what roles?|only (admins?|managers?)|approve)\b",
                         re.I)
_FIX = re.compile(r"\b(fix|bug|broken|wrong|incorrect|off by|a cent off|crash\w*|fails?|failing|error|regression|"
                  r"why (does|is|do|are)|doesn'?t work|not working)\b", re.I)
_FEATURE = re.compile(r"\b(add|adding|new field|new column|support|implement|introduce|allow \w+ to|let \w+|"
                      r"store|track|we need|should (be able|also)|make it possible)\b", re.I)
_QUESTION = re.compile(r"(\?\s*$|^\s*(how|what|where|when|which|why|explain|walk me|show me|does|do|is|are|can)\b)",
                       re.I)

# Share of the pack that goes to code (code units, code chunks, the file map) for each type.
CODE_SHARE = {"review": 0.65, "permission": 0.60, "fix": 0.45, "feature": 0.55, "question": 0.60, "general": 0.35}


def request_type(prompt, diff=""):
    if diff or _REVIEW.search(prompt):
        return "review"
    if _PERMISSION.search(prompt):
        return "permission"
    if _FIX.search(prompt):
        return "fix"
    if _QUESTION.search(prompt.strip()):
        return "question"
    if _FEATURE.search(prompt):
        return "feature"
    return "general"


# ---------------------------------------------------------------- code units

_TS_TOP = re.compile(r"^(?:export\s+)?(?:default\s+)?(?:declare\s+)?(?:async\s+)?function\s*\*?\s*(\w+)"
                     r"|^(?:export\s+)?(?:default\s+)?(?:abstract\s+)?class\s+(\w+)"
                     r"|^(?:export\s+)?(?:interface|enum)\s+(\w+)"
                     r"|^(?:export\s+)?type\s+(\w+)\s*(?:<[^=]*>)?\s*="
                     r"|^(?:export\s+)?(?:const|let)\s+(\w+)\b")
_TS_METHOD = re.compile(r"^  (?:(?:public|private|protected|static|async|readonly|override|get|set)\s+)*"
                        r"(\w+)\s*(?:<[^>(]*>)?\s*\(")
_TS_DECO = re.compile(r"^\s*@\w")
_PY_DEF = re.compile(r"^(\s*)(?:async\s+)?(def|class)\s+(\w+)")
_SQL_START = re.compile(r"^create\s+(?:or\s+replace\s+)?(function|procedure|policy|table|view|trigger|type)\s+"
                        r"(?:if\s+not\s+exists\s+)?(\"[^\"]+\"|[\w.]+)", re.I)
_PRISMA = re.compile(r"^(model|enum|type|view)\s+(\w+)\s*\{")
_KEYWORDS = {"if", "for", "while", "switch", "catch", "return", "constructor", "super", "function", "else", "do"}
CODE_EXT = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".py", ".sql", ".prisma")


def _strip_strings(line):
    """The line with string and comment contents removed, so brackets inside them don't count."""
    out, q, i = [], None, 0
    while i < len(line):
        ch = line[i]
        if q:
            if ch == "\\":
                i += 2
                continue
            if ch == q:
                q = None
            i += 1
            continue
        if ch in "'\"`":
            q = ch
        elif line.startswith("//", i):
            break
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _block_end(lines, start, limit=None):
    """Last line (0-based) of the bracketed block that opens at or after `start`: ends when every (, [ and { opened
    since `start` is closed again. A statement with no brackets ends at its first ';'."""
    depth, opened = 0, False
    end = min(len(lines), limit or len(lines))
    for j in range(start, end):
        s = _strip_strings(lines[j])
        for ch in s:
            if ch in "([{":
                depth += 1
                opened = True
            elif ch in ")]}":
                depth -= 1
        if opened and depth <= 0:
            # `foo(...): Promise<X> {` closes the parameters first: keep going until a body block closes
            if s.rstrip().endswith(("{", "=>", ",", "(", ":")) and depth == 0 and j + 1 < end:
                continue
            return j
        if not opened and s.rstrip().endswith(";"):
            return j
    return end - 1


def _deco_start(lines, i):
    """Include the decorators and the doc comment right above a definition: the unbroken run of lines above it, up
    to a blank line, the end of the member before it, or the line that opens its class."""
    j = i
    while j > 0:
        prev = lines[j - 1].rstrip()
        st = prev.strip()
        if not st or prev in ("}", "  }") or st.endswith(";") or (st.endswith("{") and not st.startswith("@")):
            break
        j -= 1
    return j


def spans(path, text):
    """Code units of one file: [{"name", "kind", "start", "end", "cls"}] with 1-based inclusive line numbers."""
    lines = text.split("\n")
    out = []
    if path.endswith((".ts", ".tsx", ".js", ".jsx", ".mjs")):
        cls, cls_end = None, -1
        for i, line in enumerate(lines):
            if i > cls_end:
                cls = None
            m = _TS_TOP.match(line)
            if m:
                name = next(g for g in m.groups() if g)
                end = _block_end(lines, i)
                s = _deco_start(lines, i)
                if m.group(2):  # a class: the whole class, plus its header (decorators to the first method)
                    cls, cls_end = name, end
                    first = next((k for k in range(i + 1, end + 1) if _TS_METHOD.match(lines[k])
                                  and _TS_METHOD.match(lines[k]).group(1) not in _KEYWORDS - {"constructor"}
                                  and _TS_METHOD.match(lines[k]).group(1) != "constructor"), end)
                    first = _deco_start(lines, first) if first != end else end
                    out.append({"name": name, "kind": "class", "start": s + 1, "end": end + 1, "cls": None})
                    if first - 1 < end - 1:  # a class with methods also gets its header (decorators to the first one)
                        out.append({"name": name, "kind": "header", "start": s + 1, "end": max(i, first - 1) + 1,
                                    "cls": name})
                else:
                    kind = "function" if m.group(1) else ("type" if (m.group(3) or m.group(4)) else "const")
                    out.append({"name": name, "kind": kind, "start": s + 1, "end": end + 1, "cls": None})
                continue
            if cls:
                m = _TS_METHOD.match(line)
                if m and m.group(1) not in _KEYWORDS and not line.rstrip().endswith(";"):
                    end = _block_end(lines, i, cls_end + 1)
                    s = _deco_start(lines, i)
                    out.append({"name": m.group(1), "kind": "method", "start": s + 1, "end": end + 1, "cls": cls})
    elif path.endswith(".py"):
        stack = []
        for i, line in enumerate(lines):
            m = _PY_DEF.match(line)
            if not m:
                continue
            ind = len(m.group(1))
            end = i
            for k in range(i + 1, len(lines)):
                if lines[k].strip() and (len(lines[k]) - len(lines[k].lstrip())) <= ind:
                    break
                if lines[k].strip():
                    end = k
            s = i
            while s > 0 and lines[s - 1].strip().startswith("@"):
                s -= 1
            while stack and stack[-1][1] >= ind:
                stack.pop()
            cls = next((n for n, d, k in reversed(stack) if k == "class"), None)
            kind = "class" if m.group(2) == "class" else ("method" if cls else "function")
            out.append({"name": m.group(3), "kind": kind, "start": s + 1, "end": end + 1, "cls": cls})
            stack.append((m.group(3), ind, m.group(2)))
    elif path.endswith(".sql"):
        i = 0
        while i < len(lines):
            m = _SQL_START.match(lines[i].strip()) if not lines[i].startswith((" ", "\t")) else None
            if not m:
                i += 1
                continue
            what, name = m.group(1).lower(), m.group(2).strip('"')
            end = None
            if what in ("function", "procedure"):
                tag, seen = None, 0
                for k in range(i, len(lines)):
                    for t in re.findall(r"\$\w*\$", lines[k]):
                        if tag is None:
                            tag, seen = t, 1
                        elif t == tag:
                            seen += 1
                    if seen >= 2 and lines[k].rstrip().endswith(";"):
                        end = k
                        break
                    if seen >= 2 and k + 1 < len(lines) and lines[k + 1].strip().startswith(";"):
                        end = k + 1
                        break
            if end is None:
                depth = 0
                for k in range(i, len(lines)):
                    s = _strip_strings(lines[k].split("--")[0])
                    depth += s.count("(") - s.count(")")
                    if depth <= 0 and s.rstrip().endswith(";"):
                        end = k
                        break
            end = end if end is not None else len(lines) - 1
            short = name.split(".")[-1]
            out.append({"name": short, "kind": "sql-" + what, "start": i + 1, "end": end + 1, "cls": None,
                        "full": name})
            i = end + 1
    elif path.endswith(".prisma"):
        for i, line in enumerate(lines):
            m = _PRISMA.match(line)
            if m:
                end = next((k for k in range(i + 1, len(lines)) if lines[k].startswith("}")), len(lines) - 1)
                out.append({"name": m.group(2), "kind": "model" if m.group(1) == "model" else m.group(1),
                            "start": i + 1, "end": end + 1, "cls": None})
    return out


# ---------------------------------------------------------------- the index

_WORDS = re.compile(r"[A-Za-z][a-z0-9]+|[A-Z]+(?![a-z])")
_CALL = re.compile(r"(?:this\.(\w+)\.|\b(\w+)\.)?(\b[a-zA-Z_]\w*)\s*(?:<[^>()]*>)?\(")
_SQL_CALL = re.compile(r"\b(?:(\w+)\.)?(\w+)\s*\(")
_HTTP = re.compile(r"^\s*@(Get|Post|Put|Patch|Delete|All)\(\s*(?:'([^']*)'|\"([^\"]*)\")?\s*\)")
_ROLES_DECO = re.compile(r"@Roles\(([^)]*)\)")
_CONTROLLER = re.compile(r"@Controller\(\s*(?:'([^']*)'|\"([^\"]*)\")?")
_ROLE_CHECK = re.compile(r"@Roles\(|\brequire_?[Aa]dmin\b|\bis_?[Aa]dmin\b|\brequire_?[Rr]ole\b|\bhas_?[Rr]ole\b|"
                         r"\bisAdmin\b|\brole\s*(?:===?|<>|!==?|=)\s*['\"]\w+['\"]|\brole\s+in\s*\(|"
                         r"\bcan[A-Z]\w*\(|\bauthori[sz]e\w*\(|\bassert\w*(?:Role|Permission|Admin)\w*\(|"
                         r"\bpermission", re.I)
_ACTION_WORDS = {  # words a request uses -> words in the names of the code that does it
    "create": {"create", "add", "insert", "new", "save", "suggest", "invite", "submit", "post"},
    "add": {"create", "add", "insert", "save"}, "new": {"create", "add", "insert"},
    "created": {"create", "add", "insert"}, "creating": {"create"},
    "update": {"update", "edit", "change", "set", "save", "patch"}, "edit": {"update", "edit", "change", "set"},
    "change": {"update", "change", "set", "edit"}, "changed": {"update", "change", "set"},
    "delete": {"delete", "remove", "destroy"}, "remove": {"remove", "delete"}, "removed": {"remove", "delete"},
    "deleted": {"delete", "remove"},
    "cancel": {"cancel"}, "cancelled": {"cancel"}, "canceled": {"cancel"}, "cancelling": {"cancel"},
    "approve": {"approve", "update", "patch", "remove", "delete"}, "approved": {"approve", "update"},
    "reverse": {"reverse"}, "reversed": {"reverse"}, "deliver": {"deliver", "delivered"},
    "delivered": {"deliver", "delivered"}, "pay": {"pay", "payment"}, "paid": {"pay", "paid"},
    "invite": {"invite"}, "login": {"sign", "login", "callback"}, "sign": {"sign", "login", "callback"},
    "vote": {"vote", "votes", "cast"}, "picked": {"pick", "winner"}, "pick": {"pick", "winner"},
    "settle": {"settle"}, "check": {"check", "assert", "validate", "derive"},
    "checked": {"check", "assert", "validate", "derive"}, "total": {"total"}, "calculated": {"total", "derive"},
}


# words that ask how, not about what: they match code at random
_VAGUE = set(kg.toks("work works worked working out happen happens happening handle handles handled done decide decides "
                     "decided calculate calculates calculated compute computes computed figure figured get gets got "
                     "make makes made thing things way stuff happen system app"))


def _words(name):
    return {w.lower() for w in _WORDS.findall(name)}


class CodeIndex:
    """Every code unit in the graph's files, with what it calls and the role checks it makes."""

    def __init__(self, graph):
        self.graph = graph
        prof = graph.profile
        self.units = []
        self.by_name = defaultdict(list)
        self.by_path = defaultdict(list)
        self.role_consts = {}
        for path in sorted(graph.files):
            if not path.endswith(CODE_EXT) or prof.kind(path) != "code":
                continue
            text = graph.files[path]
            lines = text.split("\n")
            for m in re.finditer(r"export const (\w+)\s*=\s*\[([^\]]*)\]", text):
                if re.search(r"\b[Rr]ole\b", m.group(2)) or "ROLE" in m.group(1):
                    self.role_consts[m.group(1)] = [r.split(".")[-1].strip() for r in m.group(2).split(",")
                                                    if r.strip()]
            module = prof.module(path)
            for sp in spans(path, text):
                body = "\n".join(lines[sp["start"] - 1: sp["end"]])
                u = dict(sp, path=path, module=module, text=body, words=_words(sp["name"]),
                         toks=Counter(kg.toks(sp["name"] + " " + body)))
                u["id"] = f"{path}:{sp['start']}-{sp['end']}"
                self.units.append(u)
                self.by_name[sp["name"]].append(u)
                self.by_path[path].append(u)
        self.by_id = {u["id"]: u for u in self.units}
        # what each unit calls: a.b(...) / this.svc.b(...) / b(...) for a name another unit defines
        for u in self.units:
            calls = sorted(set(self._resolve_calls(u)))  # sorted: the same pack whatever the hash seed
            u["calls"] = calls
            u["role_check"] = bool(_ROLE_CHECK.search(u["text"])) and u["kind"] not in ("class", "model")
        self.fan_in = Counter(v for u in self.units for v in u["calls"])
        self._routes()
        n = len(self.units)
        df = Counter(t for u in self.units for t in u["toks"])
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.avg = sum(sum(u["toks"].values()) for u in self.units) / max(1, n)

    def _resolve_calls(self, u):
        """Unit ids this unit calls, resolved only where the call says which code it means: `this.name(` (same
        class), `this.fooService.name(` (a class named FooService), `name(` (a function in the same file or one the
        file imports by name), and in SQL `name(` or `schema.name(` (a database function). Calls on other objects,
        such as `tx.loan.create(` on the database client, are left out."""
        text, path = u["text"], u["path"]
        if path.endswith(".sql"):
            for m in _SQL_CALL.finditer(text):
                for v in self.by_name.get(m.group(2), ()):
                    if v["kind"] == "sql-function" and v["id"] != u["id"] and \
                            (not m.group(1) or (v.get("full") or "").startswith(m.group(1) + ".")):
                        yield v["id"]
            return
        imports = self._imports(path)
        fields = self._fields(path, u.get("cls"))
        for m in re.finditer(r"(?:\bthis\.(\w+)\.|\bthis\.|\b(\w+)\.|(?<![\w.]))([A-Za-z_]\w*)\s*(?:<[^>()]*>)?\(",
                             text):
            svc, obj, name = m.group(1), m.group(2), m.group(3)
            if name in _KEYWORDS or name == u["name"] and not svc:
                continue
            cands = self.by_name.get(name, ())
            if svc:  # this.bookReturnsService.returnBook( / this.returns.returnBook( with returns: BookReturnsService
                want = (fields.get(svc) or svc).lower()
                for v in cands:
                    if v["kind"] == "method" and v["cls"] and v["cls"].lower() == want:
                        yield v["id"]
            elif m.group(0).startswith("this."):
                for v in cands:
                    if v["kind"] == "method" and v["cls"] == u.get("cls") and v["path"] == path:
                        yield v["id"]
            elif obj is None:
                for v in cands:
                    if v["kind"] in ("function", "const") and (v["path"] == path or name in imports):
                        if v["path"] == path or imports.get(name) in (None, v["path"]):
                            yield v["id"]
            # obj.name( on anything else: a library or the database client, not code we can follow

    def _fields(self, path, cls):
        """Constructor-injected fields of a class: `private readonly returns: BookReturnsService` -> returns."""
        if not cls:
            return {}
        cache = self.__dict__.setdefault("_fld", {})
        key = (path, cls)
        if key not in cache:
            head = next((u for u in self.by_path.get(path, ()) if u["kind"] in ("class",) and u["name"] == cls), None)
            text = head["text"] if head else ""
            m = re.search(r"constructor\s*\(([^)]*)\)", text, re.S)
            cache[key] = dict(re.findall(r"(?:private|public|protected|readonly)\s+(?:readonly\s+)?(\w+)\s*:\s*(\w+)",
                                         m.group(1))) if m else {}
        return cache[key]

    def _imports(self, path):
        """Names a file imports from its own code (`import { a, b } from './x'`): name -> resolved path or None."""
        cache = self.__dict__.setdefault("_imp", {})
        if path in cache:
            return cache[path]
        out = {}
        for m in re.finditer(r"import\s*(?:type\s*)?\{([^}]*)\}\s*from\s*['\"]([^'\"]+)['\"]",
                             self.graph.files.get(path, "")):
            src = m.group(2)
            target = None
            if src.startswith("."):
                base = posixpath.normpath(posixpath.join(posixpath.dirname(path), src))
                for ext in (".ts", ".tsx", ".js", "/index.ts", "/index.tsx"):
                    if base + ext in self.graph.files:
                        target = base + ext
                        break
            for part in m.group(1).split(","):
                nm = part.strip().split(" as ")[-1].strip()
                if nm:
                    out[nm] = target
        cache[path] = out
        return out

    def _routes(self):
        """Nest controller handlers (@Get/@Post... with @Roles, or the class's @Roles), Next.js route handlers,
        server actions and database functions, each with the roles it allows."""
        for path, us in self.by_path.items():
            text = self.graph.files[path]
            ctl = _CONTROLLER.search(text)
            base = (ctl.group(1) or ctl.group(2) or "") if ctl else None
            heads = {u["cls"]: u for u in us if u["kind"] == "header"}
            for u in us:
                u["route"], u["roles"] = None, None
                if u["kind"] == "method" and base is None:
                    roles = _ROLES_DECO.search("\n".join(u["text"].split("\n")[:12]))
                    if roles:  # a role check on a method that serves no route we can see
                        u["route"] = f"method {u['cls']}.{u['name']}"
                        u["roles"] = self._expand(roles.group(1))
                elif u["kind"] == "method" and base is not None:
                    deco = u["text"].split("\n")
                    http = next((m for m in map(_HTTP.match, deco) if m), None)
                    if http:
                        sub = http.group(2) or http.group(3) or ""
                        u["route"] = f"{http.group(1).upper()} /{'/'.join(p for p in (base, sub) if p)}"
                        roles = _ROLES_DECO.search("\n".join(deco[:12]))
                        h = heads.get(u["cls"])
                        if not roles and h:
                            roles = _ROLES_DECO.search(h["text"])
                            u["roles_from"] = h["id"]
                        u["roles"] = self._expand(roles.group(1)) if roles else None
                        u["role_check"] = u["role_check"] or bool(roles)
                elif u["kind"] == "function" and re.search(r"(^|/)route\.(ts|js)$", path) and \
                        u["name"] in ("GET", "POST", "PUT", "PATCH", "DELETE"):
                    seg = re.sub(r"^(?:.*/)?app/", "", posixpath.dirname(path))
                    seg = re.sub(r"/?\(\w+\)", "", seg)  # route groups like (home) are not part of the URL
                    u["route"] = f"{u['name']} /{seg}"
                elif u["kind"] == "function" and re.search(r"^['\"]use server['\"]", text, re.M):
                    u["route"] = f"server action {u['name']}"
                elif u["kind"] == "sql-function" and (u.get("full") or "").startswith("public."):
                    u["route"] = f"database function {u.get('full')}"
                if u.get("route") and u["roles"] is None and u["role_check"]:
                    u["roles"] = self._roles_in_body(u)

    def _expand(self, arg):
        out = []
        for part in arg.split(","):
            part = part.strip()
            if part.startswith("..."):
                out += self.role_consts.get(part[3:], [part[3:]])
            elif part:
                out.append(part.split(".")[-1].strip("'\""))
        return out

    def _roles_in_body(self, u):
        t = u["text"]
        if re.search(r"require_?[Aa]dmin|is_?[Aa]dmin\(|isAdmin|role\s*(?:<>|!==?)\s*'admin'", t):
            return ["admin only"]
        m = re.findall(r"role\s*(?:===?|=)\s*['\"](\w+)['\"]", t)
        return sorted(set(m)) or ["checks a role"]

    # ------------------------------------------------------------ scoring

    def lexical(self, query_toks, u):
        s = 0.0
        L = sum(u["toks"].values())
        for t, qn in query_toks.items():
            f = u["toks"].get(t)
            if f:
                s += qn * self.idf.get(t, 0) * f * 2.2 / (f + 1.2 * (0.25 + 0.75 * L / max(1, self.avg)))
        return s


def index_for(graph):
    ix = getattr(graph, "_code_index", None)
    if ix is None:
        ix = CodeIndex(graph)
        graph._code_index = ix
    return ix


# ---------------------------------------------------------------- finding the answering code

def _named(graph, seeds, prompt=""):
    """Modules, entities and symbols the request itself names. Longest match wins: "book return" names the
    BookReturn entity and the book-returns module, not also Book and books."""
    low = prompt.lower()
    hits = []
    for a, hub in list(graph.aliases.items()):
        for m in re.finditer(r"\b" + re.escape(a) + r"s?\b", low):
            hits.append((m.start(), m.end(), hub))
    keep = [h for h in hits if not any(o[0] <= h[0] and h[1] <= o[1] and (o[1] - o[0]) > (h[1] - h[0])
                                       for o in hits)]
    keep.sort()
    mods = {h[2].split(":", 1)[1] for h in keep if h[2].startswith("module:")}
    ents = {h[2].split(":", 1)[1] for h in keep if h[2].startswith("entity:")}
    graph._primary = keep[0][2].split(":", 1)[1] if keep else None  # what the request is mainly about
    syms = {n.split(":", 1)[1] for n, v in seeds.items() if n.startswith("symbol:") and v >= 1.0}
    for e in list(ents):  # an entity names its module too: BookReturn -> book-returns
        for hub in set(graph.aliases.values()):
            if hub.startswith("module:") and _same_thing(e, hub.split(":", 1)[1]):
                mods.add(hub.split(":", 1)[1])
    for m in list(mods):  # and a module its entity: book-returns -> BookReturn
        for e in getattr(graph, "entities", []):
            if _same_thing(e, m):
                ents.add(e)
    return mods, ents, syms


def _norm(s):
    w = re.sub(r"(?<!^)([A-Z])", r" \1", s).lower().replace("_", " ").replace("-", " ").split()
    return " ".join(x[:-3] + "y" if x.endswith("ies") and len(x) > 4 else
                    (x[:-1] if x.endswith("s") and not x.endswith("ss") and len(x) > 3 else x) for x in w)


def _same_thing(a, b):
    return _norm(a) == _norm(b)


def _action_words(prompt):
    out = set()
    for w in re.findall(r"[a-z]+", prompt.lower()):
        out |= _ACTION_WORDS.get(w, set())
    return out


def find(graph, prompt, seeds, score, rtype, diff=""):
    """Code units that answer the request, best first, each with a score and a reason."""
    ix = index_for(graph)
    mods, ents, syms = _named(graph, seeds, prompt)
    acts = _action_words(prompt)
    q = Counter(kg.toks(prompt))
    # the words that say what about it: the request's words minus those that only name the module or entity, which
    # every unit of that module shares ("how does a book return change the fee" -> fee, change)
    naming = set()
    for m in mods:
        naming |= set(kg.toks(m.replace("-", " ")))
    for e in ents:
        naming |= set(kg.toks(re.sub(r"(?<!^)([A-Z])", r" \1", e).replace("_", " ")))
    q = Counter({t: n for t, n in q.items() if t not in _VAGUE}) or q
    content = {t: (0.35 if t in naming else 1.0) for t in q}
    lex = {u["id"]: ix.lexical(content, u) for u in ix.units}
    only = {t: 1.0 for t in q if t not in naming} if rtype != "feature" else {}  # a new field isn't in the code yet
    lex_in = {u["id"]: ix.lexical(only, u) for u in ix.units if u["module"] in mods} if only else {}
    top_in = max(lex_in.values(), default=0) or 1.0
    primary = getattr(graph, "_primary", None)
    prim_mods = {m for m in mods if primary and (m == primary or _same_thing(m, primary))}
    top_lex = max(lex.values(), default=0) or 1.0
    # the graph walk's score of the chunks each unit overlaps
    by_path = defaultdict(list)
    for cid, sc in score.items():
        c = graph.by_id.get(cid)
        tail = cid.rsplit(":", 1)[-1]
        if c and c["kind"] == "code" and c.get("path") and tail.isdigit():
            by_path[c["path"]].append((int(tail), sc))

    def walk_score(u):
        best = 0.0
        for start, sc in by_path.get(u["path"], ()):
            if start <= u["end"] and start + 70 > u["start"]:
                best = max(best, sc)
        return min(1.0, best)

    cand = {}

    def put(u, s, why):
        if u["kind"] == "class" and u["end"] - u["start"] > 80:
            return  # a whole large class is too much: its methods and header stand in for it
        if s > cand.get(u["id"], (0, ""))[0]:
            cand[u["id"]] = (s, why)

    ent_words = {_norm(e) for e in ents}
    prof = graph.profile
    lex_w = 1.2 if rtype == "feature" else 2.0  # a new field is found by structure more than by words
    for u in ix.units:
        s = lex_w * lex[u["id"]] / top_lex
        why = "matches the request's words"
        in_mod = u["module"] in mods
        name_n = _norm(u["name"])
        if in_mod:
            s += 0.4 if (u["module"] in prim_mods or not prim_mods) else 0.15
            why = "in a module the request names"
            if lex_in.get(u["id"]):  # the best match for what the request asks, inside the module it names
                s += 1.0 * lex_in[u["id"]] / top_in * (1.0 if u["module"] in prim_mods or not prim_mods else 0.5)
                why = "about what the request asks, in the module it names"
        side = prof.scope(u["path"])
        if side == "scope:api":  # the server side holds the rules a question is about
            s += 0.3 if rtype in ("question", "permission", "fix") else 0.15
        elif side == "scope:web" and rtype in ("question", "permission"):
            s -= 0.3
        elif side == "scope:web" and rtype == "feature":
            s -= 0.15  # a new field starts at the model, its request shape and the code that writes it
        if in_mod and any(len(w) >= 5 and any(n.startswith(w) or w.startswith(n) for n in naming if len(n) >= 5)
                          for w in u["words"]):
            s += 0.4  # named after what the request is about: renewal_rules for "the renewals"
        if u["name"] in syms:
            s += 1.5
            why = "named in the request"
        if acts and u["kind"] in ("method", "function", "sql-function") and (u["words"] & acts):
            s += 0.9 if in_mod else 0.2
            if in_mod:
                why = "does what the request asks, in the module it names"
        if any(ew and ew in name_n for ew in ent_words) and u["kind"] in ("model", "sql-table", "class", "function",
                                                                          "sql-function", "method"):
            s += 0.5
        if rtype == "permission" and u["kind"] == "sql-policy":
            target = u["text"].split(" on ", 1)[-1].split()[0] if " on " in u["text"] else ""
            if any(_norm(e) == _norm(target.split(".")[-1]) for e in ents):
                s += 1.6 if u["words"] & acts else 0.9
                why = "the row-level security policy on this table"
        if rtype == "permission" and u["role_check"]:
            s += 1.0 if in_mod else 0.3
            if in_mod:
                why = "the role check for this action"
        if u["kind"] == "const" and u["name"] not in syms:
            s -= 0.4
        elif u["kind"] == "type":
            s -= 0.2
        s += 0.3 * walk_score(u)
        if u["kind"] == "header":
            s -= 0.5  # headers come in through their methods
        n_lines = u["end"] - u["start"] + 1
        if n_lines > 40:
            s -= 0.15 * math.log2(n_lines / 40)  # a long unit costs more of the pack: it must earn it
        put(u, s, why)

    # a new field touches the model, its create/update DTOs and the code that writes it
    if rtype in ("feature", "fix") and ents:
        for u in ix.units:
            if u["module"] in mods and u["kind"] in ("method", "function", "sql-function") and \
                    prof.scope(u["path"]) == "scope:api" and u["words"] & {"create", "update", "add", "insert"}:
                put(u, 2.6 if "create" in u["words"] or "add" in u["words"] else 2.2, "writes this model")
            n = _norm(u["name"])
            for ew in ent_words:
                if u["kind"] in ("model", "sql-table") and n == ew:
                    put(u, 3.0, "the data model the request changes")
                elif u["kind"] == "class" and re.fullmatch(r"(create|update) " + re.escape(ew) + r"( dto| input)?", n):
                    put(u, 2.6 if n.startswith("create") else 2.0, "the request shape for this model")
                elif u["kind"] in ("const", "function") and n.endswith("schema") and ew in n:
                    put(u, 2.4, "the request shape for this model")
    # follow the call path from the best units: controller -> service -> helper
    ranked = sorted(cand.items(), key=lambda kv: -kv[1][0])
    for uid, (s, _) in ranked[:8]:
        u = _unit(ix, uid)
        for vid in u.get("calls", ()):
            v = ix.by_id[vid]
            fan = ix.fan_in[vid]
            if v["kind"] in ("class", "header") or fan > 20:
                continue  # plumbing that half the code calls (a database client, a form-state helper) says little
            # a callee about the same thing (its words match the request) or, for "who can", a role check, keeps
            # most of its caller's score; generic helpers keep half
            rel = 1.0 if (rtype == "permission" and v["role_check"]) else 0.5 + 0.5 * min(1.0, 2 * lex[vid] / top_lex)
            w = (0.8 if v["module"] == u["module"] else 0.7) * rel
            put(v, s * w, f"called by {u['name']}")
        if rtype == "permission" and u.get("roles_from"):
            h = _unit(ix, u["roles_from"])
            if h:
                put(h, s * 0.9, "the class-wide role check")
    out = []
    for uid, (s, why) in sorted(cand.items(), key=lambda kv: (-kv[1][0], kv[0])):
        if s <= 0.35:
            break
        out.append((_unit(ix, uid), s, why))
    return out


def _unit(ix, uid):
    return ix.by_id.get(uid)


def unit_piece(u, why, max_lines):
    lines = u["text"].split("\n")
    end = u["end"]
    if len(lines) > max_lines:
        lines = lines[:max_lines] + [f"    ... ({len(u['text'].splitlines()) - max_lines} more lines)"]
        end = u["start"] + max_lines - 1
    text = f"[{u['path']}:{u['start']}-{u['end']} {u['name']}: {why}]\n" + "\n".join(lines)
    return {"id": u["id"], "kind": "code", "text": text, "tokens": kg.tok_estimate(text), "path": u["path"],
            "lines": (u["start"], end), "unit": True}


def route_index(graph, prompt, seeds, rtype, budget_tokens):
    """Routes, server actions and database functions of the named modules (or, for a permission question with no
    module named, those whose names match the request), with the roles each allows."""
    ix = index_for(graph)
    mods, ents, _ = _named(graph, seeds, prompt)
    acts = _action_words(prompt)
    rows = []
    for u in ix.units:
        if not u.get("route"):
            continue
        hit = u["module"] in mods or (not mods and (u["words"] & acts))
        if not hit:
            continue
        roles = ", ".join(u["roles"]) if u.get("roles") else ("no role check found" if rtype == "permission"
                                                               else "")
        rows.append((0 if u["words"] & acts else 1, u["path"], u["start"],
                     f"- {u['route']}" + ("" if u["route"].startswith("method ") else f" -> {u['name']}") +
                     (f" (roles: {roles})" if roles else "") +
                     f" [{u['path']}:{u['start']}]"))
    if not rows:
        return None
    rows.sort()
    lines, used = [], 0
    for _, _, _, r in rows:
        t = kg.tok_estimate(r)
        if used + t > budget_tokens:
            break
        lines.append(r)
        used += t
    head = "[routes and role checks of the code the request is about, read from the code]"
    pols = []
    if rtype == "permission":  # row-level security policies on the named tables
        for u in ix.units:
            if u["kind"] == "sql-policy" and any(_norm(e) in _norm(u["text"].split(" on ", 1)[-1].split()[0])
                                                 for e in ents):
                pols.append(f"- policy \"{u['name']}\" [{u['path']}:{u['start']}]")
    text = head + "\n" + "\n".join(lines + pols[:6])
    return {"id": "route-index", "kind": "code", "text": text, "tokens": kg.tok_estimate(text), "path": None,
            "files": sorted({r[1] for r in rows})}


def diff_pieces(graph, diff, exclude=(), max_lines=80):
    """The code a diff changes, as it stands at the graph's commit: for source files, the whole unit (method,
    function, SQL function) around each changed range if it is short enough, else the range with 12 lines on each
    side; for tests, the range with 4 lines on each side. Source first, in the diff's order."""
    from .graph import parse_diff
    ix = index_for(graph)
    src, tests = [], []
    for path, ranges in parse_diff(diff)["files"].items():
        if path not in graph.files or not graph.profile.keep(path) or (exclude and path.startswith(tuple(exclude))):
            continue
        lines = graph.files[path].split("\n")
        is_test = graph.profile.kind(path) == "test"
        wins = []
        for a, b in ranges:
            a, b = max(1, a), max(1, a, b)
            unit = None
            if not is_test:
                inside = [u for u in ix.by_path.get(path, ()) if u["start"] <= a and b <= u["end"]
                          and u["kind"] not in ("class",) and u["end"] - u["start"] < max_lines]
                unit = min(inside, key=lambda u: u["end"] - u["start"], default=None)
            if unit:
                wins.append([unit["start"], unit["end"], unit["name"]])
            else:
                pad = 4 if is_test else 12
                wins.append([max(1, a - pad), min(len(lines), b + pad), None])
        wins.sort()
        merged = []
        for w in wins:
            if merged and w[0] <= merged[-1][1] + 1:
                merged[-1][1] = max(merged[-1][1], w[1])
                merged[-1][2] = merged[-1][2] or w[2]
            else:
                merged.append(w)
        for a, b, name in merged:
            body = "\n".join(lines[a - 1:b])
            label = f"{name}: changed by the diff" if name else "around the diff's changed lines"
            text = f"[{path}:{a}-{b} {label}]\n{body}"
            (tests if is_test else src).append({"id": f"{path}:{a}-{b}", "kind": "test" if is_test else "code",
                                                "text": text, "tokens": kg.tok_estimate(text), "path": path,
                                                "lines": (a, b), "unit": True, "why": "code the diff changes"})
    return src + tests


# ---------------------------------------------------------------- uncommitted changes

def working_diff(repo, max_chars=60000):
    """The uncommitted changes (staged and not) against the last commit, and the names of new untracked files."""
    try:
        d = subprocess.run(["git", "-C", repo, "diff", "HEAD", "--no-color", "--no-ext-diff"], capture_output=True,
                           text=True, timeout=20).stdout
        new = subprocess.run(["git", "-C", repo, "ls-files", "--others", "--exclude-standard"], capture_output=True,
                             text=True, timeout=20).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return "", []
    return d[:max_chars], new[:50]


def piece_lines(c):
    """(path, start, end) of a code piece: a unit's own range, or a chunk's range up to the next chunk's start."""
    if c.get("lines"):
        return c["path"], c["lines"][0], c["lines"][1]
    return None


def ext_of(path):
    return os.path.splitext(path or "")[1]
