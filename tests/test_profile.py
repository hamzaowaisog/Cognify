"""The project profile (M1): Cognify reads each repo's own layout. Every repo here is made up."""
import os, re, subprocess, sys

import pytest

from cognify import graph as C
from cognify import kg
from cognify import profile as P


def make_git(root, files, message="start"):
    os.makedirs(root, exist_ok=True)
    if not os.path.exists(os.path.join(root, ".git")):
        subprocess.run(["git", "init", "-q", "-b", "main", root], check=True)
    for path, text in files.items():
        full = os.path.join(root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(text)
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@example.com", GIT_AUTHOR_DATE="2026-01-02T10:00:00+00:00",
               GIT_COMMITTER_DATE="2026-01-02T10:00:00+00:00")
    subprocess.run(["git", "-C", root, "add", "-A"], check=True)
    subprocess.run(["git", "-C", root, "commit", "-q", "-m", message], check=True, env=env)
    return root


# ---------------------------------------------------------------- a Next.js + Supabase app ("Potluck", made up)

POTLUCK = {
    "package.json": '{"name": "potluck", "dependencies": {"next": "16.0.0", "react": "19.0.0", '
                    '"@supabase/supabase-js": "2.0.0"}}\n',
    "AGENTS.md": "# Potluck\n\n- Money is stored in cents as whole numbers. Never use floats for amounts.\n",
    "docs/decisions/0001-cents.md": "# Store money in cents\n\nWhole numbers avoid rounding drift.\n",
    "supabase/migrations/20260101000000_dishes.sql":
        "create table public.dishes (\n  id uuid primary key,\n  name text not null,\n"
        "  price_cents bigint not null,\n  spice_level int\n);\n",
    "supabase/migrations/20260102000000_signups.sql":
        "create table if not exists public.signups (\n  id uuid primary key,\n  dish_id uuid,\n"
        "  share numeric not null\n);\n",
    "src/app/layout.tsx": "export default function RootLayout() { return null; }\n",
    "src/app/(home)/page.tsx": "export default function HomePage() { return null; }\n",
    "src/app/dishes/page.tsx": "export default function DishesPage() { return null; }\n",
    "src/app/api/signups/route.ts": "export async function POST() { return new Response('ok'); }\n",
    "src/server/dishes/actions.ts": "export async function addDish(priceCents: number) {\n  const price_cents = priceCents * 1;\n"
                                    "  return price_cents;\n}\n",
    "src/server/signups/queries.ts": "export async function listSignups() { return []; }\n",
    "src/hooks/dishes/use-dishes.ts": "export function useDishes() { return []; }\n",
    "src/hooks/home/use-home.ts": "export function useHome() { return null; }\n",
    "src/components/dishes/dish-card.tsx": "export function DishCard() { return null; }\n",
    "src/components/common/button.tsx": "export function Button() { return null; }\n",
    "src/types/signups.ts": "export type Signup = { id: string };\n",
    "src/common/dates/week.ts": "export function weekOf(d: Date) { return d; }\n",
    "tests/db/dishes.test.ts": "import { test } from 'vitest';\ntest('dish', () => {});\n",
    "tests/db/helpers.ts": "export function db() { return null; }\n",
}


@pytest.fixture(scope="module")
def potluck(tmp_path_factory):
    return make_git(str(tmp_path_factory.mktemp("potluck") / "potluck"), POTLUCK)


