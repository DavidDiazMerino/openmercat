from openmercat.domain.leagues import TARGET_LEAGUE_BY_UNDERSTAT
from openmercat.ingest.understat_stats import parse_understat_stats_row
from openmercat.scrape.understat import parse_understat_players


def test_parse_understat_players_maps_expected_metrics() -> None:
    league = TARGET_LEAGUE_BY_UNDERSTAT["EPL"]
    payload = {
        "players": [
            {
                "id": "8260",
                "player_name": "Erling Haaland",
                "games": "32",
                "time": "2709",
                "goals": "24",
                "xG": "25.88",
                "assists": "7",
                "xA": "4.85",
                "shots": "116",
                "key_passes": "22",
                "position": "F S",
                "team_title": "Manchester City",
                "npg": "21",
                "npxG": "22.83",
                "xGChain": "29.37",
                "xGBuildup": "5.12",
            }
        ]
    }

    rows = parse_understat_players(league, payload)

    assert len(rows) == 1
    assert rows[0].league_slug == "premier-league"
    assert rows[0].id_understat == "8260"
    assert rows[0].minutes == 2709
    assert rows[0].xg == 25.88


def test_parse_understat_stats_row_builds_metrics_payload() -> None:
    row = {
        "league_slug": "premier-league",
        "id_understat": "8260",
        "player_name": "Erling Haaland",
        "team_name": "Manchester City",
        "position": "F S",
        "games": "32",
        "minutes": "2709",
        "goals": "24",
        "assists": "7",
        "xg": "25.88",
        "xa": "4.85",
        "shots": "116",
        "key_passes": "22",
        "npg": "21",
        "npxg": "22.83",
        "xg_chain": "29.37",
        "xg_buildup": "5.12",
    }

    parsed = parse_understat_stats_row(row, season="2025-26")

    assert parsed is not None
    assert parsed.season == "2025-26"
    assert parsed.metrics["provider_player_id"] == "8260"
    assert parsed.metrics["shots"] == 116
