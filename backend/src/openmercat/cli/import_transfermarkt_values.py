import time
from datetime import UTC, datetime, timedelta
from typing import Annotated

import typer

from openmercat.db import connect
from openmercat.ingest.reep import begin_sync_log, finish_sync_log
from openmercat.scrape.transfermarkt_values import fetch_transfermarkt_market_value

app = typer.Typer(no_args_is_help=True)

BATCH_SIZE = 50


def format_market_value(value_eur: int) -> str:
    if value_eur >= 1_000_000:
        value = value_eur / 1_000_000
        return f"€{value:g}M"
    if value_eur >= 1_000:
        value = value_eur / 1_000
        return f"€{value:g}k"
    return f"€{value_eur}"


def format_duration(seconds: float) -> str:
    total_minutes = max(0, int(round(seconds / 60)))
    hours, minutes = divmod(total_minutes, 60)
    if hours:
        return f"{hours}h {minutes:02d}min"
    return f"{minutes}min"


def log_progress(
    processed: int,
    total: int,
    last_player: str,
    last_value_eur: int,
    started_at: float,
) -> str:
    elapsed = max(time.monotonic() - started_at, 0.001)
    rate = elapsed / processed
    eta = rate * max(total - processed, 0)
    return (
        f"[{processed}/{total}] OK | last: {last_player} {format_market_value(last_value_eur)} "
        f"| rate: {rate:.1f}s/player | eta: {format_duration(eta)}"
    )


def successful_player_ids_last_24h() -> set[str]:
    since = datetime.now(UTC) - timedelta(hours=24)
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT entity_id
            FROM sync_log
            WHERE source = 'transfermarkt'
              AND entity_type = 'player_valuation'
              AND status = 'ok'
              AND finished_at >= %s
              AND entity_id IS NOT NULL
            """,
            (since,),
        ).fetchall()
    return {str(row["entity_id"]) for row in rows}


@app.command()
def import_values(
    fetch_date: Annotated[
        str | None,
        typer.Option(help="Valuation date YYYY-MM-DD. Defaults to today UTC."),
    ] = None,
    limit: Annotated[int | None, typer.Option(help="Optional max players for smoke tests.")] = None,
    sleep_seconds: Annotated[
        float,
        typer.Option(help="Rate limit between successful or failed player fetches."),
    ] = 5.0,
    resume: Annotated[
        bool,
        typer.Option(help="Skip players processed successfully in sync_log during the last 24h."),
    ] = False,
) -> None:
    """Fetch current Transfermarkt profile market values for players with id_transfermarkt."""
    valuation_date = (
        datetime.strptime(fetch_date, "%Y-%m-%d").date()
        if fetch_date
        else datetime.now(UTC).date()
    )
    imported = 0
    failed = 0
    skipped = 0
    with connect() as conn:
        players = conn.execute(
            """
            SELECT id, name, id_transfermarkt
            FROM players
            WHERE id_transfermarkt IS NOT NULL
            ORDER BY name
            LIMIT COALESCE(%s, 2147483647)
            """,
            (limit,),
        ).fetchall()

    if resume:
        completed_ids = successful_player_ids_last_24h()
        before = len(players)
        players = [player for player in players if str(player["id"]) not in completed_ids]
        skipped = before - len(players)
        typer.echo(f"Resume enabled: skipped {skipped} players already ok in the last 24h")

    total = len(players)
    started_at = time.monotonic()
    last_ok: tuple[str, int] | None = None

    for offset in range(0, total, BATCH_SIZE):
        batch = players[offset : offset + BATCH_SIZE]
        with connect() as conn:
            batch_sync_id = begin_sync_log(
                conn,
                source="transfermarkt",
                entity_type="player_valuation_batch",
                entity_id=valuation_date.isoformat(),
            )
            batch_imported = 0
            batch_failed = 0
            for player in batch:
                sync_id = begin_sync_log(
                    conn,
                    source="transfermarkt",
                    entity_type="player_valuation",
                    entity_id=str(player["id"]),
                )
                processed = imported + failed + 1
                try:
                    value_eur = fetch_transfermarkt_market_value(player["id_transfermarkt"])
                    conn.execute(
                        """
                        INSERT INTO player_valuations (
                          player_id, value_eur, date, source, fetched_at
                        )
                        VALUES (%s, %s, %s, 'transfermarkt', now())
                        ON CONFLICT (player_id, source, date) DO UPDATE SET
                          value_eur = EXCLUDED.value_eur,
                          fetched_at = EXCLUDED.fetched_at
                        """,
                        (player["id"], value_eur, valuation_date),
                    )
                    finish_sync_log(conn, sync_id, "ok", 1)
                    imported += 1
                    batch_imported += 1
                    last_ok = (player["name"], value_eur)
                    typer.echo(f"{player['name']}: EUR {value_eur:,}")
                except Exception as exc:
                    finish_sync_log(conn, sync_id, "error", 0, str(exc))
                    failed += 1
                    batch_failed += 1
                    typer.echo(f"{player['name']}: error {exc}", err=True)
                time.sleep(sleep_seconds)

            processed = imported + failed
            progress_msg = (
                log_progress(processed, total, last_ok[0], last_ok[1], started_at)
                if last_ok
                else f"[{processed}/{total}] OK | last: none | rate: 0.0s/player | eta: 0min"
            )
            try:
                finish_sync_log(
                    conn,
                    batch_sync_id,
                    "ok" if batch_failed == 0 else "error",
                    batch_imported,
                    None if batch_failed == 0 else f"{batch_failed} player errors in batch",
                )
            finally:
                typer.echo(progress_msg)

    duration = time.monotonic() - started_at
    typer.echo(
        "Transfermarkt values summary: "
        f"ok={imported}, error={failed}, skipped={skipped}, duration={format_duration(duration)}"
    )
