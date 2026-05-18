from pathlib import Path
from typing import Annotated

import typer

from openmercat.db import connect
from openmercat.ingest.reep import (
    import_leagues,
    import_players,
    import_reep_people_registry,
    import_teams,
    read_csv,
    target_competitions,
)
from openmercat.sync_log import begin_sync_log_autocommit, finish_sync_log_autocommit

app = typer.Typer(no_args_is_help=True)


@app.command()
def import_csv(
    people_csv: Annotated[Path, typer.Option(exists=True, readable=True)],
    teams_csv: Annotated[Path, typer.Option(exists=True, readable=True)],
    competitions_csv: Annotated[Path, typer.Option(exists=True, readable=True)],
    seasons_csv: Annotated[Path | None, typer.Option(exists=True, readable=True)] = None,
    season: Annotated[str, typer.Option()] = "2024-25",
    import_all_qid_players: Annotated[
        bool,
        typer.Option(
            help=(
                "Import every Reep player with Wikidata QID into OpenMercat players. "
                "Use only for experiments; v1 needs roster-filtered players."
            ),
        ),
    ] = False,
    only_with_understat: Annotated[
        bool,
        typer.Option(help="Import only people with key_understat. Useful for the MVP pipeline."),
    ] = False,
) -> None:
    """Import Reep CSV data into the Phase 0 identity schema.

    `seasons_csv` is accepted now to keep the CLI aligned with Reep downloads. It will
    be used for active-club filtering once Reep exposes enough squad membership data
    for the target season in a stable CSV shape.
    """
    del seasons_csv
    competitions = read_csv(competitions_csv)
    teams = read_csv(teams_csv)
    people = read_csv(people_csv)
    if only_with_understat:
        people = [row for row in people if row.get("key_understat")]

    sync_id = begin_sync_log_autocommit("reep", "identity", season)
    try:
        with connect() as conn:
            league_count = import_leagues(conn, target_competitions(competitions))
            team_count = import_teams(conn, teams)
            registry_count = import_reep_people_registry(conn, people)
            player_count = import_players(conn, people) if import_all_qid_players else 0
        finish_sync_log_autocommit(
            sync_id,
            "ok",
            league_count + team_count + registry_count + player_count,
        )
        typer.echo(
            f"Imported Reep identity: leagues={league_count}, "
            f"teams={team_count}, registry_people={registry_count}, players={player_count}"
        )
    except Exception as exc:
        finish_sync_log_autocommit(sync_id, "error", 0, str(exc))
        raise
