"""
Fetch AFC/NFC Offensive Player of the Week and Month winners from NFL.com.

The NFL announces each week's Players of the Week on Wednesday (Players of
the Month early in the next month) in a news article on NFL.com. Each article
has one heading per award, e.g. "AFC Offensive Player of the Week", followed
by the winner's player card ("Josh Allen BUF QB").

Articles are found through NFL.com's monthly article sitemap
(https://www.nfl.com/sitemap/html/articles/YYYY/MM), which lists every news
article published that month. Article URLs aren't predictable (some include
the week and the winners' names, some only the headline), so we pick them out
by their title.

This module only reads and parses; it uses the standard library alone so it
can be tested without the database.
"""
from __future__ import annotations

import re
import urllib.request
from dataclasses import dataclass
from datetime import date
from html.parser import HTMLParser
from typing import Callable, Iterable, List, Optional, Tuple

NFL_BASE = "https://www.nfl.com"
SITEMAP_URL = NFL_BASE + "/sitemap/html/articles/{year}/{month:02d}"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
TIMEOUT_SECONDS = 30

MONTHS = [
    "January", "February", "March", "April", "May", "June", "July",
    "August", "September", "October", "November", "December",
]
# NFL season months, in order. Awards for a season are announced September
# through early February of the next year.
SEASON_MONTHS = [9, 10, 11, 12, 1, 2]

AWARD_HEADING = re.compile(
    r"^\s*(AFC|NFC)\s+Offensive\s+Player\s+of\s+the\s+(Week|Month)\s*$", re.I
)
# Player card under an award heading: "Josh Allen BUF QB".
PLAYER_CARD = re.compile(
    r"(?P<name>[A-Z][A-Za-z.'\-]*(?:\s+[A-Z][A-Za-z.'\-]*){1,3})\s+"
    r"(?P<team>[A-Z]{2,3})\s+(?P<pos>QB|RB|FB|WR|TE|OL|OT|OG|C|G|T|K|P)\b"
)
POSITIONS = r"QB|RB|FB|WR|TE|OL|OT|OG|C|G|T|K|P"
# Some cards leave the position off ("Brock Purdy SF"). Used only when the full
# pattern finds nothing: shortest name, then a team code that isn't a position.
PLAYER_CARD_NO_POSITION = re.compile(
    r"(?P<name>[A-Z][A-Za-z.'\-]*(?:\s+[A-Z][A-Za-z.'\-]*){1,3}?)\s+"
    r"(?P<team>(?!(?:" + POSITIONS + r")\b)[A-Z]{2,3})\b"
)
ARTICLE_TITLE = re.compile(r"Players\s+of\s+the\s+(Week|Month)", re.I)

Fetcher = Callable[[str], str]


@dataclass(frozen=True)
class AwardAnnouncement:
    """One offensive award winner as announced by the NFL."""
    award: str          # "POW" or "POM"
    period: str         # week number as text ("14") or month name ("November")
    conference: str     # "AFC" or "NFC"
    player_name: str    # as NFL.com writes it
    team: str           # NFL.com team abbreviation
    position: str
    source_url: str


def http_get(url: str) -> str:
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
    })
    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
        return resp.read().decode("utf-8", errors="replace")


# --- HTML helpers -----------------------------------------------------------

