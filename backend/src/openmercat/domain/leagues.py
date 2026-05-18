from dataclasses import dataclass


@dataclass(frozen=True)
class TargetLeague:
    slug: str
    name: str
    country: str
    transfermarkt_key: str
    fbref_key: str
    understat_key: str
    sofascore_key: str


TARGET_LEAGUES: tuple[TargetLeague, ...] = (
    TargetLeague("premier-league", "Premier League", "United Kingdom", "GB1", "9", "EPL", "17"),
    TargetLeague("la-liga", "La Liga", "Spain", "ES1", "12", "La_liga", "8"),
    TargetLeague("serie-a", "Serie A", "Italy", "IT1", "11", "Serie_A", "23"),
    TargetLeague("bundesliga", "Bundesliga", "Germany", "L1", "20", "Bundesliga", "35"),
    TargetLeague("ligue-1", "Ligue 1", "France", "FR1", "13", "Ligue_1", "34"),
)

TARGET_LEAGUE_BY_TRANSFERMARKT = {league.transfermarkt_key: league for league in TARGET_LEAGUES}
TARGET_LEAGUE_BY_FBREF = {league.fbref_key: league for league in TARGET_LEAGUES}
TARGET_LEAGUE_BY_UNDERSTAT = {league.understat_key: league for league in TARGET_LEAGUES}
TARGET_LEAGUE_BY_SOFASCORE = {league.sofascore_key: league for league in TARGET_LEAGUES}
