"""The project profile: what Cognify reads from a repo's own layout instead of assuming one project's folders.

Found from the file list at a commit and a few small files (package.json, pnpm-workspace.yaml, pyproject.toml):

  languages     TypeScript and Python
  workspaces    npm/pnpm workspaces and Python projects, each marked api, web or lib from its dependencies
  modules       feature folders: src/modules/<m> (NestJS), src/features/<m>, Next.js app routes, a name that shows up
                in two or more layers of one app (src/server/orders, src/hooks/orders, src/types/orders.ts), Python
                packages, and packages/<p>
  schema        Prisma schema files, or SQL migrations when there is no Prisma schema
  rules         CLAUDE.md, AGENTS.md, .claude/rules, docs/conventions.md, CONTRIBUTING.md, CODEOWNERS; and, as
                rule sections, a design or style guide (DESIGN.md, STYLEGUIDE.md...) and README sections headed
                "... rules", "conventions", "guidelines" or "standards" (rule_section)
  decisions     ADR folders (adr, adrs, decisions) and files named for decisions

A .cognify.toml at the repo's root (read from the commit, so it travels with the code) corrects any of it; the file
named by COGNIFY_TOML, kept outside the repo, does the same. Stdlib only.
"""
import fnmatch, hashlib, json, os, posixpath, re

CONFIG_NAME = ".cognify.toml"

# Files never worth reading: generated clients, lock files, build output, binaries, secrets.
EXCLUDE = [
    r"^packages/api-client/generated/", r"pnpm-lock\.yaml$", r"^GRAPH_REPORT\.md$", r"^Design/",
    r"/migrations/", r"node_modules/", r"\.(png|jpg|jpeg|gif|svg|ico|lock|woff2?|ttf|pdf|html|css|js|mjs|cjs|map)$",
    r"LICENSE", r"\.env", r"\.nvmrc$", r"^\.cursor/", r"\.d\.ts$", r"next-env",
    r"(^|/)(dist|build|\.next|out|coverage|__pycache__|\.venv|venv|vendor|\.turbo)/",
]
INCLUDE_EXT = (".md", ".ts", ".tsx", ".prisma", ".yml", ".yaml", ".json")
KEEP_JSON = {"package.json", "turbo.json", "factory.config.json", "settings.json"}
TS_EXT, PY_EXT = (".ts", ".tsx"), (".py",)
# Never read, not even when .cognify.toml includes them: environment files, keys, credentials.
_SENSITIVE = re.compile(r"(^|/)(\.env(\.[^/]*)?|\.npmrc|\.pypirc|\.netrc|id_(rsa|ed25519|ecdsa)[^/]*|"
                        r"[^/]*\.(pem|key|p12|pfx|keystore)|[^/]*(secret|credential)[^/]*\.(json|ya?ml|toml|txt))$", re.I)

# M5: rules that live in docs. A guide named for conventions, at the root or in docs/, is rules throughout; in the
# README and other top-level docs, only the sections whose heading says rules, conventions, guidelines or standards.
_RULE_GUIDE = re.compile(r"(design|conventions?|style[-_ ]?guide|guidelines|(coding[-_ ])?standards)\.md", re.I)
_RULE_HEADING = re.compile(r"\b(rules?|conventions?|guidelines?|standards)\b", re.I)

_TS_TEST = re.compile(r"\.(spec|test|e2e-spec)\.tsx?$")
_PY_TEST = re.compile(r"(^|/)(test_[^/]*|[^/]*_test|conftest)\.py$")
_TEST_DIR = re.compile(r"(^|/)(tests|__tests__)/")

API_DEPS = ("@nestjs/core", "express", "fastify", "koa", "hono", "@hapi/hapi",
            "fastapi", "flask", "django", "starlette", "litestar", "aiohttp", "sanic")
WEB_DEPS = ("next", "react", "vue", "svelte", "vite", "@angular/core", "react-native", "expo", "streamlit", "gradio")
# Folder and file names that group code by kind, not by feature: never a module on their own.
NOT_FEATURES = {"common", "shared", "utils", "util", "lib", "libs", "helpers", "misc", "core", "ui", "index", "main",
                "app", "assets", "styles", "public", "config", "constants", "types", "api", "test", "tests", "src",
                "__init__", "__main__", "conftest", "setup", "layout", "page", "route", "loading", "error"}
