#!/usr/bin/env python3
"""Cognify as an MCP server for Claude Code (stdio), on the official MCP Python SDK (the mcp package).

Claude decides when to call it. Three tools:
  project_context(request, diff?, budget?)  the Cognify pack for a request: past decisions (PRs, review threads,
                                            ADRs), conventions, related code and a map of related files
  record_note(text, kind?, title?, about?, replaces?)
                                            add a decision or memory note to the project's .cognify/notes.md, once
                                            the user has agreed to record it (M3)
  project_status()                          which commit the graph is at and what it holds

Install with `cognify install` (it runs `claude mcp add cognify --scope local -- python -I -m cognify.mcp_server
--repo <repo>`), not by hand. The rest of Cognify (the engine, the CLI, the prompt hook) uses only the standard
library; only this server imports the SDK.
"""
import json, os, sys, threading, time

from . import __version__
from . import cc
from . import code as K
from . import graph as C
from . import notes as N

REPO = None
_lock = threading.Lock()

def tools(name="this"):
    return [
    {"name": "project_context",
     "description": (f"Look up what the {name} project already knows that bears on a request: past "
                     "decisions (pull request descriptions, review threads, ADRs), conventions, the code that "
                     "answers it (whole methods, models and role checks, followed along the call path), the "
                     "routes and the roles they allow, and a map of related files. CLAUDE.md and .claude/rules are "
                     "not repeated. Call it before answering a question about this code or planning a fix, a "
                     "feature or a review, with the user's request in their words. For a review of uncommitted "
                     "changes it reads them itself; pass a diff only to review something else."),
     "inputSchema": {"type": "object", "properties": {
         "request": {"type": "string", "description": "The user's request, in their words."},
         "diff": {"type": "string", "description": "Optional unified diff to review (default for a review: the uncommitted changes)."},
         "budget": {"type": "integer", "description": "Optional size of the pack in estimated tokens (default 6000)."}},
         "required": ["request"]}},
    {"name": "record_note",
     "description": (f"Record a decision or a memory note in the {name} project's notes file ({N.NOTES_PATH} in the "
                     "repo), so later requests get it from project_context. Use it only when the user has agreed "
                     "to record this note: ask them first, for example when a design choice has just been settled "
                     "('should I record that as a decision?'), or when they ask you to remember something about "
                     "the project. Write what was decided and why in plain words, with the names it is about "
                     "(modules, models, fields, functions, files). If it changes an earlier note, pass that note's "
                     "id (shown in project_context) as replaces: the older one is kept as history and leaves the "
                     "packs. The file is changed in the working tree and not committed."),
     "inputSchema": {"type": "object", "properties": {
         "text": {"type": "string", "description": "The decision or note, in plain words: what and why."},
         "kind": {"type": "string", "enum": list(N.KINDS), "description": "decision (default) or note."},
         "title": {"type": "string", "description": "Optional short title (default: the first sentence)."},
         "about": {"type": "array", "items": {"type": "string"},
                   "description": "Optional names it is about: modules, models, fields, functions or file paths."},
         "replaces": {"type": "string", "description": "Optional id of an earlier note this one replaces."}},
         "required": ["text"]}},
    {"name": "project_status",
     "description": "Which commit Cognify's project graph is at, and how many pieces of each kind it holds.",
     "inputSchema": {"type": "object", "properties": {}}},
    ]


def _interval(default=5.0):
    try:
        v = float(os.environ.get("COGNIFY_WATCH_S") or default)
        return v if v > 0 else default
    except ValueError:
        return default


WATCH_EVERY_S = _interval()


def graph():
    with _lock:
        return cc.load_graph(cc.repo_root(REPO))


def watch_commits(stop=None, every=WATCH_EVERY_S):
    """Rebuild after each commit: check the last commit every few seconds and build its graph as soon as it moves,
    so the next project_context call doesn't wait for a build. Runs in a background thread for the server's life."""
    stop = stop or threading.Event()
    done = None  # the last commit whose graph is known to be saved
    while not stop.wait(every):
        try:
            root = cc.repo_root(REPO)
            sha = cc.head(root)
            if sha == done:
                continue
            if not cc.graph_cached(root, sha):
                with _lock:
                    cc.rebuild(root, "commit")  # returns at once if another build holds the lock: retried next tick
            if cc.graph_cached(root, sha):
                done = sha
        except Exception as e:  # a repo mid-rebase or a damaged cache: try again on the next tick
            print(f"cognify: watch: {e}", file=sys.stderr)


