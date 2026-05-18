from __future__ import annotations

import csv
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from botasaurus_requests import request

from openmercat.domain.leagues import TARGET_LEAGUES, TargetLeague

SOFASCORE_API_BASE = "https://api.sofascore.com/api/v1"
GK_FIELDS = (
    "appearances",
    "matchesStarted",
    "minutesPlayed",
    "saves",
    "cleanSheet",
    "goalsConceded",
    "goalsPrevented",
    "savedShotsFromInsideTheBox",
    "savedShotsFromOutsideTheBox",
    "highClaims",
    "punches",
    "runsOut",
    "successfulRunsOut",
    "penaltyFaced",
    "penaltySave",
    "rating",
)


class SofascoreFetchError(RuntimeError):
    pass


@dataclass(frozen=True)
class SofascoreGoalkeeperRow:
    league_slug: str
    id_sofascore: str
    team_id_sofascore: str
    player_name: str
    team_name: str
    appearances: int
    starts: int
    minutes: int
    saves: int
    save_percent: float | None
    clean_sheets: int
    goals_conceded: int
    goals_prevented: float | None
    saved_shots_inside_box: int
    saved_shots_outside_box: int
    high_claims: int
    punches: int
    runs_out: int
    successful_runs_out: int
    penalty_faced: int
    penalty_save: int
    rating: float | None


def int_value(payload: dict[str, Any], key: str) -> int:
    return int(payload.get(key) or 0)


def float_value(payload: dict[str, Any], key: str) -> float | None:
    value = payload.get(key)
    if value is None:
        return None
    return float(value)


def save_percent(saves: int, goals_conceded: int) -> float | None:
    shots_on_target_faced = saves + goals_conceded
    if shots_on_target_faced == 0:
        return None
    return round((saves / shots_on_target_faced) * 100, 2)


def fetch_sofascore_json(url: str, max_attempts: int = 12) -> dict[str, Any]:
    last_error: tuple[int | None, str] | None = None
    for attempt in range(max_attempts):
        response = request.get(url, headers={}, browser="chrome")
        if response.status_code == 200:
            payload = response.json()
            if "error" not in payload:
                return payload
            last_error = (response.status_code, str(payload["error"]))
        else:
            last_error = (response.status_code, response.text[:200])
        time.sleep(1 + attempt * 0.35)
    raise SofascoreFetchError(f"Sofascore request failed after retries: {url} {last_error}")


def fetch_sofascore_season_id(league: TargetLeague, sofascore_year: str) -> int:
    payload = fetch_sofascore_json(
        f"{SOFASCORE_API_BASE}/unique-tournament/{league.sofascore_key}/seasons/"
    )
    season_ids_by_year = {season["year"]: season["id"] for season in payload.get("seasons", [])}
    season_id = season_ids_by_year.get(sofascore_year)
    if season_id is None:
        raise SofascoreFetchError(
            f"Sofascore season {sofascore_year} not found for {league.name}: "
            f"{sorted(season_ids_by_year)[:10]}"
        )
    return int(season_id)


def parse_sofascore_goalkeeper_rows(
    league: TargetLeague,
    payload: dict[str, Any],
) -> list[SofascoreGoalkeeperRow]:
    rows: list[SofascoreGoalkeeperRow] = []
    for item in payload.get("results", []):
        player = item.get("player") or {}
        team = item.get("team") or {}
        saves = int_value(item, "saves")
        goals_conceded = int_value(item, "goalsConceded")
        rows.append(
            SofascoreGoalkeeperRow(
                league_slug=league.slug,
                id_sofascore=str(player.get("id") or ""),
                team_id_sofascore=str(team.get("id") or ""),
                player_name=str(player.get("name") or ""),
                team_name=str(team.get("name") or ""),
                appearances=int_value(item, "appearances"),
                starts=int_value(item, "matchesStarted"),
                minutes=int_value(item, "minutesPlayed"),
                saves=saves,
                save_percent=save_percent(saves, goals_conceded),
                clean_sheets=int_value(item, "cleanSheet"),
                goals_conceded=goals_conceded,
                goals_prevented=float_value(item, "goalsPrevented"),
                saved_shots_inside_box=int_value(item, "savedShotsFromInsideTheBox"),
                saved_shots_outside_box=int_value(item, "savedShotsFromOutsideTheBox"),
                high_claims=int_value(item, "highClaims"),
                punches=int_value(item, "punches"),
                runs_out=int_value(item, "runsOut"),
                successful_runs_out=int_value(item, "successfulRunsOut"),
                penalty_faced=int_value(item, "penaltyFaced"),
                penalty_save=int_value(item, "penaltySave"),
                rating=float_value(item, "rating"),
            )
        )
    return rows


def fetch_sofascore_goalkeepers(
    league: TargetLeague,
    sofascore_year: str,
) -> list[SofascoreGoalkeeperRow]:
    season_id = fetch_sofascore_season_id(league, sofascore_year)
    rows: list[SofascoreGoalkeeperRow] = []
    offset = 0
    fields = ",".join(GK_FIELDS)
    while True:
        payload = fetch_sofascore_json(
            f"{SOFASCORE_API_BASE}/unique-tournament/{league.sofascore_key}"
            f"/season/{season_id}/statistics"
            f"?limit=100&offset={offset}&accumulation=total"
            f"&fields={fields}&filters=position.in.G"
        )
        rows.extend(parse_sofascore_goalkeeper_rows(league, payload))
        if payload.get("page") == payload.get("pages") or payload.get("pages") == 0:
            break
        offset += 100
    return rows


def fetch_big_five_sofascore_goalkeepers(sofascore_year: str) -> list[SofascoreGoalkeeperRow]:
    rows: list[SofascoreGoalkeeperRow] = []
    for league in TARGET_LEAGUES:
        rows.extend(fetch_sofascore_goalkeepers(league, sofascore_year))
    return rows


def write_sofascore_goalkeeper_csv(rows: list[SofascoreGoalkeeperRow], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(SofascoreGoalkeeperRow.__dataclass_fields__))
        writer.writeheader()
        for row in rows:
            writer.writerow(row.__dict__)