CONTAINERS = ("experiments", "examples")  # top-level folders whose subfolders are modules of their own
MONEY_WORDS = re.compile(r"(amount|price|cost|fee|budget|balance|total|paisa|cents|pence|salary|wage|limit)", re.I)


def _git_paths_reader(repo, commit):
    import subprocess

    def read(path):
        r = subprocess.run(["git", "-C", repo, "show", f"{commit}:{path}"], capture_output=True)
        return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None
    return read


# ---------------------------------------------------------------- a small TOML reader (Python 3.9 has no tomllib)

def parse_toml(text):
    """The subset .cognify.toml needs: [tables], key = "string" | number | true/false | ["array", ...] (may span
    lines), and # comments. Uses tomllib when the Python has it."""
    try:
        import tomllib  # Python 3.11+
        return tomllib.loads(text)
    except ImportError:
        pass
    out = {}
    cur, pending = out, ""
    for raw in text.split("\n"):
        line = _strip_comment(raw).strip()
        if pending:  # an array that spans lines
            pending += " " + line
            if pending.count("[") > pending.count("]"):
                continue
            line, pending = pending, ""
        if not line:
            continue
        m = re.fullmatch(r"\[([A-Za-z0-9_.\-]+)\]", line)
        if m:
            cur = out
            for part in m.group(1).split("."):
                cur = cur.setdefault(part, {})
            continue
        m = re.fullmatch(r'("?)([A-Za-z0-9_.\-/*]+)\1\s*=\s*(.+)', line)
        if not m:
            raise ValueError(f"{CONFIG_NAME}: can't read line {raw!r}")
        val = m.group(3).strip()
        if val.startswith("[") and val.count("[") > val.count("]"):
            pending = line
            continue
        cur[m.group(2)] = _toml_value(val)
    return out


def _strip_comment(line):
    out, q = [], None
    for ch in line:
        if q:
            out.append(ch)
            if ch == q:
                q = None
        elif ch in "\"'":
            q = ch
            out.append(ch)
        elif ch == "#":
            break
        else:
            out.append(ch)
    return "".join(out)


def _toml_value(v):
    if v.startswith("["):
        inner = v.strip()[1:-1]
        return [_toml_value(x.strip()) for x in re.findall(r'"[^"]*"|\'[^\']*\'|[^,\s][^,]*', inner) if x.strip()]
    if v[:1] in "\"'":
        return v[1:-1]
    if v in ("true", "false"):
        return v == "true"
    try:
        return int(v)
    except ValueError:
        return v


# ---------------------------------------------------------------- the profile

