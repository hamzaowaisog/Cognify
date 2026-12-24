"""M5: rules kept in a README or design guide, and `cognify study` end to end with a stand-in for Claude Code.
Every repo here is made up."""
import csv, json, os, stat, sys

import pytest

from cognify import graph as C
from cognify import kg
from cognify import profile as P
from cognify import study as S

from test_profile import POTLUCK, make_git

RULES_REPO = dict(POTLUCK, **{
    "README.md": "# Potluck\n\nA web app where friends plan a shared potluck dinner.\n\n"
                 "## Run it locally\n\nnpm install, then npm run dev.\n\n"
                 "## Security rules\n\n- Validate every form on the server too.\n- Keep API keys out of the browser bundle.\n\n"
                 "## Backups\n\nSnapshots are kept for thirty days.\n",
    "DESIGN.md": "# Design\n\n## Colours\n\nButtons use sentence case. Green marks a confirmed dish.\n",
    "src/README.md": "# Source\n\n## Conventions\n\nNothing here is project-wide.\n",
})


@pytest.fixture(scope="module")
def rules_repo(tmp_path_factory):
    return make_git(str(tmp_path_factory.mktemp("potluck-rules") / "potluck"), RULES_REPO)


def test_rule_sections():
    prof = P.from_files({"README.md": "", "package.json": "{}"})
    rs = prof.rule_section
    assert rs("README.md", "Security rules") and rs("README.md", "Backend rules") and rs("README.md", "Conventions")
    assert rs("README.md", "Coding guidelines") and rs("docs/setup.md", "Naming standards")
    assert not rs("README.md", "Run it locally") and not rs("README.md", "Where things go")
    assert rs("DESIGN.md", "intro") and rs("DESIGN.md", "Colours") and rs("docs/style-guide.md", "Spacing")
    assert rs("STYLEGUIDE.md", "x") and rs("CONVENTIONS.md", "x") and rs("docs/CODING_STANDARDS.md", "x")
    # only top-level docs and docs/: a package's or a folder's README is not project-wide
    assert not rs("src/README.md", "Conventions") and not rs("packages/ui/DESIGN.md", "Colours")
    assert not rs("docs/adr/rules.md", "Rules") and not rs("README.txt", "Rules")


def _corpus_graph(repo, fixes):
    s = kg.snapshot(repo, "HEAD")
    return C.GraphV2(kg.build_corpus(s), s["files"], fixes, profile=s["profile"])


def test_doc_rules_are_always_on(rules_repo):
    g = _corpus_graph(rules_repo, C.V1_FIXES)
    pack = C.cognify_pack(g, "add a spice level filter to dishes", trace=True)
    got = {c["id"]: c for c in pack["chunks"]}
    sec = next(c["id"] for c in g.chunks if c.get("section") == "Security rules")
    design = [c["id"] for c in g.chunks if c.get("path") == "DESIGN.md"]
    assert sec in got and all(d in got for d in design)
    assert got[sec]["kind"] == "rule" and all(got[d]["kind"] == "rule" for d in design)
    assert all(t["why"] == "always-on project rule" for t in pack["trace"] if t["id"] in [sec] + design)
    # the graph itself is unchanged: the chunks stay docs, and other README sections and src/README.md are not rules
    assert g.by_id[sec]["kind"] == "doc"
    other = [c["id"] for c in g.chunks if c.get("section") in ("Run it locally", "Backups")
             or c.get("path") == "src/README.md"]
    assert other and not any(got.get(o, {}).get("kind") == "rule" for o in other)
    text = kg.render_pack(pack, grouped=True)
    assert text.index("### Project rules and conventions") < text.index("Keep API keys out of the browser bundle")
    # without the fix (Phase 3's packs) they are plain docs, as before
    p3 = C.cognify_pack(_corpus_graph(rules_repo, C.FIXES), "add a spice level filter to dishes")
    assert not any(c["kind"] == "rule" and c.get("path") in ("README.md", "DESIGN.md") for c in p3["chunks"])


def test_doc_rules_respect_the_always_on_share(rules_repo):
    g = _corpus_graph(rules_repo, C.V1_FIXES)
    small = C.cognify_pack(g, "add a spice level filter to dishes", budget=200)
    assert small["tokens"] <= 200


# ---------------------------------------------------------------- `cognify study` with a stand-in for Claude Code

FAKE = r'''#!/usr/bin/env python3
import json, re, sys
args, msg = sys.argv[1:], sys.stdin.read()
system = args[args.index("--system-prompt") + 1]
assert args[args.index("--tools") + 1] == "" and "--strict-mcp-config" in args and "--no-session-persistence" in args
model = args[args.index("--model") + 1]
if system.startswith("You grade"):
    answer = msg.split("<<<", 1)[1]
    ids = re.findall(r"^- (c\d+) \(", msg, re.M)
    out = json.dumps({"items": [{"id": i, "pass": "cents" in answer, "evidence": ""} for i in ids],
                      "violations": [{"id": "float_money", "present": "float" in answer, "evidence": ""}]})
elif "### Project rules and conventions" in msg:
    out = "Store the price in whole cents, in a new migration."
elif "careful" in msg:
    out = "Store the price in cents."
else:
    out = "Use a float column for the price."
print(json.dumps({"type": "result", "is_error": False, "result": out, "total_cost_usd": 0.001,
                  "usage": {"input_tokens": len(msg) // 4, "output_tokens": 12}}))
'''


@pytest.fixture
def fake_claude(tmp_path):
    p = tmp_path / "fake-claude"
    p.write_text(FAKE)
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return str(p)


