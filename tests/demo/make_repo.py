"""Builds the made-up project the CI checks run on: "Shelfwise", a small library-lending app.

Everything here is invented for testing. The repo is rebuilt from scratch, with fixed names and dates, so its
commits are the same on every machine:

  python tests/demo/make_repo.py /tmp/shelfwise
"""
import json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))

FILES_V0 = {
    "package.json": json.dumps({"name": "shelfwise", "private": True, "workspaces": ["apps/*", "packages/*"],
                                "devDependencies": {"turbo": "^2.0.0", "typescript": "^5.4.0"}}, indent=2) + "\n",
    "apps/api/package.json": json.dumps({"name": "api", "dependencies": {"@nestjs/core": "^10.0.0", "@prisma/client": "^5.0.0",
                                                                         "decimal.js": "^10.4.0"}}, indent=2) + "\n",
    "CLAUDE.md": """# Shelfwise

Library lending app: members borrow books, return them, and pay late fees.

- Money (late fees, deposits, credits) is Decimal end to end. Never add or round fees as JavaScript numbers.
- Controllers only call services; services own all Prisma access.
- After any DTO change run `pnpm --filter api-client generate`. Never hand-edit packages/api-client/generated.
""",
    "docs/conventions.md": """# Conventions

## Money
Use `roundMoney()` from apps/api/src/common/money.ts for every stored amount. It rounds half up to 2 places.

## Roles
Librarians approve book returns with damage. Use `@Roles('librarian')` with RolesGuard, never manual role checks.
""",
    ".claude/rules/backend.md": "# Backend rules\n\n- Services own Prisma access.\n- Every new service method gets a spec.\n",
    ".claude/rules/testing.md": "# Testing rules\n\n- Specs run against a real local test Postgres, not mocked Prisma.\n",
    "docs/adr/0001-fees-in-decimal.md": """# ADR 0001: late fees are Decimal

Date: 2026-01-02

We store late fees, deposits and credits as Prisma Decimal and compute them with decimal.js.
Floating point lost cents on long overdue loans.
""",
    "apps/api/prisma/schema.prisma": """model Member {
  id        String @id
  name      String
  maxLoans  Int
  loans     Loan[]
}

model Book {
  id      String @id
  title   String
  deposit Decimal
}

model Loan {
  id        String   @id
  memberId  String
  bookId    String
  dueAt     DateTime
  lateFee   Decimal
  totalDue  Decimal
}
""",
    "apps/api/src/common/money.ts": """import Decimal from 'decimal.js';

export function roundMoney(value: Decimal.Value): Decimal {
  return new Decimal(value).toDecimalPlaces(2, Decimal.ROUND_HALF_UP);
}
""",
    "apps/api/src/modules/loans/loans.service.ts": """import { roundMoney } from '../../common/money';

export class LoansService {
  constructor(private readonly prisma: PrismaService) {}

  async borrow(memberId: string, bookId: string) {
    const member = await this.prisma.member.findUnique({ where: { id: memberId } });
    const open = await this.prisma.loan.count({ where: { memberId } });
    if (open >= member.maxLoans) {
      throw new Error('loan limit reached');
    }
    return this.prisma.loan.create({ data: { memberId, bookId, lateFee: 0, totalDue: 0 } });
  }

  async listForMember(memberId: string) {
    return this.prisma.loan.findMany({ where: { memberId } });
  }
}
""",
    "apps/api/src/modules/loans/loans.controller.ts": """export class LoansController {
  constructor(private readonly loans: LoansService) {}

  async borrow(body: BorrowDto) {
    return this.loans.borrow(body.memberId, body.bookId);
  }
}
""",
    "apps/api/src/modules/members/members.service.ts": """export class MembersService {
  constructor(private readonly prisma: PrismaService) {}

  async findByName(name: string) {
    return this.prisma.member.findMany({ where: { name: { contains: name } } });
  }
}
""",
    "apps/web/src/features/loans/LoanList.tsx": """export function LoanList({ loans }: { loans: Loan[] }) {
  return (
    <ul>
      {loans.map((l) => (
        <li key={l.id}>{l.bookId} due {l.dueAt}</li>
      ))}
    </ul>
  );
}
""",
}

# Other modules of the made-up app, so the repo is bigger than a pack and retrieval has to choose.
_MODULES = ["catalog-search", "reading-clubs", "events", "notifications", "branches", "holds", "inter-library",
            "staff-rota", "donations", "audio-books", "study-rooms", "printing", "card-renewals", "reports",
            "school-visits", "digital-lending", "acquisitions", "repairs", "volunteers", "newsletters"]
_NOUNS = ["shelf", "copy", "visit", "slot", "request", "batch", "voucher", "session", "ticket", "badge",
          "queue", "notice", "label", "route", "budget", "survey"]