class Profile:
    """Everything layout-specific that the corpus and the graph ask about one path."""

    def __init__(self, paths, read, config=None):
        self.paths = sorted(paths)
        pset = set(self.paths)
        cfg = config if config is not None else _load_config(read)
        self.config = cfg
        self.errors = []
        # languages
        ts = sum(1 for p in self.paths if p.endswith(TS_EXT) and not p.endswith(".d.ts"))
        py = sum(1 for p in self.paths if p.endswith(PY_EXT))
        py_marker = any(posixpath.basename(p) in ("pyproject.toml", "setup.py", "setup.cfg") and p.count("/") <= 2
                        for p in self.paths)
        langs = []
        if ts:
            langs.append("typescript")
        if py and (py_marker or py >= 0.3 * (ts + py)):
            langs.append("python")
        if isinstance(cfg.get("languages"), list):
            langs = [x for x in ("typescript", "python") if x in [str(v).lower() for v in cfg["languages"]]]
        self.languages = tuple(langs)
        self.workspaces = self._workspaces(read)
        # schema: Prisma first; SQL migrations only when the repo has no Prisma schema
        prisma = sorted((p for p in self.paths if p.endswith(".prisma")), key=lambda p: (not p.endswith("schema.prisma"), p))
        sql = [p for p in self.paths if p.endswith(".sql") and re.search(r"(^|/)(migrations|schema)(/|\.sql$)", p)]
        if cfg.get("schema"):
            globs = _list(cfg["schema"])
            picked = [p for p in self.paths if _match(p, globs)]
            prisma = [p for p in picked if p.endswith(".prisma")]
            sql = [p for p in picked if p.endswith(".sql")]
        self.schema_kind = "prisma" if prisma else ("sql" if sql else None)
        self.schema_files = prisma if prisma else sql
        self._sql_schema = set(sql) if self.schema_kind == "sql" else set()
        self._include = _list(cfg.get("include"))
        self._exclude = _list(cfg.get("exclude"))
        self._rules = _list(cfg.get("rules"))
        self._decisions = _list(cfg.get("decisions"))
        self.always = ["CLAUDE.md", "docs/conventions.md", ".claude/rules/general.md", ".claude/rules/testing.md"]
        self.always += sorted((p for p in pset if posixpath.basename(p) == "AGENTS.md"), key=lambda p: (p.count("/"), p))
        self.always += [p for p in _list(cfg.get("always")) if p not in self.always]
        self._module_cfg = {k: _list(v) for k, v in (cfg.get("modules") or {}).items() if isinstance(v, (list, str))}
        self._scope_cfg = {k: _list(v) for k, v in (cfg.get("scopes") or {}).items() if isinstance(v, (list, str))}
        self._find_modules()
        # top-level folders that hold source files: the prefixes a path mention in text can start with
        top = {"apps", "packages", "docs"}
        for p in self.paths:
            if "/" in p and not p.startswith(".") and p.endswith(self._src_ext()) and self.keep(p):
                top.add(p.split("/", 1)[0])
        self.path_prefixes = tuple(sorted(top))
        self.path_re = re.compile(r"(?:" + "|".join(map(re.escape, self.path_prefixes)) +
                                  r")/[\w\-./\[\]()]+\.\w+|[\w\-]+\.(?:service|controller|util|dto|module)\.ts")
        self.key = hashlib.sha1(json.dumps(self.describe(), sort_keys=True).encode()).hexdigest()[:10]

    # ------------------------------------------------------------ detection

    def _src_ext(self):
        ext = TS_EXT + (".prisma",)
        if "python" in self.languages:
            ext += PY_EXT
        if self.schema_kind == "sql":
            ext += (".sql",)
        return ext

    def _workspaces(self, read):
        """npm/pnpm workspaces and Python projects; the root when there are none."""
        dirs_with = {}
        for p in self.paths:
            b = posixpath.basename(p)
            if b in ("package.json", "pyproject.toml", "setup.py", "setup.cfg"):
                dirs_with.setdefault(posixpath.dirname(p), set()).add(b)
        globs = []
        root_pkg = _json(read("package.json")) if "package.json" in self.paths else None
        if root_pkg:
            w = root_pkg.get("workspaces")
            globs += w if isinstance(w, list) else (w or {}).get("packages", []) if isinstance(w, dict) else []
        if "pnpm-workspace.yaml" in self.paths:
            globs += re.findall(r"^\s*-\s*['\"]?([^'\"\n#]+?)['\"]?\s*$", read("pnpm-workspace.yaml") or "", re.M)
        # every folder that matches a workspace glob counts, with or without its own package.json
        all_dirs = {posixpath.dirname(p) for p in self.paths}
        for d in list(all_dirs):
            while d:
                d = posixpath.dirname(d)
                all_dirs.add(d)
        found = []
        pos = [g for g in globs if not g.strip().startswith("!")]
        neg = [g.strip()[1:] for g in globs if g.strip().startswith("!")]
        for d in sorted(all_dirs - {""}):
            if any(_glob_dir(d, g) for g in pos) and not any(_glob_dir(d, g) for g in neg):
                found.append(d)
            elif dirs_with.get(d, set()) & {"pyproject.toml", "setup.py", "setup.cfg"} and d.count("/") <= 2:
                found.append(d)
        if not found and "" in dirs_with:
            found = [""]
        out = []
        for d in found:
            files = dirs_with.get(d, set())
            deps = {}
            if "package.json" in files:
                pkg = _json(read(posixpath.join(d, "package.json"))) or {}
                for k in ("dependencies", "devDependencies", "peerDependencies"):
                    deps.update(pkg.get(k) or {})
            for marker in ("pyproject.toml", "setup.cfg", "setup.py"):
                if marker in files:
                    for name in _python_deps(read(posixpath.join(d, marker)) or ""):
                        deps[name] = "*"
            nm = posixpath.basename(d).lower()
            # packages/<p> stays a library (as before): a shared UI kit there uses React without being the web app
            kind = "lib" if d.startswith("packages/") else (
                "api" if any(x in deps for x in API_DEPS) else "web" if any(x in deps for x in WEB_DEPS) else
                "api" if nm in ("api", "server", "backend") else "web" if nm in ("web", "frontend", "client") else None)
            out.append({"path": d, "name": posixpath.basename(d) or "(root)", "kind": kind,
                        "python": bool(files & {"pyproject.toml", "setup.py", "setup.cfg"}), "next": "next" in deps})
        return out

    def _ws_of(self, path):
        best = None
        for w in self.workspaces:
            if w["path"] == "" or path.startswith(w["path"] + "/"):
                if best is None or len(w["path"]) > len(best["path"]):
                    best = w
        return best

    def _dirs(self, prefix):
        """Immediate subfolders and files of a folder: (folders, files)."""
        dirs, files = set(), set()
        n = len(prefix)
        for p in self.paths:
            if p.startswith(prefix):
                rest = p[n:]
                if "/" in rest:
                    dirs.add(rest.split("/", 1)[0])
                else:
                    files.add(rest)
        return dirs, files

    def _find_modules(self):
        """Module rules per workspace: (prefix, how) pairs, checked longest prefix first."""
        self.rules_by_ws = []  # (src prefix, mode, extra)
        self.layered = {}  # src prefix -> {name: set of layer prefixes}
        self.py_roots = []
        pset = set(self.paths)
        for w in self.workspaces:
            if w["path"].startswith("packages/"):
                continue  # packages/<p> is a module of its own (below)
            base = (w["path"] + "/") if w["path"] else ""
            src = base + "src/" if any(p.startswith(base + "src/") for p in self.paths) else base
            dirs, _ = self._dirs(src)
            modes = [m for m in ("modules", "features") if m in dirs]
            app = None
            for cand in (src + "app/", base + "app/"):
                if any(p.startswith(cand) and posixpath.basename(p).startswith(("page.", "layout.", "route."))
                       for p in self.paths):
                    app = cand
                    break
            layered = {}
            if not modes:
                layers = [d for d in dirs if d not in ("app", "assets", "styles", "public", "i18n", "messages")]
                seen = {}
                for layer in layers:
                    sub_dirs, sub_files = self._dirs(f"{src}{layer}/")
                    names = set(sub_dirs) | {_stem(f) for f in sub_files if f.endswith(self._src_ext())}
                    for nm in names:
                        if nm and nm.lower() not in NOT_FEATURES and not nm.startswith((".", "_", "[", "(")):
                            seen.setdefault(nm, set()).add(f"{src}{layer}/")
                if app:
                    for seg in self._app_segments(app):
                        seen.setdefault(seg, set()).add(app)
                layered = {nm: ls for nm, ls in seen.items() if len(ls) >= 2}
            self.rules_by_ws.append({"ws": w, "base": base, "src": src, "modes": modes, "app": app,
                                     "layered": layered})
        # Python packages: a folder with __init__.py whose parent has none
        if "python" in self.languages:
            inits = {posixpath.dirname(p) for p in self.paths if posixpath.basename(p) == "__init__.py"}
            for d in sorted(inits):
                if posixpath.dirname(d) not in inits:
                    subs = sorted(x for x in inits if posixpath.dirname(x) == d)
                    _, files = self._dirs(d + "/")
                    flat = sorted(_stem(f) for f in files if f.endswith(".py") and _stem(f) not in NOT_FEATURES)
                    self.py_roots.append({"path": d, "subpackages": [posixpath.basename(s) for s in subs], "files": flat})
        self.containers = [c for c in CONTAINERS if any(p.startswith(c + "/") and p.count("/") >= 2 for p in pset)]
        self._names = set()
        for r in self.rules_by_ws:
            self._names |= set(r["layered"])
        for r in self.py_roots:
            self._names |= set(r["subpackages"]) | set(r["files"])

    def _app_segments(self, app):
        segs = set()
        for p in self.paths:
            if p.startswith(app):
                seg = _route_module(p[len(app):])
                if seg:
                    segs.add(seg.strip("()"))  # (home)/page.tsx counts as the app layer of "home"
        return segs

    # ------------------------------------------------------------ per path

    def keep(self, path):
        """Whether a file goes into the corpus. Secrets and keys never do, whatever .cognify.toml says."""
        if _SENSITIVE.search(path) or path.startswith(".cognify/"):
            return False  # .cognify/notes.md is read as notes (notes.py), never as a doc
        if self._exclude and _match(path, self._exclude):
            return False
        if self._include and _match(path, self._include):
            return True
        if path in self._sql_schema:
            return True
        if path.endswith(PY_EXT) and "python" in self.languages:
            return not any(re.search(p, path) for p in EXCLUDE)
        if "python" in self.languages and posixpath.basename(path) == "pyproject.toml" and path.count("/") <= 2:
            return True
        if any(re.search(p, path) for p in EXCLUDE):
            return False
        if not path.endswith(INCLUDE_EXT):
            return False
        if path.endswith(".json") and os.path.basename(path) not in KEEP_JSON:
            return False
        if path.endswith("package.json") and path.count("/") > 2:
            return False
        return True

    def is_test(self, path):
        """Test files. Callers pass the path as they need it: kind() lower-cases it, scope() doesn't (as before)."""
        p = path or ""
        if _TS_TEST.search(p) or "/test/" in p:
            return True
        if p.endswith(TS_EXT) and _TEST_DIR.search(p):
            return True
        if p.endswith(PY_EXT) and (_PY_TEST.search(p) or _TEST_DIR.search(p)):
            return True
        return False

    def kind(self, path):
        p = path.lower()
        base = posixpath.basename(p)
        if self._rules and _match(path, self._rules):
            return "rule"
        if self._decisions and _match(path, self._decisions):
            return "decision"
        if p.startswith(".claude/rules/") or p in ("claude.md", "docs/conventions.md", "docs/protected-paths") \
                or p.startswith(".github/codeowners") or base in ("agents.md", "contributing.md") \
                or p == ".github/copilot-instructions.md":
            return "rule"
        if p.startswith("docs/adr/") or re.search(r"(^|/)(adr|adrs|decisions|decision-records)/", p) \
                or (p.endswith(".md") and "decision" in base):
            return "decision"
        if p.startswith(".claude/skills/"):
            return "skill"
        if p.startswith(("docs/superpowers/plans/", "docs/plans/")):
            return "plan"  # step-by-step build scripts from earlier sprints; the code has moved on since
        if p.endswith(".md"):
            return "doc"
        if self.is_test(p):
            return "test"
        if p.endswith((".yml", ".yaml", ".json", ".toml")):
            return "workflow"
        return "code"

    def rule_section(self, path, section):
        """Whether a markdown section is a project rule though its file is a doc (graph's doc_rules fix)."""
        parts = path.split("/")
        if len(parts) > 2 or (len(parts) == 2 and parts[0].lower() != "docs") or not path.lower().endswith(".md"):
            return False
        if _RULE_GUIDE.fullmatch(parts[-1]):
            return True
        return bool(_RULE_HEADING.search(section or ""))

    def module(self, path):
        if not path:
            return None
        for name, globs in self._module_cfg.items():
            if _match(path, globs):
                return name
        m = re.match(r"packages/([^/]+)/", path)
        if m:
            return "pkg-" + m.group(1)
        for c in self.containers:
            m = re.match(re.escape(c) + r"/([^/]+)/", path)
            if m:
                return m.group(1)
        for r in sorted(self.rules_by_ws, key=lambda r: -len(r["base"])):
            src = r["src"]
            if not path.startswith(r["base"]):
                continue
            for mode in r["modes"]:
                m = re.match(re.escape(src + mode) + r"/([^/]+)/", path)
                if m:
                    return m.group(1)
            if r["app"] and path.startswith(r["app"]):
                seg = _route_module(path[len(r["app"]):])
                if seg and seg.startswith("(") and seg[1:-1] in r["layered"]:
                    return seg[1:-1]  # a route group named for a feature: (home)/page.tsx -> home
                if seg:
                    return seg
            if r["layered"]:
                rest = path[len(src):] if path.startswith(src) else None
                if rest and "/" in rest:
                    layer, tail = rest.split("/", 1)
                    nm = tail.split("/", 1)[0] if "/" in tail else _stem(tail)
                    if nm in r["layered"] and f"{src}{layer}/" in r["layered"][nm]:
                        return nm
                # tests and migrations named after a feature: tests/db/orders.test.ts, 2026..._orders.sql
                if self.is_test(path) or path in self._sql_schema:
                    nm = re.sub(r"^\d{8,14}_", "", _stem(posixpath.basename(path)))
                    if nm in r["layered"]:
                        return nm
        for r in self.py_roots:
            if path.startswith(r["path"] + "/"):
                rest = path[len(r["path"]) + 1:]
                head = rest.split("/", 1)[0]
                if "/" in rest and head in r["subpackages"]:
                    return head
                if "/" not in rest and _stem(rest) in r["files"]:
                    return _stem(rest)
        if self.py_roots and path.endswith(".py") and self.is_test(path):
            nm = _stem(posixpath.basename(path))
            if nm in self._names:
                return nm
        return None

    def scope(self, path):
        if not path:
            return None
        for name, globs in self._scope_cfg.items():
            if _match(path, globs):
                return "scope:" + name
        if self.is_test(path):
            return "scope:test"
        w = self._ws_of(path)
        if not w or not w["kind"] or w["kind"] == "lib":
            return None
        if w["path"] == "" and not path.endswith(self._src_ext()):
            return None  # a root app: only its source files have a side
        if w["kind"] == "web" and w["next"]:
            base = (w["path"] + "/") if w["path"] else ""
            if path.startswith((base + "src/server/", base + "server/", base + "src/app/api/", base + "app/api/",
                                base + "supabase/")) or posixpath.basename(path) in ("route.ts", "actions.ts") \
                    or path in self._sql_schema:
                return "scope:api"
        return "scope:" + w["kind"]

    def rule_scopes(self, path):
        m = re.match(r"\.claude/rules/([\w\-]+)\.md$", path or "")
        if not m:
            return []
        nm = m.group(1).lower()
        if nm in ("backend", "api", "server"):
            return ["scope:api"]
        if nm in ("frontend", "web", "ui", "client"):
            return ["scope:web"]
        if nm in ("testing", "tests", "test"):
            return ["scope:test"]
        if nm in ("general", "design-patterns"):
            return ["scope:api", "scope:web"]
        return []

    # ------------------------------------------------------------ schema contents

    def entities(self, files):
        """Data model names: Prisma models, SQL tables, SQLAlchemy and Django models."""
        if self.schema_kind == "prisma":
            return [m for p in self.schema_files for m in re.findall(r"^model (\w+) \{", files.get(p, ""), re.M)]
        out = []
        if self.schema_kind == "sql":
            for p in sorted(self._sql_schema):
                for nm in re.findall(r"create\s+table\s+(?:if\s+not\s+exists\s+)?(?:\"?\w+\"?\.)?\"?(\w+)\"?",
                                     files.get(p, ""), re.I):
                    if nm not in out:
                        out.append(nm)
        for p in sorted(files):
            if p.endswith(".py") and not self.is_test(p):
                for nm in re.findall(r"^class (\w+)\((?:[\w.]*\.)?(?:Model|Base|DeclarativeBase|SQLModel)\b",
                                     files[p], re.M):
                    if nm not in out:
                        out.append(nm)
        return out

    def money_fields(self, files):
        """Stored amounts that code computes: Prisma Decimal fields, and SQL numeric columns or whole-number columns
        named for money (amount_paisa, price_cents)."""
        out = set()
        if self.schema_kind == "prisma":
            schema = "\n".join(files.get(p, "") for p in self.schema_files)
            for line in schema.split("\n"):
                m = re.match(r"^\s+([a-z]\w*)\s+Decimal\b", line)
                if m:
                    out.add(m.group(1))
        elif self.schema_kind == "sql":
            for p in self._sql_schema:
                text = files.get(p, "")
                cols = []
                for body in re.findall(r"create\s+table[^(]*\((.*?)\n\s*\)\s*;", text, re.I | re.S):
                    cols += re.findall(r"^\s*\"?([a-z]\w*)\"?\s+(\w+)", body, re.M | re.I)
                cols += re.findall(r"add\s+column\s+(?:if\s+not\s+exists\s+)?\"?([a-z]\w*)\"?\s+(\w+)", text, re.I)
                for col, typ in cols:
                    typ = typ.lower()
                    if typ in ("numeric", "decimal", "money") or (
                            typ in ("bigint", "integer", "int", "int4", "int8") and MONEY_WORDS.search(col)):
                        out.add(col)
        return out

    # ------------------------------------------------------------ for `cognify status`

    def modules_with_counts(self, files=None):
        counts = {}
        for p in (files if files is not None else [p for p in self.paths if self.keep(p)]):
            m = self.module(p)
            if m:
                counts[m] = counts.get(m, 0) + 1
        return dict(sorted(counts.items()))

    def describe(self):
        return {"languages": list(self.languages),
                "workspaces": [f"{w['path'] or '.'} ({w['kind'] or 'other'})" for w in self.workspaces],
                "schema": self.schema_files, "always": self.always, "config": self.config,
                "module_rules": [{"src": r["src"], "modes": r["modes"], "app": r["app"],
                                  "layered": sorted(r["layered"])} for r in self.rules_by_ws],
                "python_packages": self.py_roots, "containers": self.containers,
                "path_prefixes": list(self.path_prefixes) if hasattr(self, "path_prefixes") else []}