def test_next_supabase_layout(potluck):
    prof = P.detect(potluck, "HEAD")
    assert prof.languages == ("typescript",)
    assert [(w["path"], w["kind"]) for w in prof.workspaces] == [("", "web")]
    assert prof.schema_kind == "sql" and len(prof.schema_files) == 2
    mod = prof.module
    # a name in two or more layers is a feature module; route groups and the api folder are skipped
    assert mod("src/server/dishes/actions.ts") == "dishes"
    assert mod("src/hooks/dishes/use-dishes.ts") == "dishes"
    assert mod("src/components/dishes/dish-card.tsx") == "dishes"
    assert mod("src/app/dishes/page.tsx") == "dishes"
    assert mod("src/app/(home)/page.tsx") == "home"
    assert mod("src/app/api/signups/route.ts") == "signups"
    assert mod("src/types/signups.ts") == "signups"
    assert mod("tests/db/dishes.test.ts") == "dishes"
    assert mod("supabase/migrations/20260101000000_dishes.sql") == "dishes"
    assert mod("src/components/common/button.tsx") is None  # kinds of code, not features
    assert mod("src/common/dates/week.ts") is None
    assert prof.kind("AGENTS.md") == "rule" and "AGENTS.md" in prof.always
    assert prof.kind("docs/decisions/0001-cents.md") == "decision"
    assert prof.kind("tests/db/helpers.ts") == "test"
    assert prof.scope("src/server/dishes/actions.ts") == "scope:api"
    assert prof.scope("src/app/api/signups/route.ts") == "scope:api"
    assert prof.scope("src/components/dishes/dish-card.tsx") == "scope:web"
    assert prof.keep("supabase/migrations/20260101000000_dishes.sql")


def test_next_supabase_graph(potluck):
    s = kg.snapshot(potluck, "HEAD")
    g = C.GraphV2(kg.build_corpus(s), s["files"], C.FIXES, profile=s["profile"])
    assert g.entities == ["dishes", "signups"]
    assert g.aliases["dish"] == "entity:dishes" and g.aliases["dishes"] == "module:dishes"
    assert g.fields == {"price_cents", "share"}
    assert g.field_alias["price"] == "field:price_cents"  # the unit is how it is stored, not what it is
    pack = C.cognify_pack(g, "change how a dish price is added")
    ids = [c["id"] for c in pack["chunks"]]
    assert any(i.startswith("AGENTS.md") for i in ids)
    assert any(i.startswith("src/server/dishes/actions.ts") for i in ids)
    assert C.triage(g, "change how a dish price is added")[0]
    assert not C.triage(g, "how do I merge two sorted arrays")[0]


# ---------------------------------------------------------------- a Python package ("tallyho", made up)

TALLYHO = {
    "pyproject.toml": '[project]\nname = "tallyho"\ndependencies = [\n  "click>=8",\n  "rich",\n]\n',
    "src/tallyho/__init__.py": "",
    "src/tallyho/ledger.py": "def post_entry(book, entry):\n    return book + [entry]\n\n\nclass Ledger:\n"
                             "    def balance_of(self, account):\n        return 0\n",
    "src/tallyho/report.py": "from .ledger import post_entry\n\n\ndef monthly_report(book):\n    return post_entry(book, None)\n",
    "src/tallyho/storage/__init__.py": "",
    "src/tallyho/storage/sqlite.py": "def open_store(path):\n    return path\n",
    "tests/test_ledger.py": "from tallyho.ledger import post_entry\n\n\ndef test_post():\n    assert post_entry([], 1)\n",
    "experiments/speed-check/run.py": "print('fast')\n",
    "docs/adr/0001-plain-files.md": "# Plain files, no database\n\nA ledger fits in one file.\n",
    "CLAUDE.md": "# tallyho\n\nKeep it standard library only.\n",
}


@pytest.fixture(scope="module")
def tallyho(tmp_path_factory):
    return make_git(str(tmp_path_factory.mktemp("tallyho") / "tallyho"), TALLYHO)


