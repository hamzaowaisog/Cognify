#!/usr/bin/env python3
"""Cognify as a Claude Code prompt hook (UserPromptSubmit).

Claude Code runs this on every prompt you send in the project. It reads the prompt from stdin, and:
  - prompts that need no project context (general coding questions, slash commands) get nothing added;
  - every other prompt gets a compact Cognify pack added next to it (under Claude Code's 10,000-character
    limit for hook context).
It never blocks a prompt: on any error it adds nothing and exits 0. Set COGNIFY_OFF=1 to switch it off.
With --after-tool it is the PostToolUse hook on Bash instead: when a command (usually git commit) moved the last
commit, it starts the new graph's build in the background, so the next prompt doesn't wait for it.
If the Cognify MCP server is also set up for the project, it adds nothing, so a prompt never gets two packs.
Install with `cognify install --hook`, not by hand.
"""
import json, os, sys, time


def mcp_also_on(root):
    """True when the Cognify MCP server is set up for this project too (local, project or user scope)."""
    try:
        cfg = json.load(open(os.path.join(os.path.expanduser("~"), ".claude.json"), encoding="utf-8"))
        if "cognify" in (cfg.get("mcpServers") or {}):
            return True
        if "cognify" in ((cfg.get("projects") or {}).get(root, {}).get("mcpServers") or {}):
            return True
    except (OSError, ValueError):
        pass
    try:
        return "cognify" in (json.load(open(os.path.join(root, ".mcp.json"), encoding="utf-8")).get("mcpServers") or {})
    except (OSError, ValueError):
        return False


def _repo_arg(data):
    repo = None
    if "--repo" in sys.argv:
        repo = sys.argv[sys.argv.index("--repo") + 1]
    return repo or os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or os.getcwd()


def after_tool(data):
    """PostToolUse on Bash: rebuild in the background if the command moved the last commit. Prints nothing."""
    if data.get("tool_name") not in (None, "Bash"):
        return
    from . import cc
    root = cc.repo_root(_repo_arg(data))
    if mcp_also_on(root):
        return  # the MCP server rebuilds by itself
    cc.spawn_rebuild(root, "commit")


def run():
    t0 = time.time()
    if os.environ.get("COGNIFY_OFF"):
        return
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return
    if not isinstance(data, dict):
        return
    if "--after-tool" in sys.argv:
        after_tool(data)
        return
    prompt = (data.get("prompt") or data.get("user_prompt") or "").strip()
    if not prompt or prompt.startswith("/"):
        return
    repo = _repo_arg(data)

    from . import cc
    from . import graph as C
    from . import notes as N
    root = cc.repo_root(repo)
    if mcp_also_on(root):
        return  # the MCP server is on for this project: one pack per prompt is enough
    g, sha, built = cc.load_graph(root)
    need, why = C.triage(g, prompt)
    notes = None
    if not need:  # a prompt the bypass would let through still gets a recorded note that bears on it
        try:
            notes = N.read(root)
        except N.NotesError:
            notes = None
        if notes and N.select(g, notes, prompt)[0]:
            need, why = True, "a recorded note bears on it"
    from . import code as K
    rec = {"mode": "hook", "session": str(data.get("session_id") or "")[:64], "commit": sha[:7],
           "prompt": prompt[:200], "type": K.request_type(prompt), "bypass": not need, "reason": why,
           "graph_built": built}
    if not need:
        rec["ms"] = int((time.time() - t0) * 1000)
        cc.log_event(root, rec)
        return
    text, ids, _ = cc.make_pack(root, g, sha, prompt, "hook", notes=notes)
    rec.update(chars=len(text), pieces=ids, ms=int((time.time() - t0) * 1000))
    cc.log_event(root, rec)
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": text}}))


def main():
    try:
        run()
    except Exception as e:  # never block or break a prompt
        print(f"cognify hook: {e}", file=sys.stderr)
    sys.exit(0)


if __name__ == "__main__":
    main()
