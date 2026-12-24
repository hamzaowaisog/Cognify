"""`cognify doctor`: a setup check for one project. Each line says ok, warning or problem, and what to do.

It changes nothing. It checks Python and git, Claude Code, which integration is on (and that never both are), that
the installed command uses the Python doctor runs in (it never runs a program named in a settings file), that the
MCP server starts and lists its tools, the graph cache for the last commit, PR text, the notes file and the trace log.
"""
import json, os, subprocess, sys, time

from . import __version__

OK, WARN, BAD = "ok", "warning", "problem"
MIN_PYTHON = (3, 10)


def _line(level, text):
    mark = {OK: "  ok   ", WARN: "  warn ", BAD: "  FAIL "}[level]
    print(mark + text)
    return level


def _same_python(python):
    """Whether an installed command's Python is the one running doctor. doctor never runs another program named in a
    settings file: a repo could ship such a file, and running what it names would run its code."""
    try:
        return bool(python) and os.path.realpath(python) == os.path.realpath(sys.executable)
    except OSError:
        return False


def mcp_handshake(root, timeout=60):
    """Start the MCP server with this Python, the way Claude Code does, and ask for its tools; returns (tool names,
    error). It runs from Cognify's cache folder, so nothing in the project can be imported in Cognify's place, and it
    gives up after `timeout` seconds even if the server never answers."""
    import queue, threading
    from . import cc
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                        "clientInfo": {"name": "cognify-doctor", "version": __version__}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}]
    try:
        p = subprocess.Popen([sys.executable, "-m", "cognify.mcp_server", "--repo", root], cwd=cc.cache_dir(root),
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    except OSError as e:
        return None, str(e)
    lines = queue.Queue()
    threading.Thread(target=lambda: [lines.put(ln) for ln in p.stdout] and None, daemon=True).start()
    tools, err = None, "no answer"
    try:
        p.stdin.write("\n".join(json.dumps(m) for m in msgs) + "\n")
        p.stdin.flush()
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                line = lines.get(timeout=max(0.1, deadline - time.time()))
            except queue.Empty:
                break
            try:
                m = json.loads(line)
            except ValueError:
                continue
            if m.get("id") == 2:
                tools = [t["name"] for t in (m.get("result") or {}).get("tools", [])]
                break
        if tools is None and p.poll() is not None:
            err = f"the server exited with code {p.returncode}"
        return tools, None if tools is not None else err
    finally:
        try:
            p.stdin.close()
        except OSError:
            pass
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()


def run(repo):
    from . import cc, install
    from . import notes as N
    levels = []
    print(f"Cognify {__version__} doctor\n")
    v = sys.version_info
    levels.append(_line(OK if v >= MIN_PYTHON else BAD, f"Python {v.major}.{v.minor} ({sys.executable})"
                        + ("" if v >= MIN_PYTHON else f": Cognify needs {MIN_PYTHON[0]}.{MIN_PYTHON[1]} or later")))
    try:
        import importlib.metadata as md
        levels.append(_line(OK, f"MCP Python SDK {md.version('mcp')}"))
    except Exception:
        levels.append(_line(BAD, "the MCP Python SDK (mcp) is not installed; run pip install -e . in Cognify's folder"))
    try:
        root = cc.repo_root(repo)
    except (subprocess.CalledProcessError, OSError):
        _line(BAD, f"{repo} is not in a git repo")
        return 1
    levels.append(_line(OK, f"git repo {root}"))
    try:
        sha = cc.head(root)
    except subprocess.CalledProcessError:
        _line(BAD, "the repo has no commit yet; Cognify reads the last commit")
        return 1

    claude = install.has_claude()
    levels.append(_line(OK if claude else WARN, "Claude Code (claude) on your PATH" if claude else
                        "claude is not on your PATH, so the MCP server can't be installed or checked"))
    mcp = install.mcp_installed(root)  # without Claude Code, read from its config
    hook = install.hook_installed(root)
    if mcp and hook:
        levels.append(_line(BAD, "both the MCP server and the prompt hook are on; run cognify uninstall, then install one"))
    elif mcp or hook:
        levels.append(_line(OK, f"integration: {'MCP server' if mcp else 'prompt hook'}"))
    else:
        levels.append(_line(WARN, "no integration is on; run cognify install (or cognify install --hook)"))

    if hook:
        try:
            data = install._load(install.settings_path(root))
        except SystemExit as e:
            levels.append(_line(BAD, f"{e}"))
            data = {}
        cmds = [c for _, c in install._our_commands(data)]
        if data and not any("--after-tool" in c for c in cmds):
            levels.append(_line(WARN, "the hook was installed by an older Cognify, so the graph isn't rebuilt after "
                                      "a commit; run cognify switch twice, or uninstall and install --hook"))
        python = install.hook_python(cmds[0]) if cmds else None
        if not cmds:
            pass
        elif _same_python(python):
            levels.append(_line(OK, f"the hook runs this Python, with Cognify {__version__}"))
        else:
            levels.append(_line(WARN, f"the hook runs another Python ({python or 'unknown'}); run cognify doctor from "
                                      "that venv to check it, or install again from this one"))
        ignored = subprocess.run(["git", "-C", root, "check-ignore", "-q", install.settings_path(root)]).returncode == 0
        if not ignored:
            levels.append(_line(WARN, ".claude/settings.local.json is not ignored by git; add it to .gitignore"))
    if mcp and not claude:
        levels.append(_line(WARN, "the MCP server is set up in Claude Code's config, but claude isn't on your PATH to "
                                  "run or remove it"))
    elif mcp:
        r = install.claude(root, "get", install.NAME)
        line = next((ln.strip() for ln in r.stdout.splitlines() if ln.strip().startswith("Command:")), "")
        python = line[len("Command:"):].strip() if line else None  # a prefix, so C:\\ paths stay whole
        if _same_python(python):
            levels.append(_line(OK, f"the MCP server runs this Python, with Cognify {__version__}"))
            tools, err = mcp_handshake(root)
            levels.append(_line(OK if tools else BAD, f"the MCP server starts and lists {', '.join(tools)}" if tools
                                else f"the MCP server did not answer: {(err or '').strip()[:200]}"))
        else:
            levels.append(_line(WARN, f"the MCP server runs another Python ({python or 'unknown'}); run cognify doctor "
                                      "from that venv to check it, or install again from this one"))

    levels.append(_line(OK, f"Claude Code settings fingerprint {install.settings_fingerprint(root)} (take it before "
                            "install and after uninstall: they match when everything is back as it was)"))
    cached = cc.graph_cached(root, sha)
    levels.append(_line(OK if cached else WARN, f"graph for commit {sha[:7]} is "
                        + ("saved" if cached else "not built yet (the next prompt builds it; cognify init does it now)")))
    prs = os.path.exists(cc.prs_path(root))
    levels.append(_line(OK if prs else WARN, "PR descriptions and review threads fetched" if prs else
                        "no PR text yet; run cognify init (needs gh signed in)"))
    s = N.summary(root)
    levels.append(_line(BAD if "can't be read" in s else OK, s))
    rows = cc.read_traces(root)
    last = next((r for r in reversed(rows) if r.get("mode") in ("hook", "mcp")), None)
    levels.append(_line(OK, f"trace log: {len(rows)} events" + (f", last request {last['time']} ({last['mode']})"
                                                                 if last else ", no requests yet")))
    print()
    bad = levels.count(BAD)
    print("All good." if not bad and not levels.count(WARN) else
          f"{bad} problem(s), {levels.count(WARN)} warning(s).")
    return 1 if bad else 0
