"""The CLI, the prompt hook, the MCP server and the installer, on the made-up repo (no Claude Code needed)."""
import json, os, shutil, subprocess, sys

import pytest

from cognify import install


def run(args, stdin=None, cwd=None):
    return subprocess.run([sys.executable, "-m", *args], input=stdin, capture_output=True, text=True, cwd=cwd)


def test_init_and_pack(demo_repo):
    r = run(["cognify", "init", "--repo", demo_repo])
    assert r.returncode == 0, r.stderr
    assert "graph for" in r.stdout
    r = run(["cognify", "pack", "--repo", demo_repo, "--mode", "mcp", "add a daily late fee to loans"])
    assert r.returncode == 0, r.stderr
    assert "needs context" in r.stdout and "Project context from Cognify" in r.stdout
    assert "shelfwise graph at commit" in r.stdout


def test_hook_adds_context_only_when_needed(demo_repo):
    r = run(["cognify.hook", "--repo", demo_repo], json.dumps({"prompt": "add a daily late fee to loans"}))
    assert r.returncode == 0
    out = json.loads(r.stdout)["hookSpecificOutput"]
    assert out["hookEventName"] == "UserPromptSubmit"
    assert len(out["additionalContext"]) <= 9500 and "roundMoney" in out["additionalContext"]
    for prompt in ("how do I merge two sorted arrays", "/help"):
        r = run(["cognify.hook", "--repo", demo_repo], json.dumps({"prompt": prompt}))
        assert r.returncode == 0 and r.stdout == ""
    r = run(["cognify.hook", "--repo", demo_repo], "not json")
    assert r.returncode == 0 and r.stdout == ""


def mcp_session(repo, msgs, want, timeout=120):
    """Talk to the MCP server the way Claude Code does: stdin stays open until every answer in `want` is back."""
    import queue, threading, time
    p = subprocess.Popen([sys.executable, "-m", "cognify.mcp_server", "--repo", repo], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    lines = queue.Queue()
    threading.Thread(target=lambda: [lines.put(ln) for ln in p.stdout], daemon=True).start()
    out = {}
    try:
        for m in msgs:
            p.stdin.write(json.dumps(m) + "\n")
            p.stdin.flush()
            if m.get("method") == "initialize":  # Claude Code waits for the answer before going on
                end = time.time() + timeout
                while m["id"] not in out and time.time() < end:
                    r = json.loads(lines.get(timeout=end - time.time()))
                    out[r.get("id")] = r
        end = time.time() + timeout
        while not set(want) <= set(out) and time.time() < end:
            try:
                r = json.loads(lines.get(timeout=max(0.1, end - time.time())))
            except queue.Empty:
                break
            out[r.get("id")] = r
    finally:
        p.stdin.close()
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            p.kill()
    return out


def test_mcp_server(demo_repo):
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                        "clientInfo": {"name": "claude-code", "version": "2"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "project_context", "arguments": {"request": "who can approve book returns?"}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "project_status", "arguments": {}}}]
    out = mcp_session(demo_repo, msgs, {1, 2, 3, 4})
    assert set(out) == {1, 2, 3, 4}
    assert out[1]["result"]["serverInfo"]["name"] == "cognify"
    assert [t["name"] for t in out[2]["result"]["tools"]] == ["project_context", "record_note", "project_status"]
    assert "shelfwise" in out[2]["result"]["tools"][0]["description"]
    assert not out[3]["result"]["isError"] and "RolesGuard" in out[3]["result"]["content"][0]["text"]
    assert "Graph at commit" in out[4]["result"]["content"][0]["text"]
    from cognify import cc
    sessions = [e["prompt"] for e in cc.read_traces(_root(demo_repo)) if e["mode"] == "session"]
    assert sessions and sessions[-1] == "claude-code started the MCP server"


@pytest.fixture
def repo_copy(demo_repo, tmp_path):
    dst = tmp_path / "copy"
    shutil.copytree(demo_repo, dst)
    with open(dst / ".gitignore", "a") as f:
        f.write(".claude/settings.local.json\n")
    return str(dst)


