"""cognify: project context for Claude Code.

  cognify init      [--repo PATH]                 build the graph for the repo's last commit, fetch PR text with gh
  cognify pack      [--repo PATH] [--mode hook|mcp] "prompt"   print the pack a prompt would get
  cognify log       [--repo PATH] [-n 30] [--session S] [--all] [--json]   what Cognify added, prompt by prompt
  cognify install   [--repo PATH] [--hook]        the MCP server for this project (default), or the prompt hook
  cognify switch    [--repo PATH] [--to mcp|hook]  swap the one that is on for the other
  cognify uninstall [--repo PATH]                 removes whichever is installed, leaving Claude Code's settings as before
  cognify doctor    [--repo PATH]                 check the setup and say what to fix
  cognify status    [--repo PATH]                 the project profile (modules, schema, rules...) and the integration
  cognify note      [--repo PATH] [--decision] [--about A,B] [--replaces ID] [--title T] "text"
                                                  record a decision or memory note in the repo's .cognify/notes.md
  cognify note      --list [--repo PATH]          the recorded decisions and notes, and which are replaced
  cognify eval      SUITE --repo PATH [--freeze-new]   no-model regression checks against the suite's frozen numbers
  cognify study     check|run|judge|marks|report STUDY [--repo PATH] [--run DIR]
                                                  a model study: answers with Cognify's pack vs wide search (see study.py)

The graph and PR text are cached under ~/.cache/cognify. The only file Cognify writes in your repo is
.cognify/notes.md, when you (or Claude, with your agreement) record a note; commit it like any other change.
"""
import argparse, json, os, sys, time

from . import __version__


def _root(a):
    from . import cc
    return cc.repo_root(a.repo)


def cmd_init(a):
    from . import cc
    from . import graph as C
    from .prs import fetch_prs
    repo = _root(a)
    if not os.path.exists(cc.prs_path(repo)) or a.refresh_prs:
        print("fetching PR descriptions and review threads with gh ...")
        try:
            fetch_prs(repo, cc.prs_path(repo))
        except Exception as e:  # no gh, not signed in, no network: the graph still works without PR text
            print(f"could not fetch PR text ({e}); continuing without it")
    t = time.time()
    C.background_df()  # the word list the bypass compares against, built once from Python's own library
    g, sha, built = cc.load_graph(repo)
    print(f"graph for {sha[:7]}: {len(g.chunks)} pieces, {'built' if built else 'loaded'} in {time.time() - t:.1f} s")
    print(f"cache: {cc.cache_dir(repo)}")


def cmd_pack(a):
    from . import cc
    from . import graph as C
    repo = _root(a)
    g, sha, _ = cc.load_graph(repo)
    from . import code as K
    need, why = C.triage(g, a.prompt)
    print(f"# bypass check: {'needs context' if need else 'BYPASS'} ({why}); request type: "
          f"{K.request_type(a.prompt)}\n")
    text, ids, _ = cc.make_pack(repo, g, sha, a.prompt, a.mode)
    print(f"# {a.mode} pack: {len(text)} characters, {len(ids)} pieces\n")
    print(text)


def cmd_log(a):
    from . import cc
    repo = _root(a)
    rows = cc.read_traces(repo)
    if a.session:
        rows = [r for r in rows if str(r.get("session", "")).startswith(a.session)]
    if not a.all:
        rows = [r for r in rows if r.get("mode") in ("hook", "mcp", "note", "session")]
    if not rows:
        sys.exit("no requests logged yet" if not a.session else "nothing logged for that session")
    if a.json:
        for r in rows[-a.n:]:
            print(json.dumps(r))
        return
    for r in rows[-a.n:]:
        if r.get("mode") in ("hook", "mcp"):
            what = "bypassed" if r.get("bypass") else f"{r.get('chars', 0):>5} chars, {len(r.get('pieces', []))} pieces"
            if r.get("graph_built"):
                what += ", built"
        else:
            what = ""
        sess = str(r.get("session") or "")[:8]
        print(f"{r['time']}  {r['mode']:7}  {sess:8}  {r.get('ms', 0):>5} ms  {what:36}  {r.get('prompt', '')[:70]}")
    by = {}
    for r in rows:
        if r.get("mode") in ("hook", "mcp"):
            by.setdefault(r["mode"], []).append(r)
    for m, rs in by.items():
        added = [r for r in rs if not r.get("bypass")]
        sessions = {r.get("session") for r in rs if r.get("session")}
        print(f"\n{m}: {len(rs)} requests in {len(sessions) or '?'} session(s), {len(added)} with context, "
              f"median {sorted(r.get('ms', 0) for r in rs)[len(rs) // 2]} ms, "
              f"{sum(1 for r in rs if r.get('graph_built'))} waited for a graph build")


def cmd_switch(a):
    from .install import cmd_switch as switch
    switch(a)


def cmd_doctor(a):
    from . import doctor
    sys.exit(doctor.run(a.repo))


