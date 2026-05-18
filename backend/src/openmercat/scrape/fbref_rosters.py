from __future__ import annotations

import csv
import re
import time
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import requests
from bs4 import BeautifulSoup, Comment, Tag
from requests import HTTPError

from openmercat.domain.leagues import TARGET_LEAGUES

FBREF_BIG5_STANDARD_URL = (
    "https://fbref.com/en/comps/Big5/{season}/stats/players/"
    "{season}-Big-5-European-Leagues-Stats"
)
PLAYER_RE = re.compile(r"/en/players/([^/]+)/")
SQUAD_RE = re.compile(r"/en/squads/([^/]+)/")

LEAGUE_SLUG_BY_NAME = {league.name.lower(): league.slug for league in TARGET_LEAGUES}


@dataclass(frozen=True)
class FbrefRosterRow:
    league_slug: str
    id_fbref: str
    team_id_fbref: str | None
    player_name: str
    team_name: str | None
    position: str | None


def fbref_big5_standard_url(season: str) -> str:
    return FBREF_BIG5_STANDARD_URL.format(season=season)


def fetch_html(url: str, min_delay_seconds: float = 3.0) -> str:
    time.sleep(min_delay_seconds)
    response = requests.get(
        url,
        timeout=30,
        headers={
            "User-Agent": (
                "OpenMercat/0.1 research scraper "
                "(https://github.com/openmercat/openmercat; respectful rate limits)"
            ),
            "Accept": "text/html,application/xhtml+xml",
        },
    )
    try:
        response.raise_for_status()
    except HTTPError as exc:
        if response.status_code == 403:
            raise RuntimeError(
                "FBref returned 403, likely a Cloudflare/browser challenge. "
                "Use openmercat-fbref-rosters --input-html with a saved HTML page."
            ) from exc
        raise
    return response.text


def iter_tables(soup: BeautifulSoup) -> Iterable[Tag]:
    yield from soup.find_all("table")
    for comment in soup.find_all(string=lambda text: isinstance(text, Comment)):
        if "<table" not in comment:
            continue
        comment_soup = BeautifulSoup(str(comment), "html.parser")
        yield from comment_soup.find_all("table")


def data_text(row: Tag, data_stat: str) -> str | None:
    cell = row.find(attrs={"data-stat": data_stat})
    if not cell:
        return None
    value = cell.get_text(strip=True)
    return value or None


def first_href_id(row: Tag, data_stat: str, pattern: re.Pattern[str]) -> str | None:
    cell = row.find(attrs={"data-stat": data_stat})
    if not cell:
        return None
    link = cell.find("a", href=True)
    if not link:
        return None
    match = pattern.search(str(link["href"]))
    return match.group(1) if match else None


def league_slug_from_comp(comp: str | None) -> str | None:
    if not comp:
        return None
    comp = comp.lower()
    for league_name, slug in LEAGUE_SLUG_BY_NAME.items():
        if league_name in comp:
            return slug
    return None


def parse_big5_roster_html(html: str) -> list[FbrefRosterRow]:
    soup = BeautifulSoup(html, "html.parser")
    rows: list[FbrefRosterRow] = []
    seen: set[tuple[str, str]] = set()

    for table in iter_tables(soup):
        table_id = table.get("id")
        if table_id and table_id != "stats_standard":
            continue
        for tr in table.find_all("tr"):
            if "thead" in tr.get("class", []):
                continue
            player_id = first_href_id(tr, "player", PLAYER_RE)
            player_name = data_text(tr, "player")
            league_slug = league_slug_from_comp(data_text(tr, "comp"))
            if not player_id or not player_name or not league_slug:
                continue
            dedupe_key = (league_slug, player_id)
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            rows.append(
                FbrefRosterRow(
                    league_slug=league_slug,
                    id_fbref=player_id,
                    team_id_fbref=first_href_id(tr, "team", SQUAD_RE),
                    player_name=player_name,
                    team_name=data_text(tr, "team"),
                    position=data_text(tr, "position"),
                )
            )

    return rows


def write_roster_csv(rows: list[FbrefRosterRow], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=[
                "league_slug",
                "id_fbref",
                "team_id_fbref",
                "player_name",
                "team_name",
                "position",
            ],
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(row.__dict__)


def fetch_big5_roster_csv(season: str, output: Path, min_delay_seconds: float = 3.0) -> int:
    html = fetch_html(fbref_big5_standard_url(season), min_delay_seconds=min_delay_seconds)
    return html_to_roster_csv(html, output)


def html_to_roster_csv(html: str, output: Path) -> int:
    rows = parse_big5_roster_html(html)
    if not rows:
        raise RuntimeError("FBref Big 5 roster parser produced zero rows")
    write_roster_csv(rows, output)
    return len(rows)


def html_file_to_roster_csv(input_html: Path, output: Path) -> int:
    return html_to_roster_csv(input_html.read_text(encoding="utf-8"), output)