# ---------------------------------------------------------------- the report `cognify status` prints

_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def _safe(text):
    """Repo-derived text for the terminal: control characters (escape sequences) shown as ?."""
    return _CONTROL.sub("?", str(text))


def report(prof, root=None):
    kept = [p for p in prof.paths if prof.keep(p)]
    lines = [f"Project profile{' for ' + os.path.basename(root) if root else ''} ({len(kept)} of {len(prof.paths)} "
             f"files read)"]
    lines.append("  languages:  " + (", ".join({"typescript": "TypeScript", "python": "Python"}[x]
                                               for x in prof.languages) or "none Cognify reads yet"))
    ws = [f"{w['path'] or '.'} ({w['kind'] or 'other'})" for w in prof.workspaces]
    lines.append("  workspaces: " + (", ".join(ws) or "none"))
    if prof.schema_files:
        what = {"prisma": "Prisma schema", "sql": "SQL migrations"}[prof.schema_kind]
        lines.append(f"  schema:     {what}: {_short(prof.schema_files)}")
    else:
        lines.append("  schema:     none found")
    rules = [p for p in kept if prof.kind(p) == "rule"]
    decisions = [p for p in kept if prof.kind(p) == "decision"]
    lines.append("  rules:      " + (_short(rules) if rules else "none found"))
    lines.append("  decisions:  " + (_short(decisions) if decisions else "none found"))
    mods = prof.modules_with_counts(kept)
    lines.append(f"  modules:    {len(mods)}" + (":" if mods else " found"))
    for m, n in mods.items():
        lines.append(f"    {m} ({n} file{'s' if n != 1 else ''})")
    src = [p for p in kept if prof.kind(p) in ("code", "test")]
    loose = [p for p in src if not prof.module(p)]
    if src:
        lines.append(f"  {len(src) - len(loose)} of {len(src)} code and test files are in a module")
    lines.append(f"  corrections: {'from ' + CONFIG_NAME if prof.config else 'none; a ' + CONFIG_NAME + ' at the repo root can add them'}")
    return "\n".join(_safe(line) for line in lines)


