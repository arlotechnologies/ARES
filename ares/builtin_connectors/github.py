"""GitHub: browse without an account; with a personal access token, read notifications and your
repositories and open issues on your real account."""
from __future__ import annotations

import re
import urllib.parse
import webbrowser

from ._web import call

CONNECTOR = {
    "name": "github",
    "title": "GitHub",
    "description": "Your notifications and repositories, and new issues, on your own GitHub account.",
    "note": "Searching and opening pages works without an account. Add a token for your own account.",
    "fields": [{"name": "token", "label": "personal access token", "secret": True,
                "help": "https://github.com/settings/personal-access-tokens/new",
                "placeholder": "github_pat_… (read notifications, repos, and issues: write)"}],
}
API = "https://api.github.com"
_REPO = re.compile(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")


def check(api) -> str:
    me = call("GET", API + "/user", api.need("token"), service="GitHub")
    return f"Connected as @{me.get('login', '?')}"


def register(api) -> None:
    def open_repo(args, ctx):
        repo = args["repo"].strip().strip("/")
        webbrowser.open(f"https://github.com/{repo}")
        return api.ok(f"Opened GitHub repo '{repo}'.")

    def search(args, ctx):
        query = args["query"].strip()
        encoded = urllib.parse.quote(query)
        webbrowser.open(f"https://github.com/search?q={encoded}&type=repositories")
        return api.ok(f"Searching GitHub for '{query}'.")

    def trending(args, ctx):
        lang = args.get("language", "").strip().lower()
        url = f"https://github.com/trending/{lang}" if lang else "https://github.com/trending"
        webbrowser.open(url)
        return api.ok(f"Opened GitHub trending{' for ' + lang if lang else ''}.")

    api.tool(
        name="github_repo",
        description="Open a GitHub repository by owner/name (e.g. torvalds/linux or facebook/react)",
        risk="read_only",
        permission="browser",
        run=open_repo,
        preview=lambda a: f"Open GitHub repository {a.get('repo')}?",
        params={"repo": {"type": "string", "maxLength": 100}},
        required=("repo",),
        examples=("open github repo torvalds/linux", "go to facebook/react on github"),
    )

    api.tool(
        name="github_search",
        description="Search for open source repositories, topics, or code on GitHub",
        risk="read_only",
        permission="browser",
        run=search,
        preview=lambda a: f"Search GitHub for '{a.get('query')}'?",
        params={"query": {"type": "string", "maxLength": 120}},
        required=("query",),
        examples=("search github for rust web frameworks", "find llm agents on github"),
    )

    api.tool(
        name="github_trending",
        description="View trending repositories on GitHub, optionally filtered by language",
        risk="read_only",
        permission="browser",
        run=trending,
        preview=lambda a: f"Check trending {a.get('language', '')} projects on GitHub?",
        params={"language": {"type": "string", "maxLength": 30}},
        required=(),
        examples=("show github trending", "check trending python repos on github"),
    )

    # ------------------------------------------------------------ your own account (token)
    def notifications(args, ctx):
        items = call("GET", API + "/notifications?per_page=20", api.need("token"), service="GitHub")
        if not items:
            return api.ok("No unread GitHub notifications.", data=[])
        top = "; ".join(f"{n['repository']['full_name']}: {n['subject']['title']}" for n in items[:5])
        return api.ok(f"{len(items)} unread GitHub notification{'s' if len(items) != 1 else ''}. {top}"[:900], data=items[:20])

    def my_repos(args, ctx):
        repos = call("GET", API + "/user/repos?sort=updated&per_page=8", api.need("token"), service="GitHub")
        names = [r["full_name"] + (" (private)" if r.get("private") else "") for r in repos]
        return api.ok("Your most recently updated repositories: " + ", ".join(names) if names else "You have no repositories.",
                      data=names)

    def new_issue(args, ctx):
        repo = args["repo"].strip().strip("/")
        if not _REPO.match(repo):
            raise api.fail("Say the repository as owner/name, for example octocat/hello-world.")
        issue = call("POST", f"{API}/repos/{repo}/issues", api.need("token"),
                     {"title": args["title"], "body": args.get("body", "")}, service="GitHub")
        return api.ok(f"Opened issue #{issue.get('number')} in {repo}.", data={"url": issue.get("html_url")})

    api.tool(name="github_notifications", description="Read my unread GitHub notifications", risk="read_only",
             permission="browser", run=notifications, preview=lambda a: "Read your GitHub notifications?",
             examples=("any github notifications", "check my github"))
    api.tool(name="github_my_repos", description="List my most recently updated GitHub repositories", risk="read_only",
             permission="browser", run=my_repos, preview=lambda a: "List your repositories?",
             examples=("list my github repos",))
    api.tool(name="github_issue_create", description="Open a new issue in one of my GitHub repositories (owner/name)",
             risk="destructive", permission="browser", run=new_issue,
             preview=lambda a: f"Open an issue in {a.get('repo')} titled \"{a.get('title', '')[:80]}\" on your GitHub account?",
             params={"repo": {"type": "string", "maxLength": 200}, "title": {"type": "string", "maxLength": 200},
                     "body": {"type": "string", "maxLength": 4000}},
             required=("repo", "title"), examples=("open an issue in me/ares titled login button broken",))