def test_hook_install_keeps_other_settings(repo_copy, monkeypatch, capsys):
    path = install.settings_path(repo_copy)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mine = {"permissions": {"allow": ["Bash(ls)"]},
            "hooks": {"UserPromptSubmit": [{"hooks": [{"type": "command", "command": "echo mine"}]}]}}
    with open(path, "w") as f:
        json.dump(mine, f)
    install.hook_install(repo_copy)
    assert install.hook_installed(repo_copy)
    cmd = json.load(open(path))["hooks"]["UserPromptSubmit"][-1]["hooks"][0]["command"]
    assert "-m cognify.hook" in cmd
    assert install.hook_uninstall(repo_copy)
    assert json.load(open(path)) == mine
    assert not install.hook_installed(repo_copy)


def test_hook_install_from_nothing_leaves_nothing(repo_copy):
    install.hook_install(repo_copy)
    assert install.hook_uninstall(repo_copy)
    assert not os.path.exists(install.settings_path(repo_copy))


def test_installer_refuses_both(repo_copy, monkeypatch):
    class A:
        repo, hook = repo_copy, True
    monkeypatch.setattr(install, "mcp_installed", lambda root: True)
    with pytest.raises(SystemExit) as e:
        install.cmd_install(A)
    assert "Only one can be on at a time" in str(e.value)
    assert not install.hook_installed(repo_copy)
    monkeypatch.setattr(install, "mcp_installed", lambda root: False)
    install.cmd_install(A)
    A.hook = False

    def must_not_run(root):
        raise AssertionError("the MCP server was installed next to the hook")
    monkeypatch.setattr(install, "mcp_install", must_not_run)
    with pytest.raises(SystemExit) as e:
        install.cmd_install(A)
    assert "Only one can be on at a time" in str(e.value)


def test_hook_is_silent_when_mcp_is_on(repo_copy):
    with open(os.path.join(repo_copy, ".mcp.json"), "w") as f:
        json.dump({"mcpServers": {"cognify": {"command": "x"}}}, f)
    root = subprocess.run(["git", "-C", repo_copy, "rev-parse", "--show-toplevel"], capture_output=True,
                          text=True).stdout.strip()
    r = run(["cognify.hook", "--repo", root], json.dumps({"prompt": "add a daily late fee to loans"}))
    assert r.returncode == 0 and r.stdout == ""


# ---------------------------------------------------------------- M4: one installer

FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_claude")


@pytest.fixture
def fake_claude(monkeypatch):
    """Claude Code's `claude mcp` commands, faked, unless the real claude is wanted (COGNIFY_REAL_CLAUDE=1)."""
    if not os.environ.get("COGNIFY_REAL_CLAUDE"):
        monkeypatch.setenv("PATH", FAKE + os.pathsep + os.environ["PATH"])
    if not shutil.which("claude"):
        pytest.skip("no claude command")
    yield


def _root(path):
    return subprocess.run(["git", "-C", path, "rev-parse", "--show-toplevel"], capture_output=True,
                          text=True).stdout.strip()


def _commit(repo, name="NEW.md", text="new\n"):
    with open(os.path.join(repo, name), "w") as f:
        f.write(text)
    subprocess.run(["git", "-C", repo, "add", name], check=True)
    subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x"],
                   check=True)


class Args:
    def __init__(self, repo, hook=False, to=None):
        self.repo, self.hook, self.to = repo, hook, to


def test_hook_uninstall_restores_the_exact_bytes(repo_copy):
    root = _root(repo_copy)
    path = install.settings_path(root)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mine = '{\n    "permissions": {"allow": ["Bash(ls)"]},\n    "env": {"A": "1"}\n}'  # own layout, no newline at end
    with open(path, "w") as f:
        f.write(mine)
    os.chmod(path, 0o640)
    install.hook_install(root)
    data = json.load(open(path))
    assert any("--after-tool" in h["command"] for g in data["hooks"]["PostToolUse"] for h in g["hooks"])
    assert data["hooks"]["PostToolUse"][0]["matcher"] == "Bash"
    assert install.hook_uninstall(root)
    assert open(path, "rb").read() == mine.encode()
    assert oct(os.stat(path).st_mode & 0o777) == oct(0o640)


def test_hook_uninstall_removes_the_folder_it_made(tmp_path):
    repo = str(tmp_path / "tiny")
    os.makedirs(repo)
    subprocess.run(["git", "init", "-q", repo], check=True)
    _commit(repo, "README.md", "# tiny\n")
    root = _root(repo)
    folder = os.path.join(root, ".claude")
    assert not os.path.exists(folder)
    install.hook_install(root)
    assert install.hook_uninstall(root)
    assert not os.path.exists(folder)
    os.makedirs(folder)  # a .claude folder that was there before stays
    install.hook_install(root)
    assert install.hook_uninstall(root)
    assert os.path.isdir(folder) and not os.listdir(folder)


