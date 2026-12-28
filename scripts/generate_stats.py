"""Draw the profile's stats cards (light and dark) from public GitHub data.

Run by .github/workflows/profile-stats.yml. Needs only Python 3 and GITHUB_TOKEN.
"""
import json
import math
import os
import urllib.request
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from html import escape
from pathlib import Path

USER = os.environ.get("PROFILE_USER", "josephamuasi001")
OUT = Path(__file__).resolve().parent.parent / "stats"
MAX_LANGUAGES = 11  # smaller ones are grouped as "Other"
FONT = "Segoe UI,Helvetica,Arial,sans-serif"
THEMES = {
    "light": dict(bg="#f6fbfd", line="#cfdde6", text="#12283a", muted="#526779", a="#0b659e", b="#12805a"),
    "dark": dict(bg="#0d1b28", line="#2a4052", text="#e6f0f6", muted="#a3b8c7", a="#5bb8f0", b="#3ECF8E"),
}

PROFILE = """query($login:String!,$after:String){user(login:$login){
  followers{totalCount} pullRequests{totalCount} issues{totalCount}
  contributionsCollection{contributionYears totalCommitContributions totalRepositoriesWithContributedCommits}
  repositories(first:100,after:$after,ownerAffiliations:OWNER,isFork:false,privacy:PUBLIC){
    pageInfo{hasNextPage endCursor}
    nodes{stargazerCount languages(first:100){edges{size node{name color}}}}}}}"""


def graphql(query, **variables):
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "User-Agent": "profile-stats"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        result = json.load(response)
    if result.get("errors"):
        raise RuntimeError(result["errors"])
    return result["data"]["user"]


def collect():
    user = graphql(PROFILE, login=USER, after=None)
    repos, page = user["repositories"]["nodes"], user["repositories"]["pageInfo"]
    while page["hasNextPage"]:
        more = graphql(PROFILE, login=USER, after=page["endCursor"])["repositories"]
        repos, page = repos + more["nodes"], more["pageInfo"]

    sizes, colors = Counter(), {}
    for repo in repos:
        for edge in repo["languages"]["edges"]:
            sizes[edge["node"]["name"]] += edge["size"]
            colors[edge["node"]["name"]] = edge["node"]["color"] or "#8a9ba8"

    years = " ".join(
        f'y{y}:contributionsCollection(from:"{y}-01-01T00:00:00Z",to:"{y}-12-31T23:59:59Z")'
        "{contributionCalendar{weeks{contributionDays{date contributionCount}}}}"
        for y in user["contributionsCollection"]["contributionYears"])
    calendars = graphql("query($login:String!){user(login:$login){%s}}" % years, login=USER) if years else {}
    days = {d["date"]: d["contributionCount"] for c in calendars.values()
            for w in c["contributionCalendar"]["weeks"] for d in w["contributionDays"]}

    recent = user["contributionsCollection"]
    return dict(
        stars=sum(r["stargazerCount"] for r in repos),
        commits=recent["totalCommitContributions"],
        worked_on=recent["totalRepositoriesWithContributedCommits"],
        prs=user["pullRequests"]["totalCount"], issues=user["issues"]["totalCount"],
        followers=user["followers"]["totalCount"],
        sizes=sizes, colors=colors, days=days)


def streaks(days, today):
    """Return total, first active day, and (length, start, end) for the current and longest streak."""
    active = sorted(date.fromisoformat(d) for d, n in days.items() if n and date.fromisoformat(d) <= today)
    runs = []
    for day in active:
        if runs and day - runs[-1][1] == timedelta(days=1):
            runs[-1][1] = day
        else:
            runs.append([day, day])
    runs = [((end - start).days + 1, start, end) for start, end in runs]
    none = (0, None, None)
    # A streak still counts if today has no contribution yet.
    current = runs[-1] if runs and today - runs[-1][2] <= timedelta(days=1) else none
    longest = max(runs, key=lambda r: r[0], default=none)
    return sum(days[d.isoformat()] for d in active), active[0] if active else None, current, longest


def text(x, y, value, size, fill, anchor="start", weight=400):
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(str(value))}</text>')


def card(height, label, body, t):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="400" height="{height}" viewBox="0 0 400 {height}" '
            f'role="img" aria-label="{escape(label)}"><rect x="1" y="1" width="398" height="{height - 2}" rx="12" '
            f'fill="{t["bg"]}" stroke="{t["line"]}"/><g font-family="{FONT}">{"".join(body)}</g></svg>')


