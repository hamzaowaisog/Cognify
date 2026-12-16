"""Thin, stdlib-only model clients. Raw HTTP on purpose: this throwaway study has to
call several vendors through one interface without installing anything.

Model config (one entry in models.json):
  {"name": "...", "type": "anthropic" | "openai_compat" | "gemini" | "mock",
   "model": "<provider model id>",
   "api_key_env": "ENV_VAR_WITH_KEY",          # never put keys in the file
   "base_url": "...",                          # openai_compat only (also Ollama / llama.cpp servers)
   "params": {...},                            # merged into the request body
   "price_in_per_mtok": 0.0, "price_out_per_mtok": 0.0}   # USD; null if unknown
"""
import json, os, subprocess, tempfile, time, urllib.error, urllib.request


class ProviderError(Exception):
    pass


def _post(url, headers, body, timeout=300, attempts=4):
    data = json.dumps(body).encode()
    last = None
    for i in range(attempts):
        req = urllib.request.Request(url, data=data, headers={"content-type": "application/json", **headers})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:500]
            last = ProviderError(f"HTTP {e.code}: {msg}")
            if e.code not in (408, 429, 500, 502, 503, 504, 529):
                raise last
        except (urllib.error.URLError, TimeoutError) as e:
            last = ProviderError(f"network: {e}")
        time.sleep(2 ** i * 2)
    raise last


def _key(cfg):
    env = cfg.get("api_key_env")
    if not env:
        return None
    v = os.environ.get(env)
    if not v:
        raise ProviderError(f"environment variable {env} is not set for model '{cfg['name']}'")
    return v


def call(cfg, system, user, max_tokens=4000, role="target"):
    """Returns dict(text, in_tokens, out_tokens, latency_s, stop)."""
    t0 = time.perf_counter()
    typ = cfg["type"]
    if typ == "anthropic":
        body = {"model": cfg["model"], "max_tokens": cfg.get("max_tokens", max_tokens), "system": system,
                "messages": [{"role": "user", "content": user}], **cfg.get("params", {})}
        base = cfg.get("base_url", "https://api.anthropic.com")  # deliberately not read from the environment
        r = _post(f"{base}/v1/messages", {"x-api-key": _key(cfg), "anthropic-version": "2023-06-01"}, body)
        if r.get("stop_reason") == "refusal":
            raise ProviderError(f"refusal: {r.get('stop_details')}")
        text = "".join(b.get("text", "") for b in r.get("content", []) if b.get("type") == "text")
        u = r.get("usage", {})
        out = dict(text=text, in_tokens=u.get("input_tokens", 0), out_tokens=u.get("output_tokens", 0), stop=r.get("stop_reason"))
    elif typ == "openai_compat":
        body = {"model": cfg["model"], "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                **cfg.get("params", {})}
        key = _key(cfg)
        r = _post(cfg["base_url"].rstrip("/") + "/chat/completions", {"authorization": f"Bearer {key}"} if key else {}, body)
        ch = r["choices"][0]
        u = r.get("usage") or {}
        out = dict(text=ch["message"].get("content") or "", in_tokens=u.get("prompt_tokens", 0),
                   out_tokens=u.get("completion_tokens", 0), stop=ch.get("finish_reason"))
    elif typ == "gemini":
        body = {"systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": user}]}], **cfg.get("params", {})}
        base = cfg.get("base_url", "https://generativelanguage.googleapis.com/v1beta")
        r = _post(f"{base}/models/{cfg['model']}:generateContent", {"x-goog-api-key": _key(cfg)}, body)
        cand = (r.get("candidates") or [{}])[0]
        text = "".join(p.get("text", "") for p in cand.get("content", {}).get("parts", []) if not p.get("thought"))
        u = r.get("usageMetadata", {})
        out = dict(text=text, in_tokens=u.get("promptTokenCount", 0),
                   out_tokens=u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0), stop=cand.get("finishReason"))
    elif typ == "cli":
        out = _cli(cfg, system, user)
    elif typ == "mock":
        out = _mock(role, user)
    else:
        raise ProviderError(f"unknown provider type {typ}")
    out["latency_s"] = time.perf_counter() - t0
    return out


def cost_usd(cfg, in_tokens, out_tokens, reported=None):
    """Priced from models.json. A CLI on a subscription has no per-token price; if the
    CLI reports an API-equivalent cost (Claude Code does), that is used instead."""
    pi, po = cfg.get("price_in_per_mtok"), cfg.get("price_out_per_mtok")
    if pi is None or po is None:
        return reported
    return (in_tokens * pi + out_tokens * po) / 1e6


