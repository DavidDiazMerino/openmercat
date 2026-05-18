from pathlib import Path
from typing import Annotated

import typer

from openmercat.db import connect
from openmercat.ingest.rosters import import_roster_rows, load_roster_csv
from openmercat.sync_log import begin_sync_log_autocommit, finish_sync_log_autocommit

app = typer.Typer(no_args_is_help=True)


@app.command()
def import_csv(
    roster_csv: Annotated[Path, typer.Option(exists=True, readable=True)],
    source: Annotated[str, typer.Option()] = "fbref",
    season: Annotated[str, typer.Option()] = "2024-25",
    max_unresolved_rate: Annotated[float, typer.Option(min=0.0, max=1.0)] = 0.05,
) -> None:
    """Promote roster-resolved Reep people into OpenMercat players.

    Expected CSV columns are intentionally flexible:
    `league_slug`, `player_source_id` or provider-specific `id_fbref`/`id_transfermarkt`,
    plus `team_source_id` or `team_name`.
    """
    source = source.lower()
    rows = load_roster_csv(roster_csv, season=season, source=source)
    sync_id = begin_sync_log_autocommit(source, "roster", season)
    try:
        with connect() as conn:
            result = import_roster_rows(
                conn,
                rows,
                max_unresolved_rate=max_unresolved_rate,
            )
        finish_sync_log_autocommit(sync_id, "ok", result.rows_imported)
        typer.echo(
            f"Imported roster: seen={result.rows_seen}, "
            f"imported={result.rows_imported}, unresolved={result.rows_unresolved}"
        )
    except Exception as exc:
        finish_sync_log_autocommit(sync_id, "error", 0, str(exc))
        raise