def test_python_layout(tallyho):
    prof = P.detect(tallyho, "HEAD")
    assert prof.languages == ("python",)
    mod = prof.module
    assert mod("src/tallyho/ledger.py") == "ledger"
    assert mod("src/tallyho/storage/sqlite.py") == "storage"
    assert mod("tests/test_ledger.py") == "ledger"
    assert mod("experiments/speed-check/run.py") == "speed-check"
    assert mod("src/tallyho/__init__.py") is None
    assert prof.kind("tests/test_ledger.py") == "test" and prof.scope("tests/test_ledger.py") == "scope:test"
    assert prof.keep("pyproject.toml") and prof.kind("pyproject.toml") == "workflow"
    s = kg.snapshot(tallyho, "HEAD")
    g = C.GraphV2(kg.build_corpus(s), s["files"], C.FIXES, profile=s["profile"])
    assert {"post_entry", "Ledger", "balance_of", "monthly_report", "open_store"} <= set(g.symbols)
    assert g.adj["file:tests/test_ledger.py"]["file:src/tallyho/ledger.py"] > 0  # a test covers its source
    assert {"click", "rich"} <= C.stack_words(s["files"])
    fmap = C.file_map(g, {c["id"]: 1.0 for c in g.chunks}, 400)[0]
    assert fmap and "post_entry (1)" in fmap[0]["text"]


# ---------------------------------------------------------------- the made-up monorepo reads as M0 read it

def _old_module(path):
    m = re.match(r"apps/api/src/modules/([^/]+)/", path or "")
    if m:
        return m.group(1)
    m = re.match(r"apps/web/src/(?:features|app/\(shell\)|app)/([^/\[\]]+)/", path or "")
    if m:
        return m.group(1)
    m = re.match(r"packages/([^/]+)/", path or "")
    return "pkg-" + m.group(1) if m else None


def _old_scope(path):
    if re.search(r"\.(spec|test|e2e-spec)\.tsx?$", path) or "/test/" in path:
        return "scope:test"
    return "scope:api" if path.startswith("apps/api/") else "scope:web" if path.startswith("apps/web/") else None


MONOREPO_EXTRA = [  # paths in the shape of a NestJS + Next.js monorepo, beyond the demo's
    "apps/web/package.json", "apps/web/src/app/layout.tsx", "apps/web/src/app/(shell)/layout.tsx",
    "apps/web/src/app/(shell)/page.tsx", "apps/web/src/app/(shell)/loans/page.tsx",
    "apps/web/src/app/(shell)/[id]/page.tsx", "apps/web/src/app/members/[id]/print/page.tsx",
    "apps/web/src/app/login/page.tsx", "apps/web/src/components/loans/table.tsx", "apps/web/src/hooks/loans/use.ts",
    "apps/web/src/types/loans.ts", "apps/api/test/loans.e2e-spec.ts", "apps/api/src/common/money.spec.ts",
    "packages/ui/src/button.tsx", "packages/money/index.ts", "docs/adr/0002-holds.md",
]


def test_monorepo_reads_as_before(demo_repo):
    paths = subprocess.run(["git", "-C", demo_repo, "ls-files"], capture_output=True, text=True).stdout.split()
    files = {p: "" for p in paths + MONOREPO_EXTRA}
    files["package.json"] = '{"workspaces": ["apps/*", "packages/*"]}'
    files["apps/api/package.json"] = '{"dependencies": {"@nestjs/core": "11"}}'
    files["apps/web/package.json"] = '{"dependencies": {"next": "14"}}'
    prof = P.Profile(list(files), files.get)
    for p in files:
        if prof.keep(p):
            assert prof.module(p) == _old_module(p), p
            assert prof.scope(p) == _old_scope(p), p
    assert prof.path_prefixes == ("apps", "docs", "packages")
    assert prof.always == ["CLAUDE.md", "docs/conventions.md", ".claude/rules/general.md", ".claude/rules/testing.md"]
    assert prof.rule_scopes(".claude/rules/backend.md") == ["scope:api"]
    assert prof.rule_scopes(".claude/rules/general.md") == ["scope:api", "scope:web"]


# ---------------------------------------------------------------- .cognify.toml