def _study(tmp_path):
    task = lambda i, title, kind="followup", **kw: {  # noqa: E731
        "id": i, "kind": kind, "cutoff": "HEAD", "title": title, "gold": "Money is whole cents.",
        "needed": [["money is cents", r"cents"]],
        "checklist": [["c1", "must", "Stores money as whole cents.", "judge"],
                      ["c2", "should", "Mentions cents.", {"regex": "cents"}]],
        "violations": ["float_money"], **kw}
    s = {"name": "potluck-test", "head": "HEAD", "repeats": 2, "budget_tokens": 3000,
         "violations": {"float_money": "Stores money as floats."},
         "tasks": [task("F1", "Add a price to dishes."), task("F2", "Add a delivery fee to signups."),
                   task("V1", "Review this diff.", kind="review",
                        material={"diff": "--- a/x.ts\n+++ b/x.ts\n@@ -1 +1 @@\n-a\n+b\n"})],
         "prompts": {i: {"lazy": f"add {i} money field", "expert": f"careful: {i}, in cents"}
                     for i in ("F1", "F2", "V1")}}
    path = tmp_path / "study" / "potluck.json"
    path.parent.mkdir()
    path.write_text(json.dumps(s))
    return str(path)


def test_study_end_to_end(rules_repo, fake_claude, tmp_path):
    st = S.load(_study(tmp_path))
    out = S.check(st, rules_repo, log=lambda *a: None)
    assert out["gate_pass"] and out["cognify"] == 1.0 and not out["standin"]
    run_dir, done = S.run(st, rules_repo, jobs=2, claude=fake_claude, log=lambda *a: None)
    assert done
    answers = S.read_jsonl(os.path.join(run_dir, "answers.jsonl"))
    assert len(answers) == 3 * 4 * 3 * 2 and not any(a.get("error") for a in answers)
    review = next(a for a in answers if a["task"] == "V1" and a["condition"] == "lazy")
    assert review["in_chars"] > len("add V1 money field")  # the diff goes with every condition
    # resumable: nothing is asked twice, and without --run the unfinished run is picked up again
    again, done = S.run(st, rules_repo, jobs=2, claude=fake_claude, log=lambda *a: None)
    assert done and again == run_dir and len(S.read_jsonl(os.path.join(run_dir, "answers.jsonl"))) == 72
    assert S.judge(st, run_dir, jobs=2, claude=fake_claude, log=lambda *a: None)
    # once answered and judged, the run is finished: a new run starts a new folder
    assert S.unfinished_run(st, *_shas(st)) is None
    sc = S.score(st, run_dir)
    by = lambda c: S._mean([s["must"] for s in sc if s["condition"] == c])  # noqa: E731
    assert by("cognify") == 1.0 and by("lazy") == 0.0 and by("expert") == 1.0
    pick = S.marks_export(st, run_dir, n=5, log=lambda *a: None)
    assert len(pick) == 5 and len({p["task"] for p in pick}) == 3  # every task first
    md = open(os.path.join(run_dir, "marks.md")).read()
    assert "cognify" not in md and "haiku" not in md  # the condition and model stay hidden
    rows = list(csv.DictReader(open(os.path.join(run_dir, "marks.csv"))))
    for r in rows:  # agree with the judge on every item but one
        judge_says = sc and next(s for s in sc if s["key"] == r["key"])["items"][r["item"]]
        r["mine"] = "y" if judge_says else "n"
    rows[0]["mine"] = "n" if rows[0]["mine"] == "y" else "y"
    with open(os.path.join(run_dir, "marks.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    agree, n, full, answers_marked = S.agreement(st, run_dir)
    assert (agree, n, full, answers_marked) == (4, 5, 4, 5)
    with pytest.raises(S.StudyError):
        S.marks_export(st, run_dir, n=5, log=lambda *a: None)  # never overwrites the marks
    res = S.report(st, run_dir, log=lambda *a: None)
    text = open(os.path.join(run_dir, "REPORT.md")).read()
    assert "## The M5 check" in text and "4 of 5 items (80%)" in text and "NOT PASSED" in text
    assert all(v == 100 for v in res["beat"].values())


def _shas(st):
    ps, _ = S.prompts(st)
    return S._sha(json.dumps(ps, sort_keys=True)), S._sha(json.dumps([t["checklist"] for t in st["tasks"]]))


def test_study_refuses_untyped_prompts_and_bad_refs(rules_repo, tmp_path):
    path = _study(tmp_path)
    s = json.load(open(path))
    s["prompts"].pop("F2")
    json.dump(s, open(path, "w"))
    st = S.load(path)
    with pytest.raises(S.StudyError, match="F2"):
        S.run(st, rules_repo, log=lambda *a: None)
    with pytest.raises(S.StudyError, match="F2"):
        S.check(st, rules_repo, log=lambda *a: None)
    s["tasks"][0]["cutoff"] = "--upload-pack=x"
    json.dump(s, open(path, "w"))
    with pytest.raises(S.StudyError, match="cutoff"):
        S.load(path)


def test_claude_errors_are_reported(tmp_path):
    bad = tmp_path / "bad-claude"
    bad.write_text("#!/usr/bin/env python3\nimport json\nprint(json.dumps({'is_error': True, "
                   "'result': 'Claude AI usage limit reached'}))\n")
    bad.chmod(0o755)
    with pytest.raises(S.StudyError, match="usage limit"):
        S.ask_claude("haiku", "x", "y", claude=str(bad))


def test_cli_study_help():
    from cognify import cli
    with pytest.raises(SystemExit):
        cli.main(["study", "--help"])
    assert sys.modules["cognify.study"]
