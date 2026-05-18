from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

from openmercat.domain.leagues import TARGET_LEAGUES, TargetLeague

UNDERSTAT_BASE_URL = "https://understat.com"
UNDERSTAT_LEAGUE_DATA_URL = UNDERSTAT_BASE_URL + "/getLeagueData/{league}/{season}"


@dataclass(frozen=True)
class UnderstatPlayerRow:
    league_slug: str
    id_understat: str
    player_name: str
    team_name: str
    position: str | None
    games: int
    minutes: int
    goals: int
    assists: int
    xg: float
    xa: float
    shots: int
    key_passes: int
    npg: int
    npxg: float
    xg_chain: float
    xg_buildup: float


def fetch_understat_league_data(league: TargetLeague, understat_season: int) -> dict[str, Any]:
    url = UNDERSTAT_LEAGUE_DATA_URL.format(
        league=league.understat_key,
        season=understat_season,
    )
    response = requests.get(
        url,
        timeout=30,
        headers={
            "Accept": "application/json",
            "Accept-Encoding": "gzip, deflate, br",
            "Referer": f"{UNDERSTAT_BASE_URL}/league/{league.understat_key}/{understat_season}",
            "User-Agent": "OpenMercat/0.1 data collection",
            "X-Requested-With": "XMLHttpRequest",
        },
    )
    response.raise_for_status()
    return response.json()


def parse_understat_players(
    league: TargetLeague,
    payload: dict[str, Any],
) -> list[UnderstatPlayerRow]:
    rows: list[UnderstatPlayerRow] = []
    for player in payload.get("players", []):
        rows.append(
            UnderstatPlayerRow(
                league_slug=league.slug,
                id_understat=str(player["id"]),
                player_name=str(player["player_name"]),
                team_name=str(player["team_title"]),
                position=player.get("position") or None,
                games=int(player.get("games") or 0),
                minutes=int(player.get("time") or 0),
                goals=int(player.get("goals") or 0),
                assists=int(player.get("assists") or 0),
                xg=float(player.get("xG") or 0),
                xa=float(player.get("xA") or 0),
                shots=int(player.get("shots") or 0),
                key_passes=int(player.get("key_passes") or 0),
                npg=int(player.get("npg") or 0),
                npxg=float(player.get("npxG") or 0),
                xg_chain=float(player.get("xGChain") or 0),
                xg_buildup=float(player.get("xGBuildup") or 0),
            )
        )
    return rows


def fetch_big_five_understat_players(understat_season: int) -> list[UnderstatPlayerRow]:
    rows: list[UnderstatPlayerRow] = []
    for league in TARGET_LEAGUES:
        payload = fetch_understat_league_data(league, understat_season)
        rows.extend(parse_understat_players(league, payload))
    return rows


def write_understat_roster_csv(rows: list[UnderstatPlayerRow], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=["league_slug", "id_understat", "player_name", "team_name", "position"],
        )
        writer.writeheader()
        for row in rows:
            current_team_name = row.team_name.split(",")[-1].strip()
            writer.writerow(
                {
                    "league_slug": row.league_slug,
                    "id_understat": row.id_understat,
                    "player_name": row.player_name,
                    "team_name": current_team_name,
                    "position": row.position,
                }
            )


def write_understat_stats_csv(rows: list[UnderstatPlayerRow], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(UnderstatPlayerRow.__dataclass_fields__))
        writer.writeheader()
        for row in rows:
            writer.writerow(row.__dict__)