def _short(paths, n=4):
    paths = list(paths)
    return ", ".join(paths[:n]) + (f" and {len(paths) - n} more" if len(paths) > n else "")


# ---------------------------------------------------------------- helpers

def _stem(name):
    b = posixpath.basename(name)
    for ext in (".tsx", ".ts", ".py", ".sql", ".prisma"):
        if b.endswith(ext):
            b = b[: -len(ext)]
            break
    b = re.sub(r"\.(spec|test|e2e-spec)$", "", b)
    b = re.sub(r"^test_", "", b)
    return b


def _route_module(rest):
    """The module of a path inside a Next.js app folder: the first route folder, skipping route groups, the api
    folder and [params]. A file directly inside a group belongs to the group: (shell)/layout.tsx -> (shell)."""
    parts = rest.split("/")
    group = None
    for i, seg in enumerate(parts[:-1]):
        if seg.startswith("(") and seg.endswith(")"):
            group = seg
            continue
        if seg == "api" and i < len(parts) - 2:
            continue
        if seg.startswith("[") or seg.startswith("@"):
            return group
        return seg
    return group


def _glob_dir(d, g):
    """A workspace glob against a folder, one path segment at a time ("apps/*" matches apps/web, not apps/web/src)."""
    g = g.strip()
    if g.startswith("./"):
        g = g[2:]
    return _seg_match(d.split("/"), g.strip("/").split("/"))


