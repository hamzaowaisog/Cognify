#!/usr/bin/env python3
"""Install Cognify into Claude Code for one project: the MCP server by default, or the prompt hook if you ask.
Never both, or every prompt would get two packs.

  cognify install   --repo PATH            # MCP server (default)
  cognify install   --repo PATH --hook     # prompt hook instead
  cognify switch    --repo PATH            # swap the one that is on for the other
  cognify uninstall --repo PATH            # removes whichever is installed
  cognify status    --repo PATH

The MCP server goes into your local Claude Code config for that folder only (`claude mcp add --scope local`, kept
in ~/.claude.json under the folder). The hook goes into <repo>/.claude/settings.local.json, your own git-ignored
settings for that project: a UserPromptSubmit hook that adds the pack, and a PostToolUse hook on Bash that rebuilds
the graph in the background after a commit. Nothing else is changed.

Uninstall puts things back exactly as they were: before the hook is added, the settings file's bytes (or the fact
that there was no file, or no .claude folder) are saved in ~/.cache/cognify/<repo>/install-state.json, and a copy of
the file goes to ~/.cache/cognify/settings-backups/. If you changed nothing else in the file meanwhile, uninstall
writes those bytes back; if you did, it removes only Cognify's entries and keeps your changes.
"""
import base64, json, os, shlex, shutil, subprocess, sys, time

from .files import atomic_write

MARK = "cognify.hook"  # in the hooks' command lines; the Phase 3 script was cognify_hook.py
OLD_MARKS = ("cognify_hook.py",)
NAME = "cognify"
EVENTS = ("UserPromptSubmit", "PostToolUse")


def _is_ours(command):
    return any(m in (command or "") for m in (MARK, *OLD_MARKS))


def repo_root(repo):
    try:
        return subprocess.run(["git", "-C", os.path.expanduser(repo), "rev-parse", "--show-toplevel"],
                              capture_output=True, text=True, check=True).stdout.strip()
    except subprocess.CalledProcessError:
        sys.exit(f"{repo} is not in a git repo; Cognify works on a project's git repo")


def claude(root, *args):
    try:
        # COGNIFY_PROBE: `claude mcp get` starts the server for a health check, which isn't a session to log
        return subprocess.run(["claude", "mcp", *args], cwd=root, capture_output=True, text=True, timeout=120,
                              env={**os.environ, "COGNIFY_PROBE": "1"})
    except FileNotFoundError:
        sys.exit("the claude command isn't on your PATH; install Claude Code first")


def has_claude():
    return shutil.which("claude") is not None


# ---------------------------------------------------------------- what install changed, so uninstall can undo it

def _state_path(root):
    from .cc import cache_dir
    return os.path.join(cache_dir(root), "install-state.json")