class _TextBlocks(HTMLParser):
    """
    Flatten a page into text blocks, marking headings. Each block is
    (kind, text) where kind is "heading" for h1-h4 and "text" otherwise.
    Also collects <a href> links with their text, and meta tags.
    """
    BLOCK_TAGS = {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6",
                  "span", "a", "td", "tr", "figcaption", "section", "article"}
    HEADINGS = {"h1", "h2", "h3", "h4"}
    SKIP = {"script", "style", "noscript", "template", "svg"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks: List[Tuple[str, str]] = []
        self.links: List[Tuple[str, str]] = []
        self.meta: dict = {}
        self._buf: List[str] = []
        self._heading_depth = 0
        self._skip_depth = 0
        self._link_href: Optional[str] = None
        self._link_text: List[str] = []

    def _flush(self):
        text = " ".join("".join(self._buf).split())
        if text:
            self.blocks.append(("heading" if self._heading_depth else "text", text))
        self._buf = []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip_depth += 1
            return
        attrs = dict(attrs)
        if tag == "meta":
            key = attrs.get("property") or attrs.get("name")
            if key and attrs.get("content"):
                self.meta[key.lower()] = attrs["content"]
            return
        # Inside a heading, only the heading's own tags end the block.
        if tag in self.HEADINGS or (not self._heading_depth and (tag in self.BLOCK_TAGS or tag == "br")):
            self._flush()
        if tag in self.HEADINGS:
            self._heading_depth += 1
        if tag == "a":
            self._link_href = attrs.get("href")
            self._link_text = []

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if tag in self.HEADINGS or (not self._heading_depth and tag in self.BLOCK_TAGS):
            self._flush()
        if tag in self.HEADINGS:
            self._heading_depth = max(0, self._heading_depth - 1)
        if tag == "a" and self._link_href is not None:
            text = " ".join("".join(self._link_text).split())
            self.links.append((self._link_href, text))
            self._link_href = None

    def handle_data(self, data):
        if self._skip_depth:
            return
        self._buf.append(data)
        if self._link_href is not None:
            self._link_text.append(data)

    def close(self):
        super().close()
        self._flush()


def _parse(html: str) -> _TextBlocks:
    parser = _TextBlocks()
    parser.feed(html)
    parser.close()
    return parser


def _absolute(href: str) -> str:
    if href.startswith("//"):
        return "https:" + href
    if href.startswith("/"):
        return NFL_BASE + href
    return href


# --- Sitemap ----------------------------------------------------------------

def find_award_articles(sitemap_html: str) -> List[str]:
    """Return NFL.com news URLs in a sitemap page whose title names Players of the Week/Month."""
    urls = []
    for href, text in _parse(sitemap_html).links:
        if not href or "/news/" not in href:
            continue
        slug = href.rstrip("/").rsplit("/", 1)[-1]
        if ARTICLE_TITLE.search(text) or re.search(r"players-of-the-(week|month)", slug):
            url = _absolute(href)
            if url not in urls:
                urls.append(url)
    return urls


def season_sitemap_months(season: int, today: date, full: bool = False) -> List[Tuple[int, int]]:
    """
    (year, month) sitemap pages to read for a season. Normally the current and
    previous month, which covers anything announced since the last run; with
    full=True, every month of the season up to today.
    """
    months = []
    for m in SEASON_MONTHS:
        y = season if m >= 9 else season + 1
        if (y, m) <= (today.year, today.month):
            months.append((y, m))
    if full:
        return months
    current = (today.year, today.month)
    previous = (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)
    return [ym for ym in months if ym in (current, previous)]


# --- Article ----------------------------------------------------------------

def _article_period(award: str, page: _TextBlocks, url: str) -> Optional[str]:
    """Week number or month name the article's awards are for."""
    meta = [page.meta.get(k, "") for k in ("og:title", "description", "og:description")]
    if award == "POM":
        # e.g. "... highlight November Players of the Month"; the slug usually
        # names the month too.
        for text in meta + [url.rsplit("/", 1)[-1].replace("-", " ")]:
            for month in MONTHS:
                if re.search(rf"\b{month}\b", text, re.I):
                    return month
        return None
    # e.g. description "... earn top accolades for Week 16."
    for text in meta[1:]:
        m = re.search(r"\bWeek\s+(\d{1,2})\b", text)
        if m:
            return str(int(m.group(1)))
    m = re.search(r"-week-(\d{1,2})(?:-|$)", url)
    if m:
        return str(int(m.group(1)))
    # First "Week N" in the body before the first award heading, e.g.
    # "Who were the NFL's top stars in Week 16?"
    for kind, text in page.blocks:
        if kind == "heading" and AWARD_HEADING.match(text):
            break
        m = re.search(r"\bWeek\s+(\d{1,2})\b", text)
        if m:
            return str(int(m.group(1)))
    return None


def parse_article(html: str, url: str) -> Tuple[List[AwardAnnouncement], List[str]]:
    """
    Parse one Players of the Week/Month article.
    Returns (announcements, problems). Problems are human-readable notes about
    awards that couldn't be read; they're logged, never fatal.
    """
    page = _parse(html)
    announcements: List[AwardAnnouncement] = []
    problems: List[str] = []
    blocks = page.blocks

    for i, (kind, text) in enumerate(blocks):
        if kind != "heading":
            continue
        m = AWARD_HEADING.match(text)
        if not m:
            continue
        conference = m.group(1).upper()
        award = "POW" if m.group(2).lower() == "week" else "POM"

        # Text after the heading, up to the next heading: the player card first.
        following = []
        for kind2, text2 in blocks[i + 1:]:
            if kind2 == "heading":
                break
            following.append(text2)
            if len(following) >= 6:
                break
        card_text = " ".join(following)
        card = PLAYER_CARD.search(card_text) or PLAYER_CARD_NO_POSITION.search(card_text)
        if not card:
            problems.append(f"{url}: couldn't read the winner under '{text}'")
            continue

        period = _article_period(award, page, url)
        if not period:
            problems.append(f"{url}: couldn't tell which {'week' if award == 'POW' else 'month'} '{text}' is for")
            continue

        announcements.append(AwardAnnouncement(
            award=award,
            period=period,
            conference=conference,
            player_name=card.group("name").strip(),
            team=card.group("team"),
            position=card.groupdict().get("pos") or "",
            source_url=url,
        ))
    return announcements, problems


def fetch_announcements(
    season: int,
    today: date,
    full: bool = False,
    fetch: Fetcher = http_get,
) -> Tuple[List[AwardAnnouncement], List[str]]:
    """
    Read NFL.com for the season's offensive POW/POM winners.
    Network and parsing failures are collected as problems, never raised, so
    a late or missing announcement can't break the score sync.
    """
    announcements: List[AwardAnnouncement] = []
    problems: List[str] = []
    seen = set()
    for year, month in season_sitemap_months(season, today, full):
        sitemap_url = SITEMAP_URL.format(year=year, month=month)
        try:
            urls = find_award_articles(fetch(sitemap_url))
        except Exception as e:  # network, HTTP error, decode
            problems.append(f"{sitemap_url}: {e}")
            continue
        for url in urls:
            if url in seen:
                continue
            seen.add(url)
            try:
                found, notes = parse_article(fetch(url), url)
            except Exception as e:
                problems.append(f"{url}: {e}")
                continue
            announcements.extend(found)
            problems.extend(notes)
    return announcements, problems


def normalize_name(name: str) -> str:
    """'C. J. Stroud' and 'C.J. Stroud' -> 'cjstroud'; drops Jr./Sr./II-V suffixes."""
    words = re.sub(r"[^a-z\s]", "", name.lower().replace(".", " ").replace("-", " ")).split()
    while words and words[-1] in {"jr", "sr", "ii", "iii", "iv", "v"}:
        words.pop()
    return "".join(words)


def iter_qb_winners(announcements: Iterable[AwardAnnouncement]) -> Iterable[AwardAnnouncement]:
    """
    Only quarterbacks score in this league. A winner whose card gave no
    position is kept too: only rostered QBs get points, so the roster decides.
    """
    return (a for a in announcements if a.position in ("QB", ""))