def call_tool(name, args):
    t0 = time.time()
    root = cc.repo_root(REPO)
    if name == "project_status":
        g, sha, built = graph()
        stats = C.kg.graph_stats(g)
        return (f"Graph at commit {sha[:7]} ({'built now' if built else 'from cache'}); pieces by kind: "
                f"{json.dumps(stats['chunks'])}; links: {stats['edges']}. PR text "
                f"{'loaded' if os.path.exists(cc.prs_path(root)) else 'missing'}. {notes_summary(root)}")
    if name == "record_note":
        reps = args.get("replaces")
        reps = [reps] if isinstance(reps, str) and reps.strip() else (reps or [])
        about = args.get("about") or []
        if isinstance(about, str):
            about = [a for a in about.split(",")]
        n = N.add(root, args.get("text") or "", kind=args.get("kind") or "decision", title=args.get("title"),
                  about=about, replaces=reps, source="recorded through Claude Code (record_note)")
        warn = (f" Note: git ignores {N.NOTES_PATH} in this repo, so it won't be committed unless the user adds "
                f"!{N.NOTES_PATH} to .gitignore.") if n.get("ignored") else ""
        if n.get("duplicate"):
            return f"{n['kind'].capitalize()} {n['id']} already records exactly this in {N.NOTES_PATH}; nothing added.{warn}"
        cc.log_event(root, {"mode": "note", "session": cc.SESSION, "commit": "", "prompt":
                            f"recorded {n['kind']} {n['id']}: {n.get('title', '')}"[:200], "bypass": False, "ms":
                            int((time.time() - t0) * 1000)})
        return (f"Recorded {n['kind']} {n['id']} in {N.NOTES_PATH}: \"{n.get('title', '')}\""
                + (f", replacing {', '.join(reps)}" if reps else "") + ". It is in the working tree, not committed; "
                "it goes into the next project_context pack for a related request." + warn)
    if name == "project_context":
        req = (args.get("request") or "").strip()
        if not req:
            raise ValueError("request is required")
        g, sha, built = graph()
        text, ids, _ = cc.make_pack(root, g, sha, req, "mcp", args.get("diff") or "", args.get("budget"))
        cc.log_event(root, {"mode": "mcp", "session": cc.SESSION, "commit": sha[:7], "prompt": req[:200],
                            "type": K.request_type(req, args.get("diff") or ""), "bypass": False, "chars": len(text),
                            "pieces": ids, "graph_built": built, "ms": int((time.time() - t0) * 1000)})
        return text
    raise ValueError(f"unknown tool {name}")


def notes_summary(root):
    return N.summary(root)


def _name():
    try:
        return cc.project_name(cc.repo_root(REPO))
    except Exception:
        return "this"


def _safe(f):
    try:
        f()
    except Exception as e:
        print(f"cognify: {e}", file=sys.stderr)


INSTRUCTIONS = ("Cognify knows {name}'s past decisions, conventions and code layout. Use project_context before "
                "planning changes or reviews in this project. When the user agrees to record a decision or a note "
                "about the project, save it with record_note.")
DOCTOR = "cognify-doctor"  # the client name `cognify doctor` uses for its handshake, which is not a session


PROBE_ENV = "COGNIFY_PROBE"  # set by Cognify's own `claude mcp` calls, whose health checks start the server too


def _log_session(client):
    if client == DOCTOR or os.environ.get(PROBE_ENV):
        return  # a setup check, not a Claude Code session
    _safe(lambda: cc.log_event(cc.repo_root(REPO), {"mode": "session", "session": cc.SESSION, "bypass": True,
                                                     "prompt": f"{client or 'a client'} started the MCP server"}))


def build_server():
    """The MCP server on the official MCP Python SDK. The tools and their work are the same functions as before
    (tools(), call_tool()); the SDK handles the protocol. Blocking work runs in a worker thread."""
    import anyio
    import mcp.types as types
    from mcp.server.lowlevel import Server

    seen = {"session": False}

    def client_name(ctx):
        try:
            info = getattr(ctx.session.client_params, "client_info", None)
            return (getattr(info, "name", "") or "") if info else ""
        except Exception:
            return ""

    def first_contact(ctx):
        if not seen["session"]:
            seen["session"] = True
            _log_session(client_name(ctx))

    async def list_tools(ctx, params):
        first_contact(ctx)
        return types.ListToolsResult(tools=[types.Tool(name=t["name"], description=t["description"],
                                                       inputSchema=t["inputSchema"]) for t in tools(_name())])

    async def call(ctx, params):
        first_contact(ctx)
        try:
            text = await anyio.to_thread.run_sync(call_tool, params.name, dict(params.arguments or {}))
            return types.CallToolResult(content=[types.TextContent(type="text", text=text)], isError=False)
        except Exception as e:
            return types.CallToolResult(content=[types.TextContent(type="text", text=f"Cognify: {e}")], isError=True)

    return Server("cognify", version=__version__, instructions=INSTRUCTIONS.format(name=_name()),
                  on_list_tools=list_tools, on_call_tool=call)


async def serve():
    from mcp.server.stdio import stdio_server
    server = build_server()
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


def main(repo=None):
    global REPO
    REPO = repo or (sys.argv[sys.argv.index("--repo") + 1] if "--repo" in sys.argv else os.getcwd())
    try:
        import anyio  # noqa: F401  (comes with the SDK)
        import mcp  # noqa: F401
    except ImportError:
        sys.exit("cognify: the MCP server needs the mcp package (pip install -e . in Cognify's folder, or "
                 "reinstall Cognify), which needs Python 3.10 or later")
    threading.Thread(target=lambda: _safe(graph), daemon=True).start()  # warm the graph while Claude starts
    threading.Thread(target=watch_commits, daemon=True).start()
    import anyio
    anyio.run(serve)


if __name__ == "__main__":
    main()