def _mock(role, user):
    """Plumbing self-test only. Produces obviously fake output; never valid results."""
    if role == "enricher":
        text = json.dumps({"requirements": [{"text": "MOCK requirement", "source": "assumed"}],
                           "relevant_chunks": [], "conflicts": []})
    elif role == "judge":
        text = json.dumps({"labels": []})
    else:
        text = "MOCK OUTPUT"
    n = len(user) // 4
    return dict(text=text, in_tokens=n, out_tokens=len(text) // 4, stop="mock")


# ---------------------------------------------------------------- CLI tools (subscription usage)

def _cli(cfg, system, user):
    """Run a coding CLI (Claude Code, Codex, Gemini CLI...) as a one-shot child process,
    signed in with the user's own subscription, instead of calling an API with a key.

    cfg["cmd"] is an argv template. Placeholders: {system}, {prompt}, {model}, {outfile}.
    If {prompt} is absent the prompt goes on stdin. If {system} is absent the system text
    is put in front of the prompt. Each call runs in a fresh empty folder so the CLI has
    no project files to read and nothing to change.
    cfg["parse"]: "claude_json" | "codex" | "gemini_json" | "text".
    """
    tmpl = cfg["cmd"]
    has_sys = any("{system}" in a for a in tmpl)
    prompt = user if has_sys else f"{system}\n\n{user}"
    with tempfile.TemporaryDirectory(prefix="cognify-cli-") as d:
        outfile = os.path.join(d, "last_message.txt")
        argv = [a.replace("{system}", system).replace("{prompt}", prompt)
                 .replace("{model}", cfg.get("model", "")).replace("{outfile}", outfile) for a in tmpl]
        stdin = None if any("{prompt}" in a for a in tmpl) else prompt
        try:
            p = subprocess.run(argv, input=stdin, capture_output=True, text=True, cwd=d,
                               timeout=cfg.get("timeout", 900))
        except FileNotFoundError:
            raise ProviderError(f"command not found: {argv[0]} (is it installed and on PATH?)")
        except subprocess.TimeoutExpired:
            raise ProviderError("CLI timed out")
        if p.returncode != 0:
            msg = p.stderr or p.stdout
            try:  # claude -p puts the real error in the JSON "result" field
                msg = json.loads(p.stdout).get("result") or msg
            except (ValueError, AttributeError):
                pass
            raise ProviderError(f"{argv[0]} exited {p.returncode}: {msg[-400:]}")
        file_text = open(outfile, encoding="utf-8").read() if os.path.exists(outfile) else None
    return _parse_cli(cfg.get("parse", "text"), p.stdout, file_text)


def _num(d, *keys):
    return sum(int(d.get(k) or 0) for k in keys)


def _parse_cli(kind, stdout, file_text):
    text, tin, tout, reported, served = stdout.strip(), 0, 0, None, None
    if kind == "claude_json":
        d = json.loads(stdout)
        if d.get("is_error"):
            raise ProviderError(f"claude reported an error: {str(d.get('result'))[:300]}")
        text = d.get("result") or ""
        u = d.get("usage") or {}
        tin = _num(u, "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
        tout = _num(u, "output_tokens")
        reported = d.get("total_cost_usd")
        served = ",".join((d.get("modelUsage") or {}).keys()) or None
    elif kind == "codex":
        last = None
        for line in stdout.splitlines():
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            item = ev.get("item") or ev.get("msg") or {}
            if isinstance(item, dict) and item.get("type") in ("agent_message", "assistant_message"):
                last = item.get("text") or item.get("message") or last
            u = ev.get("usage") or (item.get("usage") if isinstance(item, dict) else None)
            if isinstance(u, dict):
                tin = max(tin, _num(u, "input_tokens"))
                tout = max(tout, _num(u, "output_tokens"))
        text = file_text if file_text is not None else (last or stdout.strip())
    elif kind == "gemini_json":
        d = json.loads(stdout)
        text = d.get("response") or ""
        served = ",".join(((d.get("stats") or {}).get("models") or {}).keys()) or None
        for m in ((d.get("stats") or {}).get("models") or {}).values():
            t = m.get("tokens") or {}
            tin += _num(t, "prompt")
            tout += _num(t, "candidates", "thoughts")
    elif file_text is not None:
        text = file_text
    return dict(text=text, in_tokens=tin, out_tokens=tout, stop="cli", reported_cost_usd=reported,
                served_model=served)