def test_toml_reader_without_tomllib(monkeypatch):
    import builtins
    real = builtins.__import__

    def no_tomllib(name, *a, **k):
        if name == "tomllib":
            raise ImportError
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", no_tomllib)
    text = ('# corrections\nlanguages = ["typescript"]  # just TS\nexclude = [\n  "src/legacy/",\n  "*.gen.ts",\n]\n'
            'always = "docs/style.md"\n\n[modules]\nbilling = ["src/pay/", "src/invoices/"]\n"two-words" = []\n')
    assert P.parse_toml(text) == {"languages": ["typescript"], "exclude": ["src/legacy/", "*.gen.ts"],
                                  "always": "docs/style.md",
                                  "modules": {"billing": ["src/pay/", "src/invoices/"], "two-words": []}}


def test_cognify_toml_corrects_the_profile(tmp_path):
    repo = make_git(str(tmp_path / "potluck2"), dict(POTLUCK, **{
        "src/legacy/old.ts": "export const old = 1;\n",
        "docs/style.md": "# Style\n\nShort functions.\n",
        P.CONFIG_NAME: 'exclude = ["src/legacy/"]\nrules = ["docs/style.md"]\nalways = ["docs/style.md"]\n'
                       '[modules]\ndates = ["src/common/dates/"]\n[scopes]\napi = ["src/common/"]\n'}))
    prof = P.detect(repo, "HEAD")
    assert not prof.keep("src/legacy/old.ts")
    assert prof.kind("docs/style.md") == "rule" and "docs/style.md" in prof.always
    assert prof.module("src/common/dates/week.ts") == "dates"
    assert prof.scope("src/common/dates/week.ts") == "scope:api"
    assert "corrections: from .cognify.toml" in P.report(prof, repo)


