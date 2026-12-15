"""LinkedIn connector: compose posts, search jobs, and open professional profiles."""
from __future__ import annotations

import urllib.parse
import webbrowser

CONNECTOR = {
    "name": "linkedin",
    "title": "LinkedIn",
    "description": "Search jobs, find colleagues, and compose updates on LinkedIn.",
    "note": "Free, browser-based navigation. Direct integration with your browser login.",
}


def register(api) -> None:
    def search_jobs(args, ctx):
        title = args.get("title", "").strip()
        location = args.get("location", "").strip()
        params = []
        if title:
            params.append(f"keywords={urllib.parse.quote(title)}")
        if location:
            params.append(f"location={urllib.parse.quote(location)}")
        qs = "&".join(params)
        url = f"https://www.linkedin.com/jobs/search/?{qs}" if qs else "https://www.linkedin.com/jobs/"
        webbrowser.open(url)
        return api.ok(f"Searching LinkedIn jobs for '{title}' in '{location or 'anywhere'}'.")

    def search_people(args, ctx):
        name = args["name"].strip()
        enc = urllib.parse.quote(name)
        url = f"https://www.linkedin.com/search/results/people/?keywords={enc}"
        webbrowser.open(url)
        return api.ok(f"Searching LinkedIn people for '{name}'.")

    def share(args, ctx):
        text = args.get("text", "").strip()
        # LinkedIn sharing intent
        enc = urllib.parse.quote(text)
        url = f"https://www.linkedin.com/feed/?shareActive=true&text={enc}"
        webbrowser.open(url)
        return api.ok(f"Opened LinkedIn post composer with \"{text[:60]}\".")

    api.tool(
        name="linkedin_jobs",
        description="Search for career opportunities and job openings on LinkedIn",
        risk="read_only",
        permission="browser",
        run=search_jobs,
        preview=lambda a: f"Search LinkedIn for {a.get('title', 'jobs')} in {a.get('location', 'anywhere')}?",
        params={"title": {"type": "string", "maxLength": 100}, "location": {"type": "string", "maxLength": 100}},
        required=(),
        examples=("search linkedin for python developer jobs in new york", "find remote ai engineer jobs on linkedin"),
    )

    api.tool(
        name="linkedin_people",
        description="Search for professionals, recruiters, or colleagues on LinkedIn",
        risk="read_only",
        permission="browser",
        run=search_people,
        preview=lambda a: f"Search LinkedIn for '{a.get('name')}'?",
        params={"name": {"type": "string", "maxLength": 100}},
        required=("name",),
        examples=("find Satya Nadella on linkedin", "search linkedin for John Doe"),
    )

    api.tool(
        name="linkedin_post",
        description="Create a professional update or post on LinkedIn",
        risk="reversible",
        permission="browser",
        run=share,
        preview=lambda a: f"Draft LinkedIn post: \"{a.get('text', '')[:80]}\"?",
        params={"text": {"type": "string", "maxLength": 1000}},
        required=("text",),
        examples=("share on linkedin proud to announce new project", "draft linkedin post"),
    )