def _seg_match(ds, gs):
    if not gs:
        return not ds
    if gs[0] == "**":  # any number of folders, none included
        return any(_seg_match(ds[i:], gs[1:]) for i in range(len(ds) + 1))
    return bool(ds) and fnmatch.fnmatchcase(ds[0], gs[0]) and _seg_match(ds[1:], gs[1:])


def _python_deps(text):
    """Distribution names a pyproject.toml, setup.cfg or setup.py lists, lower-cased."""
    names = re.findall(r'^\s*["\']([A-Za-z][\w.\-]*)\s*(?:[<>=~!;\[,]|["\'])', text, re.M)
    names += re.findall(r"^\s+([A-Za-z][\w.\-]*)\s*(?:[<>=~!;\[]|$)", text, re.M) if "install_requires" in text else []
    for inline in re.findall(r"(?:install_requires|dependencies)\s*=\s*\[(.*?)\]", text, re.S):
        names += re.findall(r"[\"']([A-Za-z][\w.\-]*)", inline)
    return {n.lower() for n in names}


def _list(v):
    if v is None:
        return []
    return [str(x) for x in (v if isinstance(v, list) else [v])]


def _match(path, globs):
    for g in globs:
        if g.endswith("/"):
            if path.startswith(g):
                return True
        elif fnmatch.fnmatchcase(path, g) or path == g:
            return True
    return False


