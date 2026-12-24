"""M2: code units, request types, the route and role index, review packs and the answer measure."""
import os, subprocess

from conftest import HERE
from cognify import code as K
from cognify import evaluation as E
from cognify import graph as C
from cognify import kg

TS = """import { Roles } from './roles';
import { roundMoney } from '../common/money';

@Controller('loans')
@Roles(Role.ADMIN)
export class LoansController {
  constructor(private readonly loansService: LoansService) {}

  @Post()
  @Roles(...ALL_ROLES)
  @ApiOperation({
    summary: 'Borrow a book',
  })
  create(@Body() dto: CreateLoanDto): Promise<LoanDto> {
    return this.loansService.create(dto);
  }

  @Delete(':id')
  remove(@Param('id') id: string) {
    if (id) { return this.loansService.remove(id); }
  }
}

export const ALL_ROLES = [Role.ADMIN, Role.MEMBER] as const;

export function total(lines: { amount: number }[]): number {
  return roundMoney(lines.reduce((a, l) => a + l.amount, 0));
}
"""

SQL = """create table public.loans (
  id uuid primary key,
  amount_cents bigint not null
);

create policy "Admins see loans" on public.loans
  for select using ((select private.is_admin()));

create function public.close_loan(loan_id uuid) returns void
language plpgsql as $$
begin
  if not private.is_admin() then
    raise exception 'admins only';
  end if;
  update public.loans set amount_cents = 0 where id = loan_id;
end;
$$;
"""

PY = """import os

class Store:
    def __init__(self):
        self.x = 1

    @property
    def size(self):
        return self.x


def helper(a):
    return a + 1
"""


def test_typescript_units_carry_their_decorators():
    sp = {(s["kind"], s["name"]): s for s in K.spans("a/loans.controller.ts", TS)}
    create = sp[("method", "create")]
    assert (create["start"], create["end"]) == (9, 16)  # from @Post() through the closing brace
    assert sp[("method", "remove")]["end"] == 21
    assert sp[("header", "LoansController")]["start"] == 4  # @Controller and the class-wide @Roles
    assert sp[("const", "ALL_ROLES")]["start"] == sp[("const", "ALL_ROLES")]["end"] == 24
    assert sp[("function", "total")]["end"] == 28


def test_sql_python_and_prisma_units():
    sql = {s["name"]: s for s in K.spans("db/migrations/1_loans.sql", SQL)}
    assert (sql["loans"]["kind"], sql["loans"]["end"]) == ("sql-table", 4)
    assert sql["Admins see loans"]["kind"] == "sql-policy"
    assert (sql["close_loan"]["start"], sql["close_loan"]["end"]) == (9, 17)
    py = {s["name"]: s for s in K.spans("pkg/store.py", PY)}
    assert py["size"]["start"] == 7 and py["size"]["cls"] == "Store"  # the decorator belongs to the method
    assert py["helper"]["kind"] == "function"
    pr = K.spans("schema.prisma", "model Loan {\n  id String @id\n}\n\nenum Role {\n  ADMIN\n}\n")
    assert [(s["kind"], s["name"], s["end"]) for s in pr] == [("model", "Loan", 3), ("enum", "Role", 7)]


def test_request_types():
    assert K.request_type("review my uncommitted changes") == "review"
    assert K.request_type("anything", diff="--- a/x") == "review"
    assert K.request_type("who can approve damaged returns?") == "permission"
    assert K.request_type("the late fee on a loan is a cent off, why?") == "fix"
    assert K.request_type("how is the loan limit checked when a book is borrowed?") == "question"
    assert K.request_type("add a due date to loans") == "feature"


def _graph(repo, fixes=C.V1_FIXES):
    s = kg.snapshot(repo, "demo-head")
    prs = kg.load_prs(os.path.join(HERE, "demo", "prs.json"))
    return C.GraphV2(kg.build_corpus(s, prs), s["files"], fixes, profile=s["profile"])


def test_m2_leaves_the_graph_as_phase_3_built_it(demo_repo):
    assert C.graph_fingerprint(_graph(demo_repo)) == C.graph_fingerprint(_graph(demo_repo, C.FIXES))


def test_role_index_and_code_units_answer_who_can(demo_repo):
    g = _graph(demo_repo)
    pack = C.cognify_pack(g, "who can approve damaged returns?", trace=True)
    ids = [c["id"] for c in pack["chunks"]]
    route = next(c for c in pack["chunks"] if c["id"] == "route-index")
    assert "- method BookReturnsController.approveDamaged (roles: librarian)" in route["text"]
    unit = next(c for c in pack["chunks"] if c.get("unit") and c["path"].endswith("book-returns.controller.ts"))
    assert "@Roles('librarian')" in unit["text"] and unit["lines"][0] <= 4
    assert any(t["why"] for t in pack["trace"] if t["id"] in ids)


def test_call_path_reaches_the_service(demo_repo):
    g = _graph(demo_repo)
    ix = K.index_for(g)
    approve = next(u for u in ix.units if u["name"] == "approveDamaged")
    assert any(ix.by_id[v]["name"] == "returnBook" for v in approve["calls"])
    ret = next(u for u in ix.units if u["name"] == "returnBook")
    assert any(ix.by_id[v]["name"] == "roundMoney" for v in ret["calls"])  # an imported helper
    # calls on the database client are not followed
    assert not any(ix.by_id[v]["name"] in ("findUnique", "update") for v in ret["calls"])


def test_review_reads_uncommitted_changes(demo_repo, tmp_path):
    from cognify import cc
    work = str(tmp_path / "work")
    subprocess.run(["git", "clone", "-q", demo_repo, work], check=True)
    subprocess.run(["git", "-C", work, "checkout", "-q", "demo-head"], check=True)
    path = os.path.join(work, "apps/api/src/modules/loans/loans.service.ts")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    with open(path, "w", encoding="utf-8") as f:
        f.write(text.replace("totalDue", "totalOwed", 1))
    open(os.path.join(work, "notes-new.ts"), "w").write("export const x = 1;\n")
    diff, new = K.working_diff(work)
    assert "loans.service.ts" in diff and new == ["notes-new.ts"]
    g = cc.build_graph(work, "HEAD")
    head = subprocess.run(["git", "-C", work, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    out, ids, _ = cc.make_pack(work, g, head, "review my uncommitted changes", "mcp")
    assert "notes-new.ts" in out
    assert any(i.startswith("apps/api/src/modules/loans/loans.service.ts:") for i in ids)


def test_answer_measure_counts_lines_not_files(demo_repo):
    suite = E.load_suite(os.path.join(HERE, "demo-code"))
    ctx = E._Ctx(suite, demo_repo)
    t = next(t for t in suite["tasks"] if t["id"] == "D8")
    answers = E.answer_lines(ctx, t)
    assert answers[0][1].endswith("book-returns.controller.ts") and answers[0][2] == 4
    g = ctx.graph(t["cutoff"], C.V1_FIXES)
    hit, _ = E.answer_hits(g, C.cognify_pack(g, t["prompt"]), answers, "")
    assert hit == [1, 1]
    empty = {"chunks": [], "tokens": 0}
    assert E.answer_hits(g, empty, answers, "") == ([0, 1], ["librarian role"])


def test_demo_code_suite_reproduces_frozen_numbers(demo_repo):
    folder = os.path.join(HERE, "demo-code")
    res = E.run_eval(E.load_suite(folder), demo_repo, log=lambda *_: None)
    assert E.compare(res["summary"], E.load_baseline(folder)) == []