def cmd_note(a):
    from . import notes as N
    repo = _root(a)
    if a.list:
        try:
            ns = N.read(repo)
        except N.NotesError as e:
            sys.exit(str(e))
        if not ns:
            print(f"no recorded decisions or notes yet ({N.NOTES_PATH})")
            return
        for n in ns:
            state = f"replaced by {n['replaced_by']}" if n["replaced_by"] else (
                "in use (in a loop)" if n.get("loop") else "in use")
            print(f"{n['id']:6} {n['kind']:8} {n.get('date') or '':10}  {state:16}  {n.get('title', '')[:70]}")
        return
    text = " ".join(a.text).strip()
    if not text:
        sys.exit('give the note\'s text: cognify note "..." (or --list)')
    about = [x for x in (a.about or "").split(",") if x.strip()]
    try:
        n = N.add(repo, text, kind="decision" if a.decision else "note", title=a.title, about=about,
                  replaces=[a.replaces] if a.replaces else [])
    except (ValueError, N.NotesError) as e:
        sys.exit(str(e))
    if n.get("duplicate"):
        print(f"{n['kind']} {n['id']} already records exactly this; nothing added")
    else:
        from . import cc
        cc.log_event(repo, {"mode": "note", "session": "cli", "commit": "", "bypass": False,
                            "prompt": f"recorded {n['kind']} {n['id']}: {n.get('title', '')}"[:200]})
        print(f"recorded {n['kind']} {n['id']} in {os.path.join(repo, N.NOTES_PATH)}"
              + (f", replacing {a.replaces}" if a.replaces else "") + " (not committed)")
    if n.get("ignored"):
        print(f"warning: git ignores {N.NOTES_PATH} in this repo, so it won't be committed; "
              f"add !{N.NOTES_PATH} to .gitignore to keep it with the code")


def cmd_install(a):
    from . import install
    install.cmd_install(a)


def cmd_uninstall(a):
    from . import install
    install.cmd_uninstall(a)


def cmd_status(a):
    from . import install
    install.cmd_status(a)


def cmd_eval(a):
    from . import evaluation as E
    if not a.suite:
        sys.exit("name a suite (a folder, or a name under ~/.cognify/suites)")
    if not a.repo:
        sys.exit("--repo is required to run a suite")
    if (a.freeze or a.freeze_new) and a.skip_update:
        sys.exit("--freeze and --freeze-new need the whole suite: run it without --skip-update")
    folder = E.find_suite(a.suite)
    suite = E.load_suite(folder)
    repo = os.path.abspath(os.path.expanduser(a.repo))
    print(f"== cognify {__version__} eval: suite {suite.get('name')} on {repo} (head {suite['head']})")
    res = E.run_eval(suite, repo, skip_update=a.skip_update)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1)
    if a.freeze:
        with open(os.path.join(folder, "baseline.json"), "w", encoding="utf-8") as f:
            json.dump(E.freeze(res["summary"]), f, indent=1)
        print(f"froze these numbers as the baseline in {folder}")
        return
    baseline = E.load_baseline(folder)
    if baseline is None and a.freeze_new:
        baseline = {}
    if baseline is None:
        sys.exit("this suite has no baseline.json yet: run again with --freeze to set one")
    if a.skip_update:
        baseline = {k: v for k, v in baseline.items() if not k.startswith("update_")}
    diffs = E.compare(res["summary"], baseline)
    print(f"\n({res['seconds']} s)")
    if diffs:
        print("FAIL: the run differs from the frozen numbers:\n  " + "\n  ".join(diffs))
        sys.exit(1)
    print(f"PASS: all {len(baseline)} frozen numbers reproduced exactly")
    if a.freeze_new:
        new = {k: v for k, v in E.freeze(res["summary"]).items() if k not in baseline}
        if new:
            with open(os.path.join(folder, "baseline.json"), "w", encoding="utf-8") as f:
                json.dump({**baseline, **new}, f, indent=1)
            print(f"added {len(new)} new numbers to the baseline (the frozen ones are unchanged): {', '.join(new)}")


def cmd_study(a):
    from . import study as S
    try:
        st = S.load(a.study)
        if a.step in ("check", "run") and not a.repo:
            sys.exit("give the project's repo with --repo PATH")
        run_dir = os.path.abspath(os.path.expanduser(a.run)) if a.run else None
        if a.step == "check":
            out = S.check(st, os.path.abspath(a.repo), standin=a.standin)
            sys.exit(0 if out["gate_pass"] or a.standin else 1)
        if a.step == "run":
            models = tuple(a.models.split(",")) if a.models else tuple(S.MODELS)
            bad = [m for m in models if m not in S.MODELS]
            if bad:
                sys.exit(f"unknown model {', '.join(bad)}; use {', '.join(S.MODELS)}")
            tasks = set(a.tasks.split(",")) if a.tasks else None
            run_dir, finished = S.run(st, os.path.abspath(a.repo), run_dir, models, a.repeats, tasks, jobs=a.jobs,
                                      claude=a.claude, new=a.new)
            if finished and not a.no_judge:
                finished = S.judge(st, run_dir, jobs=a.jobs, claude=a.claude)
            if finished and not a.no_judge:
                S.report(st, run_dir)
            sys.exit(0 if finished else 1)
        run_dir = run_dir or S.newest_run(st)
        if a.step == "judge":
            sys.exit(0 if S.judge(st, run_dir, jobs=a.jobs, claude=a.claude) else 1)
        if a.step == "marks":
            S.marks_export(st, run_dir, n=a.n)
        if a.step == "report":
            S.report(st, run_dir)
    except S.StudyError as e:
        sys.exit(f"cognify study: {e}")