def test_hook_uninstall_keeps_changes_made_since_install(repo_copy, capsys):
    root = _root(repo_copy)
    path = install.settings_path(root)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write('{"env": {"A": "1"}}')
    install.hook_install(root)
    data = json.load(open(path))
    data["env"]["B"] = "2"
    with open(path, "w") as f:
        json.dump(data, f)
    assert install.hook_uninstall(root)
    assert json.load(open(path)) == {"env": {"A": "1", "B": "2"}}
    assert "kept as they are now" in capsys.readouterr().out


def test_hook_install_refuses_a_broken_settings_file(repo_copy):
    root = _root(repo_copy)
    path = install.settings_path(root)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write("{not json")
    with pytest.raises(SystemExit) as e:
        install.hook_install(root)
    assert "not valid JSON" in str(e.value)
    assert open(path).read() == "{not json"


def test_mcp_install_and_uninstall_leave_claude_config_as_before(repo_copy, fake_claude):
    root = _root(repo_copy)
    cfg = install.claude_config_path()
    install.claude(root, "add", "other", "--scope", "local", "--", "echo", "hi")  # the project already has an entry
    before = open(cfg, "rb").read()
    install.cmd_install(Args(root))
    assert install.mcp_installed(root)
    install.cmd_uninstall(Args(root))
    assert not install.mcp_installed(root)
    assert open(cfg, "rb").read() == before
    install.claude(root, "remove", "other", "--scope", "local")


def test_switch_both_ways_and_refusals(repo_copy, fake_claude):
    root = _root(repo_copy)
    fp = install.settings_fingerprint(root)
    with pytest.raises(SystemExit) as e:
        install.cmd_switch(Args(root))
    assert "isn't installed" in str(e.value)
    install.cmd_install(Args(root, hook=True))
    with pytest.raises(SystemExit) as e:
        install.cmd_install(Args(root))
    assert "Only one can be on at a time" in str(e.value)
    install.cmd_switch(Args(root))
    assert install.installed(root) == (True, False)
    assert not os.path.exists(install.settings_path(root))  # the hook left nothing behind
    with pytest.raises(SystemExit):
        install.cmd_install(Args(root, hook=True))
    install.cmd_switch(Args(root, to="hook"))
    assert install.installed(root) == (False, True)
    assert install.settings_fingerprint(root) != fp
    install.cmd_uninstall(Args(root))
    assert install.installed(root) == (False, False)
    assert install.settings_fingerprint(root) == fp
    from cognify import cc
    setup = [r["prompt"] for r in cc.read_traces(root) if r["mode"] == "setup"]
    assert setup[-2:] == ["installed the prompt hook", "removed the prompt hook"]


def _wait(cond, seconds=60):
    import time
    end = time.time() + seconds
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.25)
    return False


def test_after_tool_hook_rebuilds_after_a_commit(repo_copy):
    from cognify import cc
    root = _root(repo_copy)
    cc.load_graph(root)
    r = run(["cognify.hook", "--repo", root, "--after-tool"], json.dumps({"tool_name": "Bash"}))
    assert r.returncode == 0 and r.stdout == ""
    _commit(root)
    assert not cc.graph_cached(root)
    r = run(["cognify.hook", "--repo", root, "--after-tool"],
            json.dumps({"tool_name": "Bash", "tool_input": {"command": "git commit -m x"}}))
    assert r.returncode == 0 and r.stdout == ""
    assert _wait(lambda: cc.graph_cached(root))
    assert _wait(lambda: any(e["mode"] == "rebuild" for e in cc.read_traces(root)))