def ring(cx, cy, r, width, color, share=1.0, offset=0.0):
    c = 2 * math.pi * r
    return (f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{color}" stroke-width="{width}" '
            f'stroke-dasharray="{c * share:.2f} {c:.2f}" stroke-dashoffset="{-c * offset:.2f}" '
            f'transform="rotate(-90 {cx} {cy})"/>')


def rank(d):
    """A simple home-made activity score out of 100. It is not an official GitHub grade."""
    goals = [(d["commits"], 1000, 40), (d["prs"], 50, 20), (d["stars"], 100, 15),
             (d["followers"], 100, 15), (d["issues"], 25, 10)]
    score = sum(weight * min(value / goal, 1) for value, goal, weight in goals)
    return score, next(g for floor, g in
                       [(90, "S"), (75, "A+"), (60, "A"), (45, "B+"), (30, "B"), (15, "C+"), (0, "C")] if score >= floor)


def overview(d, t):
    rows = [("Total stars", d["stars"]), ("Commits (last year)", d["commits"]), ("Pull requests", d["prs"]),
            ("Issues", d["issues"]), ("Repos worked on (year)", d["worked_on"])]
    score, grade = rank(d)
    body = [text(20, 36, "GitHub overview", 20, t["a"], weight=700)]
    for i, (label, value) in enumerate(rows):
        body += [text(20, 72 + i * 28, label, 15, t["muted"]),
                 text(250, 72 + i * 28, f"{value:,}", 16, t["text"], "end", 700)]
    body += [ring(328, 118, 42, 8, t["line"]), ring(328, 118, 42, 8, t["b"], score / 100),
             text(328, 127, grade, 26, t["text"], "middle", 700),
             text(328, 186, "Activity rank", 13, t["muted"], "middle"),
             text(20, 214, "Public data. The rank is a custom score.", 12, t["muted"])]
    return card(230, "GitHub overview", body, t)


def streak(d, t, today):
    total, first, current, longest = streaks(d["days"], today)
    short = lambda x: f"{x:%b} {x.day}"

    def span(run):
        if not run[0]:
            return "None yet"
        return short(run[1]) if run[0] == 1 else f"{short(run[1])} - {short(run[2])}"

    body = [f'<path d="M134 28V142M266 28V142" stroke="{t["line"]}"/>', ring(200, 62, 34, 6, t["b"])]
    for x, value, label, note, size in [
            (67, total, "Contributions", f"Since {first:%b %Y}" if first else "None yet", 28),
            (200, current[0], "Current streak", span(current), 26),
            (333, longest[0], "Longest streak", span(longest), 28)]:
        body += [text(x, 71, f"{value:,}", size, t["text"], "middle", 700),
                 text(x, 120, label, 14, t["a"], "middle", 600), text(x, 142, note, 12, t["muted"], "middle")]
    return card(170, "Contribution streak", body, t)


def languages(d, t):
    total = sum(d["sizes"].values())
    rows = [(n, s, d["colors"][n]) for n, s in d["sizes"].most_common()]
    if len(rows) > MAX_LANGUAGES + 1:
        rows = rows[:MAX_LANGUAGES] + [("Other", sum(s for _, s, _ in rows[MAX_LANGUAGES:]), "#8a9ba8")]
    body = [text(20, 36, "Languages", 20, t["a"], weight=700), ring(312, 150, 52, 22, t["line"])]
    offset = 0.0
    for i, (name, size, color) in enumerate(rows):
        y, share = 72 + i * 27, size / total
        body += [ring(312, 150, 52, 22, color, share, offset),
                 f'<rect x="20" y="{y - 11}" width="11" height="11" rx="3" fill="{color}" stroke="{t["line"]}"/>',
                 text(40, y, name, 14, t["text"]), text(218, y, f"{share:.1%}", 14, t["muted"], "end")]
        offset += share
    body += [text(312, 154, len(d["sizes"]), 24, t["text"], "middle", 700),
             text(312, 170, "languages", 11, t["muted"], "middle"),
             text(20, 394, "Share of code bytes in public repos, forks excluded.", 12, t["muted"])]
    return card(410, "Language distribution", body, t)


def main():
    data, today = collect(), datetime.now(timezone.utc).date()
    OUT.mkdir(exist_ok=True)
    for name, theme in THEMES.items():
        (OUT / f"overview-{name}.svg").write_text(overview(data, theme), encoding="utf-8")
        (OUT / f"streak-{name}.svg").write_text(streak(data, theme, today), encoding="utf-8")
        (OUT / f"languages-{name}.svg").write_text(languages(data, theme), encoding="utf-8")


if __name__ == "__main__":
    main()
