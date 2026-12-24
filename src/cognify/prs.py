"""Pull request descriptions and review threads, read with the signed-in gh CLI and cached outside the repo."""
import json, re, subprocess, time

from .files import atomic_write


def github_repo(repo):
    """owner/name from the origin remote, or None."""
    url = subprocess.run(["git", "-C", repo, "remote", "get-url", "origin"], capture_output=True, text=True).stdout
    m = re.search(r"github\.com[:/]([^/]+/[^/.\s]+)", url)
    return m.group(1) if m else None


def fetch_prs(repo, dest):
    """Save every PR's title, body and review comments to `dest` (JSON). Returns the number of PRs, or None."""
    full = github_repo(repo)
    if not full:
        print("can't read the GitHub owner/repo from the origin remote; skipping PR text")
        return None

    def get(url):
        # each call is bounded, and a failed call (a rate limit, a dropped connection) is tried twice more
        for attempt in range(3):
            try:
                return json.loads(subprocess.run(["gh", "api", url], capture_output=True, text=True, check=True,
                                                 timeout=60).stdout)
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                if attempt == 2:
                    raise
                time.sleep(5 * (attempt + 1))

    def api(path):
        items, page = [], 1
        while True:
            sep = "&" if "?" in path else "?"
            r = get(f"{path}{sep}per_page=100&page={page}")
            items += r
            if len(r) < 100:
                return items
            page += 1

    prs = []
    for p in api(f"repos/{full}/pulls?state=all"):
        cms = api(f"repos/{full}/pulls/{p['number']}/comments")
        prs.append({"number": p["number"], "title": p["title"], "body": p.get("body") or "",
                    "created_at": p["created_at"], "merged_at": p.get("merged_at"), "head": p["head"]["ref"],
                    "comments": [{"id": c["id"], "in_reply_to": c.get("in_reply_to_id"), "path": c.get("path"),
                                  "body": c["body"], "created_at": c["created_at"]} for c in cms]})
    atomic_write(dest, json.dumps(prs, indent=1))  # all or nothing: a half set of PRs would silently change packs
    print(f"saved {len(prs)} pull requests, {sum(len(p['comments']) for p in prs)} review comments to {dest}")
    return len(prs)