def test_updater_rereads_everything_when_the_profile_changes(tmp_path):
    repo = make_git(str(tmp_path / "grow"), {"src/app.ts": "export function startApp() {}\n",
                                             "src/a.ts": "export const a = 1;\n", "src/b.ts": "export const b = 1;\n",
                                             "src/c.ts": "export const c = 1;\n",
                                             "src/tool.py": "def helper_one():\n    return 1\n"})
    first = subprocess.run(["git", "-C", repo, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    make_git(repo, {"pyproject.toml": '[project]\nname = "grow"\n'}, "python now")  # .py files count from here
    upd = C.Updater(repo)
    upd.build(first)
    assert "src/tool.py" not in upd.files
    st = upd.update("HEAD")
    assert st.get("profile_changed") and "src/tool.py" in upd.files
    s = kg.snapshot(repo, "HEAD")
    fresh = C.GraphV2(kg.build_corpus(s), s["files"], C.FIXES, profile=s["profile"])
    assert C.graph_fingerprint(fresh) == C.graph_fingerprint(upd.graph)


def _path_without(program):
    """PATH with every folder that holds `program` left out, so the status check runs as if it weren't installed."""
    return os.pathsep.join(d for d in os.environ.get("PATH", "").split(os.pathsep)
                           if d and not os.path.exists(os.path.join(d, program)))


def test_status_lists_modules(potluck):
    r = subprocess.run([sys.executable, "-m", "cognify", "status", "--repo", potluck], capture_output=True, text=True,
                       env=dict(os.environ, PATH=_path_without("claude")))
    assert r.returncode == 0, r.stderr
    assert "modules:    3:" in r.stdout and "dishes (" in r.stdout and "schema:     SQL migrations" in r.stdout


def test_status_before_the_first_commit(tmp_path):
    repo = str(tmp_path / "empty")
    subprocess.run(["git", "init", "-q", repo], check=True)
    r = subprocess.run([sys.executable, "-m", "cognify", "status", "--repo", repo], capture_output=True, text=True,
                       env=dict(os.environ, PATH=_path_without("claude")))
    assert r.returncode == 0, r.stderr
    assert "no commit yet" in r.stdout and "prompt hook off" in r.stdout


def test_include_never_reads_secrets():
    files = {".env": "", "config/.env.local": "", "keys/server.pem": "", "deploy/credentials.json": "", "src/a.ts": "",
             P.CONFIG_NAME: 'include = ["*", ".env"]\n'}
    prof = P.Profile(list(files), files.get)
    assert prof.keep("src/a.ts")
    assert not any(prof.keep(p) for p in (".env", "config/.env.local", "keys/server.pem", "deploy/credentials.json"))


def test_missing_external_config_warns(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("COGNIFY_TOML", str(tmp_path / "nope.toml"))
    P.Profile(["src/a.ts"], lambda p: None)
    assert "COGNIFY_TOML is set but" in capsys.readouterr().err
    (tmp_path / "x.toml").write_text('exclude = ["a"]\n')
    monkeypatch.setenv("COGNIFY_TOML", str(tmp_path / "x.toml"))
    k1 = P.config_input_key()
    (tmp_path / "x.toml").write_text('exclude = ["b"]\n')
    assert P.config_input_key() != k1  # same size, new contents: a new cache key


def test_workspace_globs_and_more_python_projects():
    files = {"package.json": '{"workspaces": ["apps/**/svc", "packages/*", "!packages/legacy"]}',
             "apps/a/b/svc/index.ts": "", "apps/svc/index.ts": "", "apps/a/other/index.ts": "",
             "packages/ui/index.ts": "", "packages/legacy/index.ts": "",
             "tools/setup.cfg": "[options]\ninstall_requires =\n    flask>=2\n", "tools/app.py": "",
             "svc/setup.py": "setup(install_requires=['fastapi'])\n", "svc/main.py": ""}
    prof = P.Profile(list(files), files.get)
    ws = {w["path"]: w["kind"] for w in prof.workspaces}
    assert {"apps/a/b/svc", "apps/svc", "packages/ui"} <= set(ws)
    assert "apps/a/other" not in ws and "packages/legacy" not in ws
    assert ws["tools"] == "api" and ws["svc"] == "api" and ws["packages/ui"] == "lib"


def test_more_schema_shapes():
    sql = {"db/migrations/001_init.sql": "create table orders (\n  id int,\n  total_cents bigint\n);\n",
           "db/migrations/002_tip.sql": "alter table orders add column tip_cents bigint;\n"}
    prof = P.Profile(list(sql), sql.get)
    assert prof.money_fields(sql) == {"total_cents", "tip_cents"}
    pr = {"prisma/schema/schema.prisma": "model User {\n  id Int\n}\n",
          "prisma/schema/billing.prisma": "model Invoice {\n  id Int\n  amount Decimal\n}\n"}
    prof = P.Profile(list(pr), pr.get)
    assert prof.entities(pr) == ["User", "Invoice"] and prof.money_fields(pr) == {"amount"}


def test_nested_agents_files_and_safe_status_text():
    files = {"AGENTS.md": "", "apps/api/AGENTS.md": "", "src/\x1b[31mevil/a.ts": "", "src/\x1b[31mevil/b.ts": ""}
    prof = P.Profile(list(files), files.get)
    assert prof.always[-2:] == ["AGENTS.md", "apps/api/AGENTS.md"]
    assert "\x1b" not in P.report(prof)


def test_python_tests_link_to_root_and_suffix_named_sources(tmp_path):
    repo = make_git(str(tmp_path / "flat"), {"pyproject.toml": '[project]\nname = "flat"\n',
                                             "calc.py": "def add_numbers(a, b):\n    return a + b\n",
                                             "tests/test_calc.py": "from calc import add_numbers\n",
                                             "pkg/__init__.py": "", "pkg/shapes.py": "def area_of(x):\n    return x\n",
                                             "pkg/shapes_test.py": "from pkg.shapes import area_of\n"})
    s = kg.snapshot(repo, "HEAD")
    g = C.GraphV2(kg.build_corpus(s), s["files"], C.FIXES, profile=s["profile"])
    assert g.adj["file:tests/test_calc.py"]["file:calc.py"] > 0
    assert g.adj["file:pkg/shapes_test.py"]["file:pkg/shapes.py"] > 0
