# Phase 1 MVP — Gaps & Next Sprint Plan

_Estado: 2026-05-20. Revisión post-auditoría del repo._

---

## Estado actual (verificado)

| Check | Estado |
|---|---|
| Tests backend (34) | ✅ todos pasan |
| Ruff lint | ✅ limpio |
| Frontend build (tsc + vite) | ✅ 233 kB JS, 30 kB CSS |
| ESLint frontend | ✅ sin warnings |
| API `/health` y `/ready` | ✅ OK |
| API `/seasons` | ✅ `["2025-26","2024-25","2023-24"]` |
| API `/players/count` | ✅ 2 611 jugadores |
| API `/rankings/preview` en contenedor live | ❌ **FALTA** (imagen 2 semanas antigua) |
| `vite_index_html` en Docker | ⚠️ path `parents[4]` → `/` (fallback minimal) |

---

## Bugs corregidos en esta PR (`chore/openmercat-hardening`)

| # | Descripción | Archivo |
|---|---|---|
| 1 | `uvicorn openmercat.main:app` → `openmercat.api.main:app` en README | `README.md` |
| 2 | `PUBLIC_BASE_URL` no estaba en `.env.example` → OG share-pages rotas en local | `.env.example` |
| 3 | `public_base_url` default `"https://openmercat"` (dominio inválido) → `http://localhost:8000` | `settings.py` |
| 4 | `FRONTEND_DIST_PATH` env var + cálculo de path en `vite_index_html` hardcoded a `parents[4]` (falla en Docker) | `settings.py`, `api/main.py` |
| 5 | `bench_api.sh` default port 8001 → 8000 | `scripts/bench_api.sh` |
| 6 | Dockerfile sin HEALTHCHECK | `backend/Dockerfile` |
| 7 | Sin Makefile para tareas comunes | `Makefile` (nuevo) |

---

## Cuello de botella #1 — Contenedor Docker desactualizado

**Problema**: el contenedor `openmercat-api-1` se construyó hace 2 semanas y no incluye el endpoint `/rankings/preview` ni ningún cambio posterior. El frontend llama a `/api/rankings/preview` y recibe 404.

**Fix inmediato** (no requiere PR, ejecutar en terminal):

```bash
make rebuild
# o equivalente:
docker compose -f docker-compose.yml -f docker-compose.local.yml up -d --build api
```

**Verificar**:
```bash
make api-smoke
# Debe imprimir 3 jugadores FWD con sus puntuaciones
```

---

## Cuello de botella #2 — El frontend no se sirve desde el contenedor API

La función `vite_index_html()` (rutas `/t/<id>` y `/p/<id>`) necesita el build del frontend dentro del contenedor o vía `FRONTEND_DIST_PATH`. En el setup actual de Docker sólo el backend se copia.

**Opciones (de menor a mayor complejidad):**

### Opción A — Multi-stage Dockerfile (recomendada para producción)
```dockerfile
# Stage 1: build frontend
FROM node:20-slim AS frontend-build
WORKDIR /app
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: API
FROM python:3.12-slim
WORKDIR /app
COPY backend/pyproject.toml ./
COPY backend/src ./src
COPY backend/migrations ./migrations
COPY --from=frontend-build /app/dist ./frontend/dist
ENV FRONTEND_DIST_PATH=/app/frontend/dist
RUN pip install --no-cache-dir .
EXPOSE 8000
CMD ["uvicorn", "openmercat.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

### Opción B — Servir frontend con Caddy (recomendada para Fase 1 local)
Caddy sirve `frontend/dist/` como estático en `/` y proxifica `/api/*` al puerto 8000.
Ver `docs/ops/local-to-public.md` para el esquema.

### Opción C — Parche temporal (dev local)
```bash
# En local con venv activo, la ruta relativa ya funciona
cd backend && uvicorn openmercat.api.main:app --reload
```

---

## Cuello de botella #3 — Sin backup automatizado

`docs/ops/local-to-public.md` menciona pg_dump nightly pero no hay script ni cron.

**Acción inmediata** (antes de cualquier tráfico real):
```bash
# Hacer backup manual ahora
make db-backup

# Automatizar (crontab -e):
0 3 * * * cd /home/david/projects/openmercat && make db-backup >> data/backups/cron.log 2>&1
```

---

## Siguientes 3 pasos de Sprint (en orden de valor)

### Paso 1 — Rebuild Docker y verificar `/rankings/preview` en vivo
```bash
make rebuild
make api-smoke
# Si api-smoke imprime 3 jugadores: ✅ done
```
**Tiempo estimado**: 5 minutos.

### Paso 2 — Multi-stage Dockerfile para producción
Implementar Opción A de arriba para que `/t/<id>` sirva el SPA completo en Docker.
Bloquea: compartir links de plantillas en producción que funcionen para no-crawlers.
**Tiempo estimado**: 2 horas.

### Paso 3 — Player comparison endpoint en API + UI
La UI ya tiene panel de comparación de hasta 4 jugadores pero el endpoint
`/players/bulk` (batch fetch por lista de IDs) no existe; el frontend hace
múltiples llamadas a `/rankings/preview` filtradas por nombre.
Añadir `POST /players/compare` con body `{"ids": [...], "template_id": "...", "season": "..."}`.
**Tiempo estimado**: 3-4 horas backend + test + frontend integration.

---

## Deuda técnica registrada

| Prioridad | Item |
|---|---|
| Alta | Rebuild Docker container (bloquea frontend en prod) |
| Alta | Multi-stage Dockerfile / Caddy frontend serve |
| Media | Backup nightly cron |
| Media | `POST /players/compare` bulk endpoint |
| Baja | mypy / strict typing en backend |
| Baja | E2E smoke test con Playwright |
| Baja | ADR-0003: estrategia de despliegue público |
