"""Parser tests for NFL.com Players of the Week/Month pages (no network, no database)."""
from datetime import date

from app.services import nfl_awards_source as src

WEEK_ARTICLE = """
<html><head>
<meta property="og:title" content="Bengals QB Joe Burrow, 49ers QB Brock Purdy highlight Players of the Week">
<meta name="description" content="Bengals QB Joe Burrow and 49ers QB Brock Purdy earn top accolades for Week 16.">
<script>var x = "AFC Offensive Player of the Week";</script>
</head><body>
<nav><a href="/schedules/">Schedule</a></nav>
<h1>Bengals QB Joe Burrow, 49ers QB Brock Purdy highlight Players of the Week</h1>
<p>Who were the NFL&#8217;s top stars in Week 16? Here are the players of the week.</p>
<h3>AFC Offensive Player of the Week</h3>
<div class="card"><a href="/players/joe-burrow/">Joe Burrow</a><span>CIN</span><span>QB</span></div>
<p>Burrow threw for 309 yards and four touchdowns.</p>
<h3><span>NFC</span> Offensive Player of the Week</h3>
<div class="card"><a href="/players/brock-purdy/">Brock Purdy</a> <span>SF</span> <span>QB</span></div>
<p>Purdy was sharp.</p>
<h3>AFC Defensive Player of the Week</h3>
<div><a href="/players/x/">Derek Stingley Jr.</a><span>HOU</span><span>CB</span></div>
<h3>Related Content</h3>
<p>NFL Week 17 picks</p>
</body></html>
"""

MONTH_ARTICLE = """
<html><head>
<meta property="og:title" content="Rams QB Matthew Stafford, Browns DE Myles Garrett highlight November Players of the Month">
</head><body>
<h3>AFC Offensive Player of the Month</h3>
<div><a href="/players/x/">De'Von Achane</a><span>MIA</span><span>RB</span></div>
<h3>NFC Offensive Player of the Month</h3>
<div><a href="/players/matthew-stafford/">Matthew Stafford</a><span>LAR</span><span>QB</span></div>
</body></html>
"""

SITEMAP = """
<table>
<tr><td><a href="https://www.nfl.com/news/players-of-the-week-2025-week-14-josh-allen-puka-nacua">Bills QB Josh Allen, Rams WR Puka Nacua highlight Players of the Week</a></td><td>12/10/2025</td></tr>
<tr><td><a href="/news/bengals-qb-joe-burrow-49ers-qb-brock-purdy-highlight-players-of-the-week">Bengals QB Joe Burrow, 49ers QB Brock Purdy highlight Players of the Week</a></td></tr>
<tr><td><a href="https://www.nfl.com/news/players-of-the-month-november-2025-matthew-stafford-myles-garrett">Rams QB Matthew Stafford, Browns DE Myles Garrett highlight November Players of the Month</a></td></tr>
<tr><td><a href="https://www.nfl.com/news/nfl-week-15-picks">NFL Week 15 picks</a></td></tr>
<tr><td><a href="https://www.nfl.com/news/josh-allen-earns-12th-player-of-the-week">Josh Allen earns 12th Player of the Week award</a></td></tr>
</table>
"""


def test_week_article():
    found, problems = src.parse_article(WEEK_ARTICLE, "https://www.nfl.com/news/bengals-qb-joe-burrow-49ers-qb-brock-purdy-highlight-players-of-the-week")
    assert problems == []
    assert [(a.award, a.period, a.conference, a.player_name, a.team, a.position) for a in found] == [
        ("POW", "16", "AFC", "Joe Burrow", "CIN", "QB"),
        ("POW", "16", "NFC", "Brock Purdy", "SF", "QB"),
    ]


def test_week_from_slug_or_body_when_no_description():
    html = WEEK_ARTICLE.replace('<meta name="description" content="Bengals QB Joe Burrow and 49ers QB Brock Purdy earn top accolades for Week 16.">', "")
    found, _ = src.parse_article(html, "https://www.nfl.com/news/players-of-the-week-2025-week-16-joe-burrow-brock-purdy")
    assert {a.period for a in found} == {"16"}
    found, _ = src.parse_article(html, "https://www.nfl.com/news/some-headline")
    assert {a.period for a in found} == {"16"}


