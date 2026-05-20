# OpenMercat

**"Cuanto vale realmente? Pondera tu."**

OpenMercat is an open-source football player valuation platform for the Big 5 European leagues. Instead of trusting a single number from Transfermarkt or an opaque model, you define the weights yourself — sliders per metric, position presets, shareable templates — and see a ranked list of players scored exactly the way you think the game should be measured.

> Snapshot: May 2026 · Phase 0 complete · Big 5 valuation engine running with Understat xG stats + Transfermarkt market values.

---

## What it does

- **Weight-based ranking** — drag sliders for xG, goals, assists, xA, xGChain, xGBuildup, minutes, shots, key passes, npG, npxG, save%, goals prevented, clean sheets, and rating (GK).
- **Position presets** — one-click presets for GK, DEF, MID, FWD, or ALL.
- **Market radar** — instantly surfaces undervalued, overvalued, young-trending, useful-veteran, and TM-coverage-missing players.
- **Player comparison** — side-by-side panel for up to 4 players with score, OM value, TM value, gap, and trend.
- **Confidence labels** — Alta / Media / Baja based on minutes played and data coverage.
- **Trend tracking** — multi-season score history per player.
- **Template sharing** — save a public template and share it as a URL (`/t/<id>`); anyone can fork it by moving a slider.
- **Curated templates** — admin-defined starting points per position and season.

---

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python 3.12 · FastAPI · Uvicorn |
| Database | PostgreSQL 16 |
| ORM / query | psycopg3 (raw SQL) |
| Frontend | React 19 · TypeScript · Vite 8 · Tailwind CSS 4 |
| Icons | Lucide React |
| Containerisation | Docker Compose |
| Linting | Ruff (backend) · ESLint + typescript-eslint (frontend) |

---

## Architecture

```
openmercat/
├── backend/
│   ├── src/openmercat/
│   │   ├── cli/          # CLI entry-points (import, export, normalize, migrate)
│   │   ├── scrape/       # Source adapters (Understat, Sofascore, FBref, Transfermarkt)
│   │   ├── ingest/       # DB write logic (Reep, rosters)
│   │   ├── matching/     # Fuzzy identity resolution (Understat ↔ Reep)
│   │   ├── valuation/    # Scoring engine + normalization + curated templates
│   │   └── domain/       # League definitions, shared types
│   ├── migrations/       # Idempotent SQL migrations run at startup
│   └── tests/
├── frontend/
│   └── src/
│       └── App.tsx       # Single-page React app (~1 700 lines, no external state lib)
├── docs/
│   └── decisions/        # Architectural Decision Records (ADR)
├── docker-compose.yml
└── .env.example
```

### Data pipeline

```
Reep CSV ──────────────────────────────── canonical identity (QID + provider IDs)
                                              │
Understat export ──► roster CSV ──► match_understat ──► roster_import
                  └─► stats CSV ──► understat_stats_import
                                              │
Sofascore GK export ──► sofascore_gk_import  │
                                              │
Transfermarkt scrape ──────────────────► player_valuations
                                              │
                                    normalize_stats (percentile rank per season)
                                              │
                              FastAPI /rankings/preview  (valuation engine)
                                              │
                                       React frontend
```

### Database schema (key tables)

| Table | Purpose |
|---|---|
| `leagues` | Big 5 leagues with slugs and cross-source IDs |
| `teams` | Clubs with Reep, FBref, Understat, TM, Sofascore IDs |
| `reep_people` | Raw Reep CSV import — identity crosswalk |
| `players` | Resolved canonical players (`qid_wikidata` required + unique) |
| `roster_entries` | Per-season squad membership by source |
| `player_stats` | **Append-only** xG/xA/goals/assists/minutes + JSONB metrics |
| `player_valuations` | Transfermarkt market values (date-series) |
| `user_templates` | Public + curated weight templates |
| `computed_values` | Cached per-player scores per template + season |
| `sync_log` | Audit log for every import run |

`player_stats` is enforced append-only at the database level via a trigger — re-running any importer always inserts a new `fetched_at` snapshot rather than overwriting.

---

## Quick start

### Prerequisites

- Docker + Docker Compose
- Python 3.12 (for local CLI work)
- Node 20+ (for frontend development)

### 1. Environment

```bash
cp .env.example .env
# Edit DATABASE_URL if needed (defaults work with docker-compose)
```

### 2. Start Postgres

```bash
docker compose -f docker-compose.yml -f docker-compose.local.yml up -d postgres
```

### 3. Backend (local)

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
openmercat-db migrate
```

### 4. Run the API

```bash
# Via Docker (recommended)
docker compose up --build api

# Or locally with the venv active
uvicorn openmercat.api.main:app --reload
```

Verify: `curl http://localhost:8000/health`

### 5. Frontend (dev)

```bash
cd frontend
npm install
npm run dev
# Opens at http://localhost:5173 — proxies /api to :8000
```

---

## Importing data

### Identity: Reep

