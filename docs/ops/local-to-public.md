# Local Public Deployment Path

OpenMercat can start on this machine, but the app should be shaped as if it will move.

## Current Local Shape

- PostgreSQL runs in Docker through `docker-compose.yml`.
- The API runs as a container on port `8000`.
- Public exposure should be done through a reverse proxy in front of the API, not by exposing Uvicorn directly.

## First Public Setup On This Machine

Recommended minimum:

- Caddy or nginx terminates HTTPS on ports `80` and `443`.
- Reverse proxy forwards only `/api/*` to `127.0.0.1:8000` once the frontend exists.
- Postgres is not exposed publicly.
- Backups are mandatory before real users: nightly `pg_dump` to a directory outside the Docker volume.
- Scrapers run as separate one-shot jobs or cron commands, not inside the web API process.

## Move-Out Path If Traffic Grows

The first external move should not change application code:

- Keep the API Docker image.
- Move PostgreSQL to a managed Postgres service or a dedicated VPS volume.
- Put API behind a managed load balancer or Caddy/nginx on a VPS.
- Keep ingestion workers separate from request-serving containers.
- Later split frontend to static hosting/CDN when Fase 4 exists.

## Practical Guardrail

If public traffic starts affecting ingestion reliability or interactive latency, move Postgres first. The API is stateless; the database and scraper jobs are the bottlenecks that can hurt the machine.