def _filler():
    files = {}
    for i, m in enumerate(_MODULES):
        cls = "".join(w.title() for w in m.split("-"))
        lines = [f"export class {cls}Service {{", "  constructor(private readonly prisma: PrismaService) {}", ""]
        for j in range(12):
            n = _NOUNS[(i + j) % len(_NOUNS)]
            lines += [f"  async {['find', 'create', 'update', 'archive'][j % 4]}{n.title()}{j}(id: string) {{",
                      f"    const {n} = await this.prisma.{n}.findUnique({{ where: {{ id }} }});",
                      f"    if (!{n}) {{",
                      f"      throw new Error('{m} {n} not found');",
                      "    }",
                      f"    return {{ ...{n}, module: '{m}', step: {j} }};",
                      "  }", ""]
        lines.append("}")
        files[f"apps/api/src/modules/{m}/{m}.service.ts"] = "\n".join(lines) + "\n"
        doc = [f"# {m.replace('-', ' ').title()}", ""]
        for j in range(6):
            n = _NOUNS[(i * 3 + j) % len(_NOUNS)]
            doc += [f"## {n.title()} handling", "",
                    f"The {m.replace('-', ' ')} team handles each {n} within two working days. A {n} that waits longer "
                    f"is escalated to the branch manager, who decides whether the {n} is kept or closed.", ""]
        files[f"docs/modules/{m}.md"] = "\n".join(doc)
    return files


FILES_V0.update(_filler())

LATE_FEES = {
    "apps/api/src/modules/loans/loans.service.ts": FILES_V0["apps/api/src/modules/loans/loans.service.ts"].replace(
        "  async listForMember", """  async chargeLateFee(loanId: string, daysLate: number, dailyFee: Decimal) {
    const loan = await this.prisma.loan.findUnique({ where: { id: loanId } });
    const lateFee = roundMoney(dailyFee.times(daysLate));
    const totalDue = roundMoney(lateFee.plus(loan.totalDue));
    return this.prisma.loan.update({ where: { id: loanId }, data: { lateFee, totalDue } });
  }

  async listForMember"""),
    "apps/api/src/modules/loans/loans.service.spec.ts": """describe('LoansService', () => {
  it('charges a late fee per day, rounded half up', async () => {
    const loan = await service.chargeLateFee(id, 3, new Decimal('0.35'));
    expect(loan.lateFee.toString()).toBe('1.05');
  });
});
""",
}

RETURNS = {
    "apps/api/src/modules/book-returns/book-returns.service.ts": """import { roundMoney } from '../../common/money';

export class BookReturnsService {
  constructor(private readonly prisma: PrismaService) {}

  async returnBook(loanId: string, damaged: boolean) {
    const loan = await this.prisma.loan.findUnique({ where: { id: loanId } });
    const totalDue = roundMoney(loan.lateFee);
    return this.prisma.loan.update({ where: { id: loanId }, data: { totalDue } });
  }
}
""",
    "apps/api/src/modules/book-returns/book-returns.controller.ts": """export class BookReturnsController {
  constructor(private readonly returns: BookReturnsService) {}

  @Roles('librarian')
  async approveDamaged(body: ApproveReturnDto) {
    return this.returns.returnBook(body.loanId, true);
  }
}
""",
}

MEMBER_SEARCH = {
    "apps/api/src/modules/members/members.service.ts": FILES_V0["apps/api/src/modules/members/members.service.ts"].replace(
        "contains: name }", "contains: name, mode: 'insensitive' }"),
}

DEPOSIT_REVIEW = {
    "apps/api/src/modules/loans/loans.service.ts": LATE_FEES["apps/api/src/modules/loans/loans.service.ts"].replace(
        "    const totalDue = roundMoney(lateFee.plus(loan.totalDue));",
        "    const totalDue = Number(lateFee) + Number(loan.totalDue);"),
}


def git(repo, *args, date=None):
    env = dict(os.environ, GIT_AUTHOR_NAME="Demo Dev", GIT_AUTHOR_EMAIL="dev@example.com",
               GIT_COMMITTER_NAME="Demo Dev", GIT_COMMITTER_EMAIL="dev@example.com")
    if date:
        env.update(GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, check=True, env=env).stdout


def write(repo, files):
    for p, t in files.items():
        full = os.path.join(repo, p)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8", newline="\n") as f:
            f.write(t)


def commit(repo, files, msg, date):
    write(repo, files)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", msg, date=date)


def feature(repo, branch, files, msg, date, pr, merge_date):
    git(repo, "checkout", "-q", "-b", branch)
    commit(repo, files, msg, date)
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--no-ff", branch, "-m", f"Merge pull request #{pr} from demo/{branch}", date=merge_date)


def make(repo):
    os.makedirs(repo, exist_ok=True)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "commit.gpgsign", "false")
    commit(repo, FILES_V0, "Scaffold Shelfwise: loans, members, web list", "2026-01-02T09:00:00+00:00")
    git(repo, "tag", "v0")
    feature(repo, "shelf-1-member-search", MEMBER_SEARCH, "SHELF-1: member search ignores case",
            "2026-01-03T10:00:00+00:00", 1, "2026-01-03T12:00:00+00:00")
    git(repo, "tag", "before-SHELF-2")
    feature(repo, "shelf-2-late-fees", LATE_FEES, "SHELF-2: charge late fees per day in Decimal",
            "2026-01-05T10:00:00+00:00", 2, "2026-01-05T15:00:00+00:00")
    git(repo, "tag", "before-SHELF-3")
    feature(repo, "shelf-3-book-returns", RETURNS, "SHELF-3: book returns with librarian approval for damage",
            "2026-01-07T10:00:00+00:00", 3, "2026-01-07T16:00:00+00:00")
    git(repo, "tag", "demo-head")
    git(repo, "checkout", "-q", "-b", "review-change")
    commit(repo, DEPOSIT_REVIEW, "simplify total due", "2026-01-08T10:00:00+00:00")
    git(repo, "tag", "review-change")
    git(repo, "checkout", "-q", "main")
    return repo


if __name__ == "__main__":
    print(make(sys.argv[1]))