Download the Reep CSVs from [github.com/withqwerty/reep](https://github.com/withqwerty/reep) or `reep download`, then:

```bash
openmercat-reep-import \
  --people-csv ../data/reep/people.csv \
  --teams-csv ../data/reep/teams.csv \
  --competitions-csv ../data/reep/competitions.csv \
  --seasons-csv ../data/reep/seasons.csv \
  --season "2025-26"
```

### Stats: Understat (preferred as of May 2026)

```bash
# 1. Export rosters and stats from Understat
openmercat-understat-export \
  --understat-season 2025 \
  --roster-csv ../data/rosters/understat-2025-26-big-five.csv \
  --stats-csv ../data/stats/understat-2025-26-big-five.csv

# 2. Resolve Understat player IDs to Reep/QID
openmercat-understat-match \
  --understat-roster-csv ../data/rosters/understat-2025-26-big-five.csv \
  --reep-people-csv /tmp/reep/data/people.csv \
  --reep-teams-csv /tmp/reep/data/teams.csv \
  --output-csv ../data/matches/understat-reep-2025-26.csv \
  --apply

# 3. Import resolved rosters
openmercat-roster-import \
  --roster-csv ../data/rosters/understat-2025-26-big-five.csv \
  --source understat \
  --season "2025-26"

# 4. Import stats
openmercat-understat-stats-import \
  --stats-csv ../data/stats/understat-2025-26-big-five.csv \
  --season "2025-26"

# 5. Normalize (percentile rank within season)
openmercat-normalize understat --season "2025-26"
```

### GK stats: Sofascore

```bash
openmercat-sofascore-gk-export \
  --sofascore-year "25/26" \
  --output-csv ../data/stats/sofascore-gk-2025-26-big-five.csv

openmercat-sofascore-gk-import \
  --stats-csv ../data/stats/sofascore-gk-2025-26-big-five.csv \
  --season "2025-26"
```

### Market values: Transfermarkt

```bash
openmercat-transfermarkt-values-import --season "2025-26"
```

### Optional: FBref rosters

FBref is no longer reliable as a primary source (Cloudflare blocking since early 2026), but can be used for roster CSVs from saved HTML:

```bash
openmercat-fbref-rosters \
  --input-html ../data/raw/fbref-big5-2025-26.html \
  --output ../data/rosters/fbref-2025-26-big-five.csv
```

---

## API reference (key endpoints)

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Health check |
| `GET` | `/seasons` | Available seasons |
| `POST` | `/rankings/preview` | Stateless valuation — returns top-N for given weights |
| `GET` | `/players` | Ranked players for a saved template |
| `GET` | `/players/{id}/history` | Multi-season score history for a player |
| `POST` | `/templates` | Save a public template |
| `GET` | `/templates` | List recent public templates |
| `GET` | `/templates/{id}` | Get template weights |
| `GET` | `/templates/curated` | Curated templates for the current season |

### Example: quick valuation preview

```bash
curl -s -X POST http://localhost:8000/rankings/preview \
  -H 'content-type: application/json' \
  -d '{
    "name": "FWD xG-heavy",
    "season": "2025-26",
    "position": "FWD",
    "weights": {"xg": 0.35, "npxg": 0.30, "goals": 0.20, "minutes": 0.15},
    "limit": 10
  }' | python3 -m json.tool
```

---

## Valuation model

1. **Normalization** — each metric is percentile-ranked within (season, source, position group). Stored in `player_stats.metrics_normalized`.
2. **Scoring** — `score = Σ weight_i × percentile_i` across all active metrics, normalised to 0–100.
3. **OM value (EUR)** — `score × league_factor × position_factor` to produce a rough market equivalent, anchored loosely to the Transfermarkt median for that position/league.
4. **Market reading** — compares OM value against Transfermarkt market value; labels the gap as Oportunidad / En precio / Caro.
5. **Confidence** — penalises players below a minutes threshold or with stale/missing data; surfaced as Alta / Media / Baja.
6. **Trend** — compares the player's score across the last two seasons in the database.

All scoring happens on the fly in the API (or is cached as `computed_values` for saved templates). The engine never writes to `player_stats` — that table is read-only after import.

---

## Data source strategy (ADR-0002)

No single low-cost source covers identity + active squads + advanced xG + market values with stable open access. The chosen roles as of May 2026:

| Source | Role |
|---|---|
| **Reep** | Canonical identity and provider-ID crosswalk (Wikidata QID anchor) |
| **Understat** | Primary performance source — Big 5 xG/xA/xGChain/xGBuildup |
| **Transfermarkt** | Market-value reference (not truth) |
| **Sofascore** | GK-specific metrics (save%, goals prevented, clean sheets, rating) |
| **FBref** | Optional; unreliable as primary since Jan 2026 Cloudflare changes |
| **StatsBomb Open** | Model validation and demos; no current Big 5 season coverage |

---

## Non-negotiables

- `players.qid_wikidata` is required and unique — no player enters the database without a Wikidata QID.
- `player_stats` is append-only enforced by a Postgres trigger — re-running importers adds snapshots, never overwrites.
- Every importer run creates a `sync_log` row and finalises it as `ok` or `error`.
- Every source must be cached or exported to intermediate CSV before DB insertion. The API never depends on live scraping.
- Big 5 leagues only in v1 (Premier League, La Liga, Serie A, Bundesliga, Ligue 1).

---

## Development

```bash
# Backend tests
cd backend
source .venv/bin/activate
pytest

# Lint
ruff check src/ tests/
ruff format src/ tests/

# Frontend type-check + lint
cd frontend
npm run build   # includes tsc
npm run lint
```

---

## Project status

This repository is a **working snapshot** from May 2026, representing the completion of Phase 0 (canonical identity + database foundation) and a functional Phase 1 valuation engine with:

- Understat Big 5 xG/xA stats (2023-24, 2024-25, 2025-26)
- Sofascore GK stats (2025-26)
- Transfermarkt market values
- FastAPI valuation engine with live preview endpoint
- React frontend with weight sliders, market radar, player comparison, and template sharing

Active development continues. Contributions, issues, and forks are welcome.

---

## License

MIT
