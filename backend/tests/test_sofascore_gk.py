from openmercat.domain.leagues import TARGET_LEAGUES
from openmercat.scrape.sofascore_gk import parse_sofascore_goalkeeper_rows, save_percent


def test_save_percent_uses_saves_plus_goals_conceded() -> None:
    assert save_percent(75, 25) == 75.0
    assert save_percent(0, 0) is None


def test_parse_sofascore_goalkeeper_rows_maps_minimum_gk_metrics() -> None:
    row = {
        "player": {"id": 123, "name": "Test Keeper"},
        "team": {"id": 456, "name": "Test FC"},
        "appearances": 10,
        "matchesStarted": 9,
        "minutesPlayed": 810,
        "saves": 27,
        "cleanSheet": 4,
        "goalsConceded": 9,
        "goalsPrevented": 2.4,
        "savedShotsFromInsideTheBox": 20,
        "savedShotsFromOutsideTheBox": 7,
        "highClaims": 6,
        "punches": 2,
        "runsOut": 3,
        "successfulRunsOut": 2,
        "penaltyFaced": 1,
        "penaltySave": 1,
        "rating": 7.1,
    }

    parsed = parse_sofascore_goalkeeper_rows(TARGET_LEAGUES[0], {"results": [row]})

    assert len(parsed) == 1
    assert parsed[0].league_slug == "premier-league"
    assert parsed[0].id_sofascore == "123"
    assert parsed[0].saves == 27
    assert parsed[0].save_percent == 75.0
    assert parsed[0].clean_sheets == 4
    assert parsed[0].goals_conceded == 9
