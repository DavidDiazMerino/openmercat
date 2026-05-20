# OpenMercat — common dev tasks
# Usage: make <target>

.PHONY: help up down rebuild logs test lint format check api-smoke bench

DOCKER_COMPOSE = docker compose -f docker-compose.yml -f docker-compose.local.yml
SEASON ?= 2025-26

help:          ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-18s %s\n", $$1, $$2}'

# ── Docker ──────────────────────────────────────────────────────────────────
up:            ## Start Postgres + API (detached)
	$(DOCKER_COMPOSE) up -d postgres api

down:          ## Stop all containers
	$(DOCKER_COMPOSE) down

rebuild:       ## Rebuild the API image and restart (required after code changes)
	$(DOCKER_COMPOSE) up -d --build api

logs:          ## Tail API logs
	$(DOCKER_COMPOSE) logs -f api

postgres-up:   ## Start only Postgres (for local backend dev)
	$(DOCKER_COMPOSE) up -d postgres

# ── Backend ─────────────────────────────────────────────────────────────────
test:          ## Run pytest
	cd backend && source .venv/bin/activate && pytest -v

lint:          ## Run ruff check
	cd backend && source .venv/bin/activate && ruff check src/ tests/

format:        ## Run ruff format
	cd backend && source .venv/bin/activate && ruff format src/ tests/

check: lint    ## lint + typecheck placeholder (add mypy here when ready)
	@echo "check OK"

# ── Frontend ─────────────────────────────────────────────────────────────────
fe-dev:        ## Start Vite dev server (proxies /api to :8000)
	cd frontend && npm run dev

fe-build:      ## Production build
	cd frontend && npm run build

fe-lint:       ## ESLint + tsc
	cd frontend && npm run lint && npm run build

# ── API smoke / bench ────────────────────────────────────────────────────────
api-smoke:     ## Quick health + readiness + preview smoke test
	@curl -sf http://localhost:8000/health | python3 -m json.tool
	@curl -sf http://localhost:8000/ready  | python3 -m json.tool
	@curl -sf http://localhost:8000/seasons | python3 -m json.tool
	@curl -sf http://localhost:8000/players/count | python3 -m json.tool
	@curl -sf -X POST http://localhost:8000/rankings/preview \
	  -H 'content-type: application/json' \
	  -d '{"name":"smoke","season":"$(SEASON)","position":"FWD","weights":{"xg":0.5,"goals":0.3,"minutes":0.2},"limit":3}' \
	  | python3 -c "import json,sys; d=json.load(sys.stdin); [print(p['name'], p['value']) for p in d]"

bench:         ## Run bench_api.sh against localhost:8000
	bash scripts/bench_api.sh

# ── Database ─────────────────────────────────────────────────────────────────
db-migrate:    ## Run pending SQL migrations (local venv)
	cd backend && source .venv/bin/activate && openmercat-db migrate

db-backup:     ## Dump Postgres to data/backups/openmercat-YYYYMMDD.sql
	@mkdir -p data/backups
	docker exec openmercat-postgres-1 \
	  pg_dump -U openmercat openmercat \
	  > data/backups/openmercat-$$(date +%Y%m%d%H%M%S).sql
	@echo "Backup written to data/backups/"
