# 0002 - Data Source Strategy As Of May 2026

Date: 2026-05-04

## Decision

OpenMercat must use a source-adapter architecture. No single low-cost source currently covers identity, active squads, current Big 5 player stats, advanced xG metrics, and market values with stable open licensing.

## Source Roles

- Reep: canonical identity and provider ID crosswalk.
- Understat: first MVP performance source for Big 5 xG/xA/xGChain/xGBuildup because it is currently accessible and covers the target leagues.
- Transfermarkt: market-value reference and valuation history, not truth.
- FBref: optional source for basic stats or saved HTML only. It is no longer reliable as primary advanced-data source after the January 2026 Opta/Stats Perform removal and current Cloudflare blocking.
- StatsBomb Open Data: model validation and demos, not current Big 5 season coverage.
- API-Football: cheap breadth fallback, but identity and player-season-context quality must be validated before relying on it.
- Sportmonks: best low-friction paid candidate if we want standard API coverage for the 5 leagues. Current public pricing starts at roughly EUR 29/month for 5 leagues and includes player/team data; advanced xG availability must be checked for selected leagues before purchase.
- Wyscout, Opta/Stats Perform, Sportradar: enterprise tier. Do not pursue for MVP unless the project has budget or institutional backing.

## Consequence

The database now allows `understat` as a `player_stats` and `roster_entries` source, and players can store `id_understat`.

The next MVP path is:

1. Import Reep identity.
2. Export Understat Big 5 rosters and stats.
3. Promote Understat roster rows through Reep into `players`.
4. Import Understat stats into append-only `player_stats`.
5. Add Transfermarkt valuation scraping or an API-backed market-value adapter.

## Guardrail

Every source must be cached or exported to intermediate files before insertion. The app should never depend on live scraping during user requests.
