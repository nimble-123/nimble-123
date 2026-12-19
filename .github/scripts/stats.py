"""Draws stats-light.svg and stats-dark.svg for the profile README.

GITHUB_TOKEN reads the public contribution calendar, whose total includes private
and work contributions. METRICS_TOKEN reads commits, pull requests, issues and
languages, including private repositories. No repository names are written.
"""
import json
import os
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone

LOGIN = "nimble-123"
FONT = "-apple-system,BlinkMacSystemFont,Segoe UI,Helvetica,Arial,sans-serif"
THEMES = {  # text, muted text, bars, border
    "light": ("#1f2328", "#59636e", "#0969da", "#d1d9e0"),
    "dark": ("#f0f6fc", "#9198a1", "#4493f8", "#3d444d"),
}
OTHER = "#8b949e"


def call(token, path, body=None):
    request = urllib.request.Request(
        f"https://api.github.com/{path}", body, {"Authorization": f"bearer {os.environ[token]}"}
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def query(token, text, **variables):
    body = json.dumps({"query": text, "variables": {"login": LOGIN, **variables}}).encode()
    result = call(token, "graphql", body)
    if result.get("errors"):
        raise SystemExit(f"GitHub API: {[e['message'] for e in result['errors']]}")
    return result["data"]["user"]


def search(kind, terms):
    result = call("METRICS_TOKEN", f"search/{kind}?per_page=1&q=author:{LOGIN}+{terms}")
    if result["incomplete_results"]:
        raise SystemExit(f"GitHub search: incomplete results for {terms}")
    return result["total_count"]


def fetch():
    since = (datetime.now(timezone.utc) - timedelta(days=365)).isoformat()
    calendar = query("GITHUB_TOKEN", """query($login: String!) { user(login: $login) {
        contributionsCollection { contributionCalendar { totalContributions
          weeks { contributionDays { contributionCount } } } } } }""")
    calendar = calendar["contributionsCollection"]["contributionCalendar"]
    own = [
        (search("commits", f"author-date:>={since[:10]}"), "commits"),
        (search("issues", f"type:pr+created:>={since[:10]}"), "pull requests"),
        (search("issues", f"type:issue+created:>={since[:10]}"), "issues"),
    ]
    repos, cursor = [], None
    while True:
        page = query("METRICS_TOKEN", """query($login: String!, $cursor: String) { user(login: $login) {
            repositories(first: 100, after: $cursor, ownerAffiliations: OWNER, isFork: false) {
              pageInfo { hasNextPage endCursor }
              nodes { isPrivate pushedAt languages(first: 20, orderBy: {field: SIZE, direction: DESC}) {
                edges { size node { name color } } } } } } }""", cursor=cursor)["repositories"]
        repos += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            return calendar, own, repos, since
        cursor = page["pageInfo"]["endCursor"]


def layout(calendar, own, repos, since):
    weeks = [[d["contributionCount"] for d in w["contributionDays"]] for w in calendar["weeks"]]
    longest = streak = 0
    for count in sum(weeks, []):
        streak = streak + 1 if count else 0
        longest = max(longest, streak)
    sizes, colors = Counter(), {}
    for repo in repos:
        if (repo["pushedAt"] or "") >= since:
            for edge in repo["languages"]["edges"]:
                sizes[edge["node"]["name"]] += edge["size"]
                colors[edge["node"]["name"]] = edge["node"]["color"] or OTHER
    total = sum(sizes.values())
    top = sizes.most_common(5)
    languages = [(name, size / total, colors[name]) for name, size in top]
    languages.append(("Other", 1 - sum(share for _, share, _ in languages), OTHER))
    private = sum(repo["isPrivate"] for repo in repos)
    return {
        "all": [
            (calendar["totalContributions"], "contributions"),
            (sum(1 for count in sum(weeks, []) if count), "active days"),
            (longest, "longest streak (days)"),
        ],
        "weeks": [sum(week) for week in weeks],
        "own": [
            *own,
            (len(repos) - private, "public repositories"),
            (private, "private repositories"),
        ],
        "languages": languages,
    }


def draw(stats, theme):
    text, muted, bar, border = THEMES[theme]
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="800" height="352" viewBox="0 0 800 352" font-family="{FONT}">',
        f'<rect x=".5" y=".5" width="799" height="351" rx="6" fill="none" stroke="{border}"/>',
    ]

    def label(x, y, value, size=12, fill=muted, extra=""):
        out.append(f'<text x="{x:.1f}" y="{y}" font-size="{size}" fill="{fill}"{extra}>{value}</text>')

    def numbers(row, y, step):
        for i, (value, name) in enumerate(row):
            label(24 + i * step, y, f"{value:,}", 26, text, ' font-weight="600"')
            label(24 + i * step, y + 20, name, 13)

    label(24, 32, "Last 12 months, including private and work", 13, text, ' font-weight="600"')
    numbers(stats["all"], 68, 190)
    peak, width = max(stats["weeks"]) or 1, 752 / len(stats["weeks"])
    for i, count in enumerate(stats["weeks"]):
        height = max(2, 60 * count / peak)
        out.append(f'<rect x="{24 + i * width:.1f}" y="{166 - height:.1f}" width="{width - 3:.1f}" height="{height:.1f}" rx="1.5" fill="{bar}"/>')
    label(24, 184, "Contributions per week")
    out.append(f'<line x1="24" x2="776" y1="202" y2="202" stroke="{border}"/>')
    label(24, 228, "Personal and open source", 13, text, ' font-weight="600"')
    numbers(stats["own"], 264, 152)
    out.append('<clipPath id="bar"><rect x="24" y="304" width="752" height="8" rx="4"/></clipPath><g clip-path="url(#bar)">')
    x = 24
    for _, share, color in stats["languages"]:
        out.append(f'<rect x="{x:.1f}" y="304" width="{752 * share:.1f}" height="8" fill="{color}"/>')
        x += 752 * share
    out.append("</g>")
    for i, (name, share, color) in enumerate(stats["languages"]):
        out.append(f'<circle cx="{29 + i * 126}" cy="332" r="5" fill="{color}"/>')
        label(40 + i * 126, 336, f'{name} <tspan fill="{muted}">{share:.0%}</tspan>', 12, text)
    return "\n".join(out + ["</svg>", ""])


stats = layout(*fetch())
for theme in THEMES:
    with open(f"stats-{theme}.svg", "w") as file:
        file.write(draw(stats, theme))
print(stats["all"], stats["own"])
