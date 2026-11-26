#!/usr/bin/env python3
"""Generate light/dark GitHub profile stats SVGs.

Zero third-party dependencies (Python 3 standard library only).
"""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import subprocess
import urllib.request
from collections import defaultdict
from pathlib import Path

USERNAME = "alanzeng423"

# Exclude notebook JSON payloads (which embed base64 outputs and skew byte counts)
EXCLUDED_LANGUAGES = {"Jupyter Notebook", "TeX", "Fluent"}

ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "assets"

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
          }
        }
      }
    }
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
      totalCount
      nodes {
        name
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node { name color }
          }
        }
      }
    }
    pullRequests(first: 1) { totalCount }
    issues(first: 1) { totalCount }
  }
}
"""

THEMES = {
    "light": {
        "bg": "#ffffff",
        "border": "#d0d7de",
        "divider": "#e5e9ef",
        "text": "#1f2328",
        "muted": "#59636e",
        "subtle": "#8c959f",
        "accent": "#1313ba",
        "bar_bg": "#eaeef2",
        "bar_fill": "#94a3b8",
        "bar_peak": "#1313ba",
        "metric_bg": "#f6f8fa",
    },
    "dark": {
        "bg": "#0d1117",
        "border": "#30363d",
        "divider": "#21262d",
        "text": "#e6edf3",
        "muted": "#8b949e",
        "subtle": "#6e7681",
        "accent": "#7aa2f7",
        "bar_bg": "#21262d",
        "bar_fill": "#484f58",
        "bar_peak": "#7aa2f7",
        "metric_bg": "#161b22",
    },
}

# Minimal 14x14 stroke icons (16x16 viewBox) for metric cards
METRIC_ICONS = {
    "PRs": (
        '<circle cx="4.5" cy="4" r="1.75"/>'
        '<circle cx="4.5" cy="12" r="1.75"/>'
        '<circle cx="11.5" cy="12" r="1.75"/>'
        '<path d="M4.5 5.75v4.5M11.5 10.25V6.5A2.5 2.5 0 0 0 9 4H7.5"/>'
    ),
    "Issues": (
        '<circle cx="8" cy="8" r="5.75"/>'
        '<circle cx="8" cy="8" r="1.25" fill="currentColor" stroke="none"/>'
    ),
    "Repos": (
        '<path d="M3.5 3.25A1.75 1.75 0 0 1 5.25 1.5h7.25v12.5H5.25a1.75 1.75 0 0 0-1.75 1.75V3.25z"/>'
        '<path d="M3.5 12.25A1.75 1.75 0 0 1 5.25 10.5h7.25"/>'
    ),
    "Streak": (
        '<path d="M8.5 1.75c.6 2.1-.6 3.5-1.5 4.4-.9.9-1.5 2-1.5 3.35a3.5 3.5 0 0 0 7 0c0-2.1-1.35-3.85-2.1-4.8-.15 1-.7 1.7-1.4 2.1.2-1.7-.05-3.6-.5-5.05z"/>'
    ),
}


def get_github_token() -> str:
    token = os.environ.get("PROFILE_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        return token.strip()
    try:
        out = subprocess.check_output(["gh", "auth", "token"], text=True).strip()
        if out:
            return out
    except Exception:
        pass
    raise RuntimeError("Missing GITHUB_TOKEN (or authenticated `gh` CLI).")


def fetch_github_stats(token: str) -> dict:
    payload = json.dumps(
        {"query": GRAPHQL_QUERY, "variables": {"login": USERNAME}}
    ).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": f"{USERNAME}-profile-updater",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "errors" in data:
        raise RuntimeError(f"GraphQL error: {data['errors']}")
    return data["data"]["user"]


def compute_activity(weeks: list[dict]) -> tuple[list[tuple[str, int]], int, int]:
    monthly: dict[str, int] = defaultdict(int)
    longest_streak = 0
    cur_streak = 0
    active_days = 0
    for week in weeks:
        for day in week.get("contributionDays", []):
            cnt = int(day["contributionCount"])
            ym = day["date"][:7]
            monthly[ym] += cnt
            if cnt > 0:
                active_days += 1
                cur_streak += 1
                if cur_streak > longest_streak:
                    longest_streak = cur_streak
            else:
                cur_streak = 0
    keys = sorted(monthly.keys())[-12:]
    series: list[tuple[str, int]] = []
    for ym in keys:
        y, m = map(int, ym.split("-"))
        label = dt.date(y, m, 1).strftime("%b")
        series.append((label, monthly[ym]))
    return series, longest_streak, active_days


def compute_languages(repo_nodes: list[dict]) -> list[tuple[str, str, float]]:
    totals: dict[str, int] = defaultdict(int)
    colors: dict[str, str] = {}
    for repo in repo_nodes:
        for edge in repo.get("languages", {}).get("edges", []):
            name = edge["node"]["name"]
            if name in EXCLUDED_LANGUAGES:
                continue
            totals[name] += int(edge["size"])
            colors[name] = edge["node"].get("color") or "#8b949e"

    grand_total = sum(totals.values())
    if grand_total == 0:
        return []

    ranked = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)
    top = ranked[:5]
    other_bytes = sum(sz for _, sz in ranked[5:])
    out: list[tuple[str, str, float]] = [
        (name, colors[name], sz / grand_total * 100.0) for name, sz in top
    ]
    if other_bytes > 0 and (other_bytes / grand_total * 100.0) >= 0.5:
        out.append(("Other", "#8b949e", other_bytes / grand_total * 100.0))
    return out


def render_stats_svg(
    theme_name: str,
    total_contributions: int,
    active_days: int,
    prs: int,
    issues: int,
    repos: int,
    longest_streak: int,
    monthly: list[tuple[str, int]],
    languages: list[tuple[str, str, float]],
    synced_date: str,
) -> str:
    t = THEMES[theme_name]
    esc = html.escape

    max_val = max((v for _, v in monthly), default=1) or 1
    bar_count = max(len(monthly), 1)
    chart_x = 28
    chart_w = 372
    gap = 6
    bar_w = (chart_w - gap * (bar_count - 1)) / bar_count
    chart_bottom = 160
    max_bar_h = 44

    bars_svg: list[str] = []
    for idx, (label, val) in enumerate(monthly):
        x = chart_x + idx * (bar_w + gap)
        h = max(3.0, (val / max_val) * max_bar_h) if val > 0 else 2.5
        y = chart_bottom - h
        fill = t["bar_peak"] if val == max_val and val > 0 else (t["bar_fill"] if val > 0 else t["bar_bg"])
        opacity = "0.95" if val == max_val and val > 0 else ("0.72" if val > 0 else "1")
        bars_svg.append(
            f'  <rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{h:.1f}" rx="2.5" fill="{fill}" fill-opacity="{opacity}"/>'
        )
        if idx % 2 == 1:
            cx = x + bar_w / 2
            bars_svg.append(
                f'  <text x="{cx:.1f}" y="176" text-anchor="middle" fill="{t["subtle"]}" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="9.5">{esc(label)}</text>'
            )

    lang_x = 456
    lang_w = 356
    lang_y = 50
    lang_h = 8
    lang_segments: list[str] = []
    cursor = float(lang_x)
    total_pct = sum(pct for _, _, pct in languages) or 100.0
    for idx, (name, color, pct) in enumerate(languages):
        seg_w = (pct / total_pct) * lang_w
        if idx == len(languages) - 1:
            seg_w = (lang_x + lang_w) - cursor
        if seg_w > 0.5:
            lang_segments.append(
                f'    <rect x="{cursor:.2f}" y="{lang_y}" width="{seg_w:.2f}" height="{lang_h}" fill="{esc(color)}"/>'
            )
            cursor += seg_w

    legend_svg: list[str] = []
    for idx, (name, color, pct) in enumerate(languages[:6]):
        col = idx % 2
        row = idx // 2
        lx = 456 + col * 184
        ly = 88 + row * 29
        legend_svg.append(
            f'  <circle cx="{lx + 5}" cy="{ly - 3.5}" r="4" fill="{esc(color)}"/>'
        )
        legend_svg.append(
            f'  <text x="{lx + 16}" y="{ly}" fill="{t["text"]}" font-family="-apple-system, BlinkMacSystemFont, \'Segoe UI\', Helvetica, Arial, sans-serif" font-size="12.5" font-weight="500">{esc(name)}</text>'
        )
        legend_svg.append(
            f'  <text x="{lx + 168}" y="{ly}" text-anchor="end" fill="{t["muted"]}" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11.5">{pct:.1f}%</text>'
        )

    # 4 compact metric cards across x=28..400 (each width=87, gap=8 => 4*87 + 3*8 = 372)
    metrics = [
        ("PRs", str(prs), 28),
        ("Issues", str(issues), 123),
        ("Repos", str(repos), 218),
        ("Streak", f"{longest_streak}d", 313),
    ]
    metrics_svg: list[str] = []
    for label, val, mx in metrics:
        icon_paths = METRIC_ICONS[label]
        metrics_svg.append(
            f'  <rect x="{mx}" y="50" width="87" height="48" rx="6" fill="{t["metric_bg"]}" stroke="{t["divider"]}"/>'
        )
        metrics_svg.append(
            f'  <g transform="translate({mx + 64}, 58) scale(0.82)" stroke="{t["subtle"]}" color="{t["subtle"]}" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" fill="none">{icon_paths}</g>'
        )
        metrics_svg.append(
            f'  <text x="{mx + 10}" y="72" fill="{t["text"]}" font-family="-apple-system, BlinkMacSystemFont, \'Segoe UI\', Helvetica, Arial, sans-serif" font-size="16.5" font-weight="650">{esc(val)}</text>'
        )
        metrics_svg.append(
            f'  <text x="{mx + 10}" y="89" fill="{t["muted"]}" font-family="-apple-system, BlinkMacSystemFont, \'Segoe UI\', Helvetica, Arial, sans-serif" font-size="10.5">{esc(label)}</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="840" height="196" viewBox="0 0 840 196" fill="none" role="img" aria-label="GitHub Activity and Top Languages">
  <defs>
    <clipPath id="langbar-{theme_name}">
      <rect x="{lang_x}" y="{lang_y}" width="{lang_w}" height="{lang_h}" rx="4"/>
    </clipPath>
  </defs>

  <rect x="0.5" y="0.5" width="839" height="195" rx="10" fill="{t['bg']}" stroke="{t['border']}"/>
  <line x1="428" y1="20" x2="428" y2="176" stroke="{t['divider']}" stroke-width="1"/>

  <!-- Left panel: Activity -->
  <text x="28" y="34" fill="{t['muted']}" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10.5" font-weight="600" letter-spacing="0.06em">ACTIVITY · 12M</text>
  <text x="400" y="34" text-anchor="end" fill="{t['accent']}" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11" font-weight="600">{total_contributions:,} contribs · {active_days}d active</text>

{chr(10).join(metrics_svg)}

{chr(10).join(bars_svg)}

  <!-- Right panel: Languages -->
  <text x="456" y="34" fill="{t['muted']}" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10.5" font-weight="600" letter-spacing="0.06em">TOP LANGUAGES · ORIGINAL REPOS</text>

  <rect x="{lang_x}" y="{lang_y}" width="{lang_w}" height="{lang_h}" rx="4" fill="{t['bar_bg']}"/>
  <g clip-path="url(#langbar-{theme_name})">
{chr(10).join(lang_segments)}
  </g>

{chr(10).join(legend_svg)}

  <text x="812" y="176" text-anchor="end" fill="{t['subtle']}" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="9.5">Updated {esc(synced_date)}</text>
</svg>
"""


def main() -> int:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    synced_date = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")

    token = get_github_token()
    user = fetch_github_stats(token)

    cal = user["contributionsCollection"]["contributionCalendar"]
    total_contributions = int(cal["totalContributions"])
    monthly, longest_streak, active_days = compute_activity(cal["weeks"])
    prs = int(user["pullRequests"]["totalCount"])
    issues = int(user["issues"]["totalCount"])
    repos = int(user["repositories"]["totalCount"])
    languages = compute_languages(user["repositories"]["nodes"])

    for theme_name in ("light", "dark"):
        (ASSETS_DIR / f"stats-{theme_name}.svg").write_text(
            render_stats_svg(
                theme_name=theme_name,
                total_contributions=total_contributions,
                active_days=active_days,
                prs=prs,
                issues=issues,
                repos=repos,
                longest_streak=longest_streak,
                monthly=monthly,
                languages=languages,
                synced_date=synced_date,
            ),
            encoding="utf-8",
        )

    print(
        f"Generated profile SVGs ({total_contributions} contributions, "
        f"{longest_streak}d streak, {active_days} active days, {len(languages)} languages)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