def _state(root):
    try:
        with open(_state_path(root), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_state(root, state):
    atomic_write(_state_path(root), json.dumps(state, indent=1) + "\n")


def _trace(root, what):
    from .cc import log_event
    log_event(root, {"mode": "setup", "prompt": what, "bypass": True})


# ---------------------------------------------------------------- MCP server

def claude_config_path():
    return os.path.join(os.path.expanduser("~"), ".claude.json")


def project_entry(root):
    """This folder's entry in Claude Code's own config (~/.claude.json), read only; None when there is none."""
    try:
        with open(claude_config_path(), encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        return None
    return (cfg.get("projects") or {}).get(root)


def settings_fingerprint(root):
    """A short hash of everything Cognify's install can touch in Claude Code: the bytes of
    <repo>/.claude/settings.local.json (or that it is missing) and this folder's MCP servers in ~/.claude.json.
    Take it before install and after uninstall: the two match when uninstall put things back as they were.
    (Claude Code changes other parts of ~/.claude.json by itself during sessions, so those are left out.)"""
    import hashlib
    h = hashlib.sha256()
    try:
        with open(settings_path(root), "rb") as f:
            h.update(b"settings:" + f.read())
    except OSError:
        h.update(b"settings:-")
    if os.path.isdir(os.path.join(root, ".claude")):
        h.update(b"|folder")
    entry = project_entry(root)
    servers = (entry or {}).get("mcpServers") or {}
    h.update(b"|mcp:" + json.dumps(servers, sort_keys=True).encode())
    return h.hexdigest()[:12]


def mcp_installed(root):
    """Whether the MCP server is set up for this folder. Without Claude Code on the PATH, Claude Code's own config is
    read instead, so a server set up earlier still counts as on (and uninstall says Claude Code is needed)."""
    if not has_claude():
        return NAME in ((project_entry(root) or {}).get("mcpServers") or {})
    return claude(root, "get", NAME).returncode == 0


def mcp_install(root):
    st = _state(root)
    st["mcp"] = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "project_entry_existed": project_entry(root) is not None}
    # -I: Claude Code starts the server in the project's folder, and a project with its own cognify/ folder or
    # cognify.py would otherwise be imported in place of the installed package
    r = claude(root, "add", NAME, "--scope", "local", "--", sys.executable, "-I", "-m", "cognify.mcp_server",
               "--repo", root)
    if r.returncode != 0:
        sys.exit(f"claude mcp add failed: {(r.stderr or r.stdout).strip()}")
    _save_state(root, st)
    _trace(root, "installed the MCP server")
    print(f"MCP server installed for {root} only (local scope). Check with: claude mcp list")
    print("Start a new Claude Code session in the project for it to load (/mcp shows it).")


def mcp_uninstall(root):
    r = claude(root, "remove", NAME, "--scope", "local")
    if r.returncode != 0:
        return False
    st = _state(root)
    made = st.pop("mcp", {})
    _save_state(root, st)
    _trace(root, "removed the MCP server")
    if made and not made.get("project_entry_existed") and project_entry(root) is not None:
        print("Claude Code keeps the empty entry for this folder that it made when the server was added (in "
              "~/.claude.json, with no servers in it). It makes the same entry the first time you open Claude Code "
              "here, so Cognify leaves Claude Code's own file alone.")
    return True


# ---------------------------------------------------------------- hook

def settings_path(root):
    return os.path.join(root, ".claude", "settings.local.json")


def _load(path):
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except ValueError as e:
        sys.exit(f"{path} is not valid JSON ({e}); fix it first, so Cognify doesn't overwrite your settings")
    if not isinstance(data, dict):
        sys.exit(f"{path} is not a JSON object; fix it first, so Cognify doesn't overwrite your settings")
    return data


def _dump(data):
    return json.dumps(data, indent=2) + "\n"


def _write(path, data, mode=None):
    """Atomic write that keeps the file's permissions (a new file gets the usual 0644 less your umask). A symlinked
    settings file is written through the link, so it stays shared."""
    path = os.path.realpath(path)
    if mode is None:
        try:
            mode = os.stat(path).st_mode & 0o777
        except OSError:
            umask = os.umask(0)
            os.umask(umask)
            mode = 0o666 & ~umask
    atomic_write(path, data)
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def _read_bytes(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except FileNotFoundError:
        return None


class _Changed(Exception):
    pass


def _swap(path, seen, data, mode=None):
    """Write `data` only if the file still holds the bytes we read (`seen`), so a change Claude Code or you made in
    between is never overwritten; the caller reads again and retries."""
    if _read_bytes(path) != seen:
        raise _Changed()
    _write(path, data, mode)


def _retry(fn, tries=5):
    for i in range(tries):
        try:
            return fn()
        except _Changed:
            time.sleep(0.05 * (i + 1))
    sys.exit("the settings file kept changing while Cognify tried to update it; try again")


def _without_hook(data):
    hooks = data.get("hooks")
    if not isinstance(hooks, dict):
        return data
    for event in EVENTS:
        groups = hooks.get(event)
        if not isinstance(groups, list):
            continue
        kept = []
        for g in groups:
            if not isinstance(g, dict) or not isinstance(g.get("hooks"), list):
                kept.append(g)
                continue
            ours = [h for h in g["hooks"] if isinstance(h, dict) and _is_ours(h.get("command", ""))]
            if not ours:
                kept.append(g)
                continue
            rest = [h for h in g["hooks"] if h not in ours]
            if rest:
                kept.append({**g, "hooks": rest})
        if kept:
            hooks[event] = kept
        else:
            hooks.pop(event)
    if not hooks:
        data.pop("hooks")
    return data


def _our_commands(data):
    hooks = data.get("hooks") if isinstance(data.get("hooks"), dict) else {}
    out = []
    for event in EVENTS:
        groups = hooks.get(event)
        for g in (groups if isinstance(groups, list) else []):
            inner = g.get("hooks") if isinstance(g, dict) else None
            for h in (inner if isinstance(inner, list) else []):
                if isinstance(h, dict) and _is_ours(h.get("command", "")):
                    out.append((event, h.get("command", "")))
    return out


def hook_installed(root):
    """Whether any Cognify hook entry (prompt or rebuild) is in the settings file. A file that isn't valid JSON but
    names Cognify's hook counts as installed, so uninstall reports it instead of saying nothing is there."""
    path = settings_path(root)
    raw = _read_bytes(path)
    if raw is None:
        return False
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except ValueError:
        return any(m.encode() in raw for m in (MARK, *OLD_MARKS))
    return isinstance(data, dict) and bool(_our_commands(data))


def hook_commands(root):
    """The two hook command lines. Claude Code runs them through a shell, so both paths are shell-quoted; -I keeps a
    project's own cognify/ folder from being imported in place of the installed package."""
    base = f"{shlex.quote(sys.executable)} -I -m {MARK} --repo {shlex.quote(root)}"
    return base, base + " --after-tool"


def hook_python(command):
    """The Python an installed hook command runs (first shell word), or None."""
    try:
        words = shlex.split(command or "")
    except ValueError:
        return None
    return words[0] if words else None


def hook_install(root):
    path = settings_path(root)
    folder = os.path.dirname(path)
    folder_existed = os.path.isdir(folder)
    os.makedirs(folder, exist_ok=True)

    def attempt():
        seen = _read_bytes(path)
        data = _without_hook(_load(path))
        st = _state(root)
        st["hook"] = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "file_existed": seen is not None,
                      "original": base64.b64encode(seen).decode("ascii") if seen is not None else None,
                      "mode": (os.stat(path).st_mode & 0o777) if seen is not None else None,
                      "folder_existed": folder_existed}
        prompt_cmd, after_cmd = hook_commands(root)
        hooks = data.setdefault("hooks", {})
        hooks.setdefault("UserPromptSubmit", []).append(
            {"hooks": [{"type": "command", "command": prompt_cmd, "timeout": 30}]})
        hooks.setdefault("PostToolUse", []).append(
            {"matcher": "Bash", "hooks": [{"type": "command", "command": after_cmd, "timeout": 10}]})
        _save_state(root, st)
        _swap(path, seen, _dump(data))
        return seen

    if os.path.exists(path):
        bdir = os.path.join(os.path.expanduser("~"), ".cache", "cognify", "settings-backups")
        os.makedirs(bdir, mode=0o700, exist_ok=True)
        backup = os.path.join(bdir, f"{os.path.basename(root)}-settings.local.json.{time.strftime('%Y%m%d-%H%M%S')}")
        shutil.copy2(path, backup)
        print(f"backup of your settings: {backup}")
    _retry(attempt)
    _trace(root, "installed the prompt hook")
    ignored = subprocess.run(["git", "-C", root, "check-ignore", "-q", path]).returncode == 0
    print(f"prompt hook installed in {path}" + ("" if ignored else " (warning: git does not ignore this file)"))
    print("Start a new Claude Code session in the project for it to load (/hooks shows it).")


def hook_uninstall(root):
    """Remove Cognify's hooks. Returns False when they weren't there. When nothing else in the settings file changed
    since install, its original bytes are written back (or the file, and a folder install made, are removed)."""
    path = settings_path(root)
    folder = os.path.dirname(path)
    if not hook_installed(root):
        return False
    st = _state(root)
    made = st.get("hook")

    def attempt():
        seen = _read_bytes(path)
        data = _without_hook(_load(path))  # a file that isn't valid JSON stops here with what to fix
        if made and made.get("file_existed") and made.get("original") is not None:
            raw = base64.b64decode(made["original"])
            try:
                before = json.loads(raw.decode("utf-8-sig"))
            except ValueError:
                before = None
            if before == data:
                _swap(path, seen, raw, made.get("mode"))  # the same bytes as before install
                return "restored"
        if data:
            _swap(path, seen, _dump(data))
            return "kept" if made else "unknown"
        if _read_bytes(path) != seen:
            raise _Changed()
        os.remove(path)
        if made and not made.get("folder_existed"):
            try:
                os.rmdir(folder)  # only if install made it and it is empty
            except OSError:
                pass
        return "removed"

    how = _retry(attempt)
    if how == "kept":
        print(f"Cognify's hooks are removed from {path}; you changed other settings since install, so those are kept "
              "as they are now.")
    elif how == "unknown":
        print(f"Cognify's hooks are removed from {path}. This hook was installed before Cognify 0.5.0 (or its saved "
              "state is gone), so the file's old layout couldn't be written back; your settings are all kept.")
    st.pop("hook", None)
    _save_state(root, st)
    _trace(root, "removed the prompt hook")
    return True


# ---------------------------------------------------------------- commands

def installed(root):
    """(MCP server on, hook on). The MCP check needs Claude Code; without it, the MCP server counts as off."""
    return mcp_installed(root), hook_installed(root)


def cmd_install(a):
    root = repo_root(a.repo)
    want, other = ("hook", "MCP server") if a.hook else ("MCP server", "hook")
    has_mcp, has_hook = installed(root)
    if (a.hook and has_mcp) or (not a.hook and has_hook):
        sys.exit(f"The Cognify {other} is already installed for {root}. Only one can be on at a time, or every "
                 f"prompt would get two packs. Run `cognify switch` to swap them, or uninstall first.")
    if not a.hook and not has_claude():
        sys.exit("the claude command isn't on your PATH; install Claude Code first (or use --hook)")
    if (a.hook and has_hook) or (not a.hook and has_mcp):
        print(f"The Cognify {want} is already installed for {root}; nothing to do.")
        return
    hook_install(root) if a.hook else mcp_install(root)


def cmd_switch(a):
    root = repo_root(a.repo)
    has_mcp, has_hook = installed(root)
    if has_mcp and has_hook:
        sys.exit("Both are set up, which install refuses; run `cognify uninstall`, then install the one you want.")
    if not has_mcp and not has_hook:
        sys.exit("Cognify isn't installed for this project; run `cognify install` (MCP server) or "
                 "`cognify install --hook`.")
    to = getattr(a, "to", None) or ("mcp" if has_hook else "hook")
    if (to == "hook" and has_hook) or (to == "mcp" and has_mcp):
        print(f"The {'prompt hook' if to == 'hook' else 'MCP server'} is already the one that is on; nothing to do.")
        return
    if to == "mcp" and not has_claude():
        sys.exit("the claude command isn't on your PATH, so the MCP server can't be installed; the hook stays on")
    if to == "hook":
        if not mcp_uninstall(root):
            sys.exit("claude mcp remove failed, so the hook was not installed")
        try:
            hook_install(root)
        except SystemExit as e:
            mcp_install(root)  # put the MCP server back, so the project is never left with neither
            sys.exit(f"the hook could not be installed ({e}); the MCP server is back on")
    else:
        hook_uninstall(root)
        try:
            mcp_install(root)
        except SystemExit as e:
            hook_install(root)
            sys.exit(f"the MCP server could not be installed ({e}); the prompt hook is back on")
    print(f"switched to the {'prompt hook' if to == 'hook' else 'MCP server'}")


def cmd_uninstall(a):
    root = repo_root(a.repo)
    removed = []
    if mcp_installed(root) and mcp_uninstall(root):
        removed.append("MCP server")
    if hook_uninstall(root):
        removed.append("prompt hook")
    print(f"removed: {', '.join(removed)}" if removed else "Cognify isn't installed for this project")


def cmd_status(a):
    root = repo_root(a.repo)
    from .profile import detect, report
    has_commit = subprocess.run(["git", "-C", root, "rev-parse", "--verify", "-q", "HEAD"],
                                capture_output=True).returncode == 0
    print(report(detect(root, "HEAD"), root) if has_commit else
          f"{root} has no commit yet, so there is no project profile; Cognify reads the last commit.")
    from .notes import summary
    print(summary(root))
    print()
    hook = hook_installed(root)
    if not has_claude():
        print(f"Claude Code: not found on your PATH, so the MCP server can't be checked; prompt hook {'on' if hook else 'off'}")
        return
    mcp = mcp_installed(root)
    print(f"Claude Code: MCP server {'on' if mcp else 'off'}, prompt hook {'on' if hook else 'off'}")
    if mcp and hook:
        print("Both are set up. The hook stays silent while the MCP server is on, but run uninstall, then install one.")