def test_month_article_keeps_non_qbs_for_filtering():
    found, problems = src.parse_article(MONTH_ARTICLE, "https://www.nfl.com/news/players-of-the-month-november-2025-matthew-stafford-myles-garrett")
    assert problems == []
    assert [(a.award, a.period, a.conference, a.player_name, a.position) for a in found] == [
        ("POM", "November", "AFC", "De'Von Achane", "RB"),
        ("POM", "November", "NFC", "Matthew Stafford", "QB"),
    ]
    assert [a.player_name for a in src.iter_qb_winners(found)] == ["Matthew Stafford"]


def test_unreadable_card_is_a_problem_not_an_error():
    html = "<h3>AFC Offensive Player of the Week</h3><p>Loading...</p>"
    found, problems = src.parse_article(html, "u")
    assert found == [] and len(problems) == 1


def test_sitemap_finds_award_articles_only():
    urls = src.find_award_articles(SITEMAP)
    assert urls == [
        "https://www.nfl.com/news/players-of-the-week-2025-week-14-josh-allen-puka-nacua",
        "https://www.nfl.com/news/bengals-qb-joe-burrow-49ers-qb-brock-purdy-highlight-players-of-the-week",
        "https://www.nfl.com/news/players-of-the-month-november-2025-matthew-stafford-myles-garrett",
    ]


def test_sitemap_months():
    assert src.season_sitemap_months(2026, date(2026, 12, 16)) == [(2026, 11), (2026, 12)]
    assert src.season_sitemap_months(2026, date(2027, 1, 7)) == [(2026, 12), (2027, 1)]
    assert src.season_sitemap_months(2026, date(2026, 9, 16)) == [(2026, 9)]
    assert src.season_sitemap_months(2026, date(2026, 12, 16), full=True) == [(2026, 9), (2026, 10), (2026, 11), (2026, 12)]


def test_fetch_failures_are_reported_not_raised():
    def fetch(url):
        if "sitemap" in url:
            return SITEMAP
        if "burrow" in url:
            return WEEK_ARTICLE
        raise OSError("HTTP Error 403: Forbidden")

    found, problems = src.fetch_announcements(2025, date(2025, 12, 26), fetch=fetch)
    assert {(a.period, a.player_name) for a in found} == {("16", "Joe Burrow"), ("16", "Brock Purdy")}
    assert any("403" in p for p in problems)

    def down(url):
        raise OSError("timed out")
    found, problems = src.fetch_announcements(2025, date(2025, 12, 26), fetch=down)
    assert found == [] and len(problems) == 2


def test_normalize_name():
    n = src.normalize_name
    assert n("C. J. Stroud") == n("C.J. Stroud") == "cjstroud"
    assert n("Michael Penix Jr.") == n("Michael Penix") == "michaelpenix"
    assert n("J.J. McCarthy") == n("JJ McCarthy")


def test_card_without_a_position():
    # NFL.com's Week 11 article lists the NFC winner as "Brock Purdy SF" with no position.
    html = (
        '<meta name="description" content="Players of the Week for Week 11.">'
        "<h3>AFC Offensive Player of the Week</h3>"
        "<div><a>Jonah Coleman</a> <span>DEN</span> <span>RB</span></div>"
        "<h3>NFC Offensive Player of the Week</h3>"
        "<div><a>Brock Purdy</a> <span>SF</span></div>"
        "<p>For the second time this season, Purdy's earned NFC Offensive Player of the Week.</p>"
    )
    found, problems = src.parse_article(html, "https://www.nfl.com/news/players-of-the-week-2026-week-11-brock-purdy-jonah-coleman")
    assert problems == []
    assert [(a.conference, a.player_name, a.team, a.position) for a in found] == [
        ("AFC", "Jonah Coleman", "DEN", "RB"),
        ("NFC", "Brock Purdy", "SF", ""),
    ]
    # No position: kept for the roster to decide. A known non-QB is still dropped.
    assert [a.player_name for a in src.iter_qb_winners(found)] == ["Brock Purdy"]


def test_card_without_a_position_keeps_initials_and_suffixes():
    for card, name, team in [
        ("C.J. Stroud HOU Stroud threw for 300 yards.", "C.J. Stroud", "HOU"),
        ("Michael Penix Jr. ATL Penix was sharp.", "Michael Penix Jr.", "ATL"),
    ]:
        html = f"<h3>AFC Offensive Player of the Week</h3><p>{card}</p>"
        found, problems = src.parse_article(html, "https://www.nfl.com/news/players-of-the-week-2026-week-9-x")
        assert problems == []
        assert [(a.player_name, a.team, a.position) for a in found] == [(name, team, "")]