def test_mcp_server_rebuilds_after_a_commit(repo_copy):
    from cognify import cc
    root = _root(repo_copy)
    cc.load_graph(root)
    env = {**os.environ, "COGNIFY_WATCH_S": "0.3"}
    p = subprocess.Popen([sys.executable, "-m", "cognify.mcp_server", "--repo", root], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
    try:
        import time
        time.sleep(1)
        _commit(root, "OTHER.md")
        assert _wait(lambda: cc.graph_cached(root))
    finally:
        p.stdin.close()
        p.wait(timeout=10)


def test_trace_log_has_sessions_and_rotates(repo_copy, monkeypatch):
    from cognify import cc
    root = _root(repo_copy)
    r = run(["cognify.hook", "--repo", root], json.dumps({"prompt": "add a daily late fee to loans", "session_id": "s-1"}))
    assert r.returncode == 0 and r.stdout
    last = cc.read_traces(root)[-1]
    assert last["session"] == "s-1" and last["mode"] == "hook" and last["pieces"] and last["type"]
    r = run(["cognify", "log", "--repo", root, "--session", "s-1", "--json"])
    assert r.returncode == 0 and json.loads(r.stdout.splitlines()[-1])["session"] == "s-1"
    monkeypatch.setattr(cc, "TRACE_MAX", 10)
    cc.log_event(root, {"mode": "setup", "prompt": "x"})
    assert os.path.exists(cc.trace_path(root)[:-len(".jsonl")] + ".1.jsonl")
    assert any(e.get("session") == "s-1" for e in cc.read_traces(root))


def test_doctor(repo_copy, fake_claude):
    root = _root(repo_copy)
    install.cmd_install(Args(root, hook=True))
    r = run(["cognify", "doctor", "--repo", root])
    assert r.returncode == 0, r.stdout + r.stderr
    assert "integration: prompt hook" in r.stdout and "the hook runs this Python" in r.stdout
    install.cmd_switch(Args(root))
    r = run(["cognify", "doctor", "--repo", root], cwd=root)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "integration: MCP server" in r.stdout and "lists project_context, record_note, project_status" in r.stdout
    install.cmd_uninstall(Args(root))


def test_hook_commands_are_shell_quoted(tmp_path):
    import shlex
    root = str(tmp_path / "it's a $(touch pwned) repo")
    prompt_cmd, after_cmd = install.hook_commands(root)
    words = shlex.split(prompt_cmd)
    assert words[0] == sys.executable and words[1:4] == ["-I", "-m", "cognify.hook"] and words[-1] == root
    assert shlex.split(after_cmd)[-2:] == [root, "--after-tool"]
    assert install.hook_python(prompt_cmd) == sys.executable


def test_symlinked_settings_stay_a_symlink(repo_copy, tmp_path):
    root = _root(repo_copy)
    shared = tmp_path / "shared-settings.json"
    shared.write_text('{"env": {"A": "1"}}')
    path = install.settings_path(root)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    os.symlink(shared, path)
    install.hook_install(root)
    assert os.path.islink(path) and install.hook_installed(root)
    assert install.hook_uninstall(root)
    assert os.path.islink(path) and shared.read_text() == '{"env": {"A": "1"}}'


def test_uninstall_finds_a_lone_rebuild_hook_and_a_broken_file(repo_copy):
    root = _root(repo_copy)
    install.hook_install(root)
    path = install.settings_path(root)
    data = json.load(open(path))
    del data["hooks"]["UserPromptSubmit"]
    json.dump(data, open(path, "w"))
    assert install.hook_installed(root)
    assert install.hook_uninstall(root)
    assert not install.hook_installed(root)
    install.hook_install(root)
    with open(path, "a") as f:
        f.write("oops")
    assert install.hook_installed(root)
    with pytest.raises(SystemExit) as e:
        install.hook_uninstall(root)
    assert "not valid JSON" in str(e.value)


def test_failed_switch_puts_the_old_one_back(repo_copy, fake_claude, monkeypatch):
    root = _root(repo_copy)
    install.cmd_install(Args(root))

    def broken(root):
        raise SystemExit("disk full")
    monkeypatch.setattr(install, "hook_install", broken)
    with pytest.raises(SystemExit) as e:
        install.cmd_switch(Args(root))
    assert "the MCP server is back on" in str(e.value)
    assert install.mcp_installed(root)
    install.cmd_uninstall(Args(root))


def test_bad_watch_interval_falls_back(monkeypatch):
    from cognify import mcp_server
    monkeypatch.setenv("COGNIFY_WATCH_S", "soon")
    assert mcp_server._interval() == 5.0
    monkeypatch.setenv("COGNIFY_WATCH_S", "-1")
    assert mcp_server._interval() == 5.0
