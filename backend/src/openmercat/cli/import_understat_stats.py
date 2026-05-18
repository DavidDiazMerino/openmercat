from pathlib import Path
from typing import Annotated

import typer

from openmercat.db import connect
from openmercat.ingest.understat_stats import (
    import_understat_stats_rows,
    load_understat_stats_csv,
)
from openmercat.sync_log import begin_sync_log_autocommit, finish_sync_log_autocommit

app = typer.Typer(no_args_is_help=True)


@app.command()
def import_csv(
    stats_csv: Annotated[Path, typer.Option(exists=True, readable=True)],
    season: Annotated[str, typer.Option(help="OpenMercat season label, e.g. 2025-26.")],
    max_unresolved_rate: Annotated[float, typer.Option(min=0.0, max=1.0)] = 0.05,
) -> None:
    """Import Understat player xG/xA stats into append-only player_stats."""
    rows = load_understat_stats_csv(stats_csv, season=season)
    sync_id = begin_sync_log_autocommit("understat", "stats", season)
    try:
        with connect() as conn:
            result = import_understat_stats_rows(conn, rows, max_unresolved_rate)
        finish_sync_log_autocommit(sync_id, "ok", result.rows_imported)
        typer.echo(
            f"Imported Understat stats: seen={result.rows_seen}, "
            f"imported={result.rows_imported}, unresolved={result.rows_unresolved}"
        )
    except Exception as exc:
        finish_sync_log_autocommit(sync_id, "error", 0, str(exc))
        raise
