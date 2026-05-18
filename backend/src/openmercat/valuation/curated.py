from __future__ import annotations

from dataclasses import dataclass, field

from psycopg.types.json import Jsonb

from openmercat.valuation.engine import ensure_template_values

CURATED_SEASON = "2025-26"


@dataclass(frozen=True)
class CuratedTemplate:
    id: str
    name: str
    description: str
    position: str | None
    weights: dict[str, float]
    filters: dict[str, int] = field(default_factory=dict)


CURATED_TEMPLATES = [
    CuratedTemplate(
        id="11111111-1111-4111-8111-111111111111",
        name="El ojo de Cholo",
        description=(
            "Defensa, intensidad y minutos. El que pondera quien Simeone querria "
            "en su plantilla."
        ),
        position="DEF",
        weights={
            "minutes": 0.35,
            "xg_buildup": 0.25,
            "xg_chain": 0.2,
            "key_passes": 0.1,
            "assists": 0.1,
        },
    ),
    CuratedTemplate(
        id="22222222-2222-4222-8222-222222222222",
        name="Cazatalentos joven",
        description=(
            "Bajo perfil de edad, alto rendimiento por minuto. Para encontrar "
            "la proxima venta."
        ),
        position=None,
        weights={"xg": 0.25, "xa": 0.2, "npxg": 0.2, "key_passes": 0.15, "minutes": 0.2},
        filters={"max_age": 23},
    ),
    CuratedTemplate(
        id="33333333-3333-4333-8333-333333333333",
        name="El sospechoso habitual",
        description="Goles, xG y mas goles. El delantero clasico que no engana a nadie.",
        position="FWD",
        weights={"xg": 0.4, "goals": 0.3, "npxg": 0.2, "shots": 0.1},
    ),
    CuratedTemplate(
        id="44444444-4444-4444-8444-444444444444",
        name="Generador silencioso",
        description="El que crea sin que se note. xA, xGChain y pases clave por encima del ruido.",
        position="MID",
        weights={"xa": 0.35, "xg_chain": 0.3, "xg_buildup": 0.2, "key_passes": 0.15},
    ),
    CuratedTemplate(
        id="55555555-5555-4555-8555-555555555555",
        name="Muralla con pies",
        description="Porteros que paran, salen jugando y mantienen porterias a cero.",
        position="GK",
        weights={
            "save_percent": 0.3,
            "goals_prevented": 0.3,
            "clean_sheets": 0.2,
            "rating": 0.1,
            "minutes": 0.1,
        },
    ),
    CuratedTemplate(
        id="66666666-6666-4666-8666-666666666666",
        name="El nueve falso",
        description="Pondera lo que define a un mediapunta moderno disfrazado de delantero.",
        position="FWD",
        weights={"xa": 0.3, "xg": 0.25, "key_passes": 0.2, "xg_chain": 0.15, "assists": 0.1},
    ),
]


def curated_template_needs_upsert(template: CuratedTemplate, row: dict | None) -> bool:
    if row is None:
        return True
    return (
        row["name"] != template.name
        or row["description"] != template.description
        or row["position"] != template.position
        or row["weights"] != template.weights
        or row["filters"] != template.filters
        or row["is_public"] is not True
        or row["is_curated"] is not True
    )


def upsert_curated_template(conn, template: CuratedTemplate) -> None:
    conn.execute(
        """
        INSERT INTO user_templates (
          id, name, description, position, weights, filters, is_public, is_curated,
          created_at, updated_at
        )
        VALUES (%s, %s, %s, %s, %s, %s, true, true, now(), now())
        ON CONFLICT (id) DO UPDATE SET
          name = EXCLUDED.name,
          description = EXCLUDED.description,
          position = EXCLUDED.position,
          weights = EXCLUDED.weights,
          filters = EXCLUDED.filters,
          is_public = true,
          is_curated = true,
          updated_at = now()
        """,
        (
            template.id,
            template.name,
            template.description,
            template.position,
            Jsonb(template.weights),
            Jsonb(template.filters),
        ),
    )


def ensure_curated_templates(conn, season: str = CURATED_SEASON) -> None:
    existing = {
        str(row["id"]): row
        for row in conn.execute(
            """
            SELECT id, name, description, position, weights, filters, is_public, is_curated
            FROM user_templates
            WHERE id = ANY(%s::uuid[])
            """,
            ([template.id for template in CURATED_TEMPLATES],),
        ).fetchall()
    }
    for template in CURATED_TEMPLATES:
        if curated_template_needs_upsert(template, existing.get(template.id)):
            upsert_curated_template(conn, template)
        ensure_template_values(
            conn,
            template_id=template.id,
            season=season,
            position=template.position,
            league_slug=None,
            weights=template.weights,
            filters=template.filters,
        )
