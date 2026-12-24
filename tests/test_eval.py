import json, os, subprocess, sys

from conftest import DEMO
from cognify import evaluation as E


def test_demo_suite_reproduces_frozen_numbers(demo_repo):
    suite = E.load_suite(DEMO)
    res = E.run_eval(suite, demo_repo, log=lambda *_: None)
    baseline = E.load_baseline(DEMO)
    assert E.compare(res["summary"], baseline) == []
    assert set(baseline) == set(E.CHECKS)


def test_cli_eval_passes_and_fails(demo_repo, tmp_path):
    ok = subprocess.run([sys.executable, "-m", "cognify", "eval", DEMO, "--repo", demo_repo, "--skip-update"],
                        capture_output=True, text=True)
    assert ok.returncode == 0, ok.stdout + ok.stderr
    assert "PASS" in ok.stdout
    # a suite whose frozen numbers are off by one must fail
    bad = tmp_path / "bad"
    bad.mkdir()
    for f in ("suite.json", "prs.json", "notes.md"):
        (bad / f).write_text(open(os.path.join(DEMO, f)).read())
    base = E.load_baseline(DEMO)
    base["needed"] = [base["needed"][0] - 1, base["needed"][1]]
    (bad / "baseline.json").write_text(json.dumps(base))
    r = subprocess.run([sys.executable, "-m", "cognify", "eval", str(bad), "--repo", demo_repo, "--skip-update"],
                       capture_output=True, text=True)
    assert r.returncode == 1 and "FAIL" in r.stdout


def test_suite_refs_cannot_be_git_options(tmp_path):
    import pytest
    s = json.load(open(os.path.join(DEMO, "suite.json")))
    s["head"] = "--output=/tmp/x"
    (tmp_path / "suite.json").write_text(json.dumps(s))
    with pytest.raises(ValueError):
        E.load_suite(str(tmp_path))


def test_update_replays_an_explicit_commit_list(demo_repo):
    suite = E.load_suite(DEMO)
    ctx = E._Ctx(suite, demo_repo)
    all_commits = subprocess.run(["git", "-C", demo_repo, "rev-list", "--reverse", "v0..demo-head"],
                                 capture_output=True, text=True, check=True).stdout.split()
    up = {"start": "v0", "end": "demo-head", "commits": [c[:7] for c in all_commits[:3]]}
    bad, n = E.check_update(ctx, up, suite["tasks"][:1], log=lambda *_: None)
    assert (bad, n) == (0, 3)
