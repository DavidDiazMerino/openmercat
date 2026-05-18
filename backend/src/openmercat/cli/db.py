from pathlib import Path

import typer

from openmercat.db import connect
from openmercat.domain.leagues import TARGET_LEAGUES

app = typer.Typer(no_args_is_help=True)


@app.callback()
def main() -> None:
    """Database management commands."""


def migrations_dir() -> Path:
    candidates = (
        Path.cwd() / "migrations",
        Path.cwd() / "backend" / "migrations",
        Path(__file__).resolve().parents[3] / "migrations",
    )
    for candidate in candidates:
        if candidate.exists():
            return candidate
    raise FileNotFoundError("Could not locate migrations directory")


@app.command()
def migrate() -> None:
    """Apply pending SQL migrations in filename order."""
    migration_files = sorted(migrations_dir().glob("*.sql"))
    with connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
              version TEXT PRIMARY KEY,
              applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )
        applied = {
            row["version"]
            for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
        }
        for migration_file in migration_files:
            version = migration_file.name
            if version in applied:
                continue
            conn.execute(migration_file.read_text(encoding="utf-8"))
            conn.execute(
                "INSERT INTO schema_migrations (version) VALUES (%s)",
                (version,),
            )
            typer.echo(f"Applied {version}")


@app.command()
def seed_target_leagues() -> None:
    """Seed the v1 big-five league rows without depending on source CSVs."""
    with connect() as conn:
        for league in TARGET_LEAGUES:
            conn.execute(
                """
                INSERT INTO leagues (slug, name, country, id_fbref, id_transfermarkt, id_understat)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (slug) DO UPDATE SET
                  name = EXCLUDED.name,
                  country = EXCLUDED.country,
                  id_fbref = EXCLUDED.id_fbref,
                  id_transfermarkt = EXCLUDED.id_transfermarkt,
                  id_understat = EXCLUDED.id_understat
                """,
                (
                    league.slug,
                    league.name,
                    league.country,
                    league.fbref_key,
                    league.transfermarkt_key,
                    league.understat_key,
                ),
            )
    typer.echo("Seeded target leagues")
