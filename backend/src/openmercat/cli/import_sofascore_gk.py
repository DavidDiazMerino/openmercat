from pathlib import Path
from typing import Annotated

import typer

from openmercat.db import connect
from openmercat.ingest.reep import begin_sync_log, finish_sync_log
from openmercat.ingest.sofascore_gk import import_sofascore_gk_rows, load_sofascore_gk_csv

app = typer.Typer(no_args_is_help=True)


@app.command()
def import_stats(
    stats_csv: Annotated[Path, typer.Option(help="Sofascore GK stats CSV path.")],
    season: Annotated[str, typer.Option(help="OpenMercat season label, e.g. 2025-26.")],
    max_unresolved_rate: Annotated[
        float,
        typer.Option(help="Abort if unresolved rows exceed this rate."),
    ] = 0.15,
) -> None:
    """Import cached Sofascore goalkeeper stats into player_stats."""
    rows = load_sofascore_gk_csv(stats_csv, season)
    with connect() as conn:
        sync_id = begin_sync_log(
            conn,
            source="sofascore",
            entity_type="goalkeeper_stats",
            entity_id=None,
        )
        try:
            result = import_sofascore_gk_rows(
                conn,
                rows,
                max_unresolved_rate=max_unresolved_rate,
            )
        except Exception as exc:
            conn.rollback()
            sync_id = begin_sync_log(
                conn, source="sofascore", entity_type="goalkeeper_stats", entity_id=None
            )
            finish_sync_log(
                conn,
                sync_id=sync_id,
                status="error",
                rows_affected=0,
                error_msg=str(exc),
            )
            raise
        finish_sync_log(conn, sync_id=sync_id, status="ok", rows_affected=result.rows_imported)

    typer.echo(
        f"Imported Sofascore GK season={season}: "
        f"seen={result.rows_seen}, imported={result.rows_imported}, "
        f"unresolved={result.rows_unresolved}, "
        f"matching_rate={result.matching_rate:.2%}"
    )