def cmd_hook(a):
    from . import hook
    hook.main()


def cmd_mcp(a):
    from . import mcp_server
    mcp_server.main(a.repo)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="cognify", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"cognify {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def with_repo(name, **kw):
        p = sub.add_parser(name, **kw)
        p.add_argument("--repo", default=".", help="the project's git repo (default: current folder)")
        return p

    p = with_repo("init", aliases=["prepare"], help="build the graph and fetch PR text")
    p.add_argument("--refresh-prs", action="store_true")
    p = with_repo("pack", help="print the pack a prompt would get")
    p.add_argument("--mode", choices=("hook", "mcp"), default="hook"); p.add_argument("prompt")
    p = with_repo("log", help="what Cognify added, prompt by prompt"); p.add_argument("-n", type=int, default=30)
    p.add_argument("--session", help="only this Claude Code session (a prefix is enough)")
    p.add_argument("--all", action="store_true", help="also rebuilds, installs and uninstalls")
    p.add_argument("--json", action="store_true", help="the raw trace lines, one JSON object each")
    p = with_repo("install", help="add the MCP server (default) or the prompt hook to Claude Code for this project")
    p.add_argument("--hook", action="store_true", help="install the prompt hook instead of the MCP server")
    with_repo("uninstall", help="remove whichever integration is installed, leaving Claude Code's settings as before")
    p = with_repo("switch", help="swap the integration that is on (MCP server or prompt hook) for the other")
    p.add_argument("--to", choices=("mcp", "hook"), help="the one to switch to (default: the other one)")
    with_repo("doctor", help="check the setup for this project and say what to fix")
    with_repo("status", help="the project profile Cognify found, and which integration is on")
    p = with_repo("note", help="record a decision or memory note in the repo's .cognify/notes.md")
    p.add_argument("text", nargs="*"); p.add_argument("--decision", action="store_true", help="a decision (default: a note)")
    p.add_argument("--title"); p.add_argument("--about", help="comma-separated modules, models, fields, functions or files")
    p.add_argument("--replaces", metavar="ID", help="the id of an earlier note this one replaces")
    p.add_argument("--list", action="store_true", help="list the recorded notes instead")
    p = sub.add_parser("eval", help="no-model regression checks")
    p.add_argument("suite", nargs="?"); p.add_argument("--repo")
    p.add_argument("--skip-update", action="store_true", help="skip the commit-by-commit update check (the slow part)")
    p.add_argument("--freeze", action="store_true", help="save this run's numbers as the suite's baseline")
    p.add_argument("--freeze-new", action="store_true",
                   help="if every frozen number reproduces, also freeze the numbers the baseline doesn't have yet")
    p.add_argument("--json", help="also write the full results to this file")
    p = sub.add_parser("study", help="a model study: answers with Cognify's pack vs wide search, judged")
    p.add_argument("step", choices=("check", "run", "judge", "marks", "report")); p.add_argument("study")
    p.add_argument("--repo"); p.add_argument("--run", help="the run folder (default: the newest)")
    p.add_argument("--models", help="comma-separated: haiku,sonnet,opus (default: all three)")
    p.add_argument("--repeats", type=int); p.add_argument("--tasks", help="comma-separated task ids (default: all)")
    p.add_argument("--jobs", type=int, default=3, help="calls at once (default 3)")
    p.add_argument("--claude", default="claude", help="the Claude Code command (default: claude)")
    p.add_argument("--no-judge", action="store_true", help="run: get the answers only")
    p.add_argument("--new", action="store_true", help="run: start a new run even if an earlier one is unfinished")
    p.add_argument("--standin", action="store_true", help="check: use stand-in prompts where none are typed")
    p.add_argument("-n", type=int, default=20, help="marks: how many answers to pick (default 20)")
    sub.add_parser("hook", help="(used by Claude Code) the prompt hook")
    p = sub.add_parser("mcp", help="(used by Claude Code) the MCP server on stdio"); p.add_argument("--repo")
    a = ap.parse_args(argv)
    {"init": cmd_init, "prepare": cmd_init, "pack": cmd_pack, "log": cmd_log, "install": cmd_install,
     "uninstall": cmd_uninstall, "switch": cmd_switch, "doctor": cmd_doctor, "status": cmd_status, "note": cmd_note, "eval": cmd_eval, "study": cmd_study, "hook": cmd_hook, "mcp": cmd_mcp}[a.cmd](a)


if __name__ == "__main__":
    main()