def _json(text):
    try:
        return json.loads(text) if text else None
    except ValueError:
        return None


def _load_config(read):
    cfg = {}
    text = read(CONFIG_NAME)
    if text:
        cfg.update(parse_toml(text))
    extra = os.environ.get("COGNIFY_TOML")
    if extra:
        try:
            with open(os.path.expanduser(extra), encoding="utf-8") as f:
                cfg.update(parse_toml(f.read()))
        except OSError as e:
            import sys
            print(f"cognify: COGNIFY_TOML is set but {extra} can't be read ({e.strerror}); using the repo's own "
                  "profile without it", file=sys.stderr)
    return cfg


def config_input_key():
    """Changes when the file named by COGNIFY_TOML changes (the repo's own .cognify.toml changes with the commit)."""
    p = os.environ.get("COGNIFY_TOML")
    if not p:
        return "-"
    try:
        with open(os.path.expanduser(p), "rb") as f:
            return f"{p}:{hashlib.sha1(f.read()).hexdigest()}"
    except OSError:
        return f"{p}:-"


def detect(repo, commit):
    """The profile of a repo at a commit: its file list and a few small files, read from git."""
    import subprocess
    paths = subprocess.run(["git", "-C", repo, "ls-tree", "-r", "--name-only", commit], capture_output=True,
                           text=True, check=True).stdout.splitlines()
    return Profile(paths, _git_paths_reader(repo, commit))


def from_files(files):
    """A profile from files already read (a dict path -> text). For callers without a repo; detect() sees more."""
    return Profile(list(files), lambda p: files.get(p))
