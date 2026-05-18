CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS leagues (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  slug TEXT UNIQUE NOT NULL,
  name TEXT NOT NULL,
  country TEXT NOT NULL,
  reep_id TEXT UNIQUE,
  qid_wikidata TEXT UNIQUE,
  id_fbref TEXT UNIQUE,
  id_transfermarkt TEXT UNIQUE,
  id_understat TEXT UNIQUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS teams (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  reep_id TEXT UNIQUE NOT NULL,
  qid_wikidata TEXT UNIQUE,
  id_fbref TEXT,
  id_transfermarkt TEXT,
  id_understat TEXT,
  id_sofascore TEXT,
  name TEXT NOT NULL,
  country TEXT,
  current_league_id UUID REFERENCES leagues(id),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS reep_people (
  reep_id TEXT PRIMARY KEY,
  qid_wikidata TEXT,
  entity_type TEXT NOT NULL CHECK (entity_type IN ('player', 'coach')),
  name TEXT NOT NULL,
  birth_date DATE,
  nationality TEXT,
  position TEXT,
  id_fbref TEXT,
  id_transfermarkt TEXT,
  id_understat TEXT,
  id_sofascore TEXT,
  raw JSONB NOT NULL,
  imported_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_reep_people_qid ON reep_people(qid_wikidata);
CREATE INDEX IF NOT EXISTS idx_reep_people_fbref ON reep_people(id_fbref);
CREATE INDEX IF NOT EXISTS idx_reep_people_transfermarkt ON reep_people(id_transfermarkt);

CREATE TABLE IF NOT EXISTS players (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  reep_id TEXT UNIQUE NOT NULL,
  qid_wikidata TEXT UNIQUE NOT NULL,
  id_fbref TEXT UNIQUE,
  id_transfermarkt TEXT UNIQUE,
  id_understat TEXT UNIQUE,
  id_sofascore TEXT UNIQUE,
  name TEXT NOT NULL,
  birth_date DATE,
  nationality TEXT,
  position TEXT CHECK (position IN ('GK', 'DEF', 'MID', 'FWD') OR position IS NULL),
  position_detail TEXT,
  current_team_id UUID REFERENCES teams(id),
  current_league_id UUID REFERENCES leagues(id),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_players_current_team ON players(current_team_id);
CREATE INDEX IF NOT EXISTS idx_players_current_league ON players(current_league_id);
CREATE INDEX IF NOT EXISTS idx_players_position ON players(position);
CREATE INDEX IF NOT EXISTS idx_teams_fbref ON teams(id_fbref);
CREATE INDEX IF NOT EXISTS idx_teams_transfermarkt ON teams(id_transfermarkt);
CREATE INDEX IF NOT EXISTS idx_teams_understat ON teams(id_understat);

CREATE TABLE IF NOT EXISTS roster_entries (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  season TEXT NOT NULL,
  source TEXT NOT NULL CHECK (source IN ('fbref', 'transfermarkt', 'understat', 'sofascore')),
  league_id UUID NOT NULL REFERENCES leagues(id),
  team_id UUID NOT NULL REFERENCES teams(id),
  player_id UUID REFERENCES players(id),
  reep_id TEXT REFERENCES reep_people(reep_id),
  qid_wikidata TEXT,
  source_player_id TEXT NOT NULL,
  source_team_id TEXT,
  player_name TEXT NOT NULL,
  position_detail TEXT,
  raw JSONB NOT NULL DEFAULT '{}'::jsonb,
  fetched_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE(season, source, league_id, source_player_id)
);

CREATE INDEX IF NOT EXISTS idx_roster_entries_lookup
  ON roster_entries(season, source, league_id, team_id);
CREATE INDEX IF NOT EXISTS idx_roster_entries_unresolved
  ON roster_entries(season, source, league_id)
  WHERE player_id IS NULL;

CREATE TABLE IF NOT EXISTS player_stats (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  player_id UUID NOT NULL REFERENCES players(id),
  season TEXT NOT NULL,
  source TEXT NOT NULL CHECK (source IN ('fbref', 'transfermarkt', 'understat')),
  league_id UUID REFERENCES leagues(id),
  goals INT,
  assists INT,
  minutes INT,
  xg NUMERIC,
  xa NUMERIC,
  metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
  metrics_normalized JSONB NOT NULL DEFAULT '{}'::jsonb,
  fetched_at TIMESTAMPTZ NOT NULL,
  UNIQUE(player_id, season, source, league_id, fetched_at)
);

CREATE INDEX IF NOT EXISTS idx_player_stats_lookup
  ON player_stats(player_id, season, source, league_id, fetched_at DESC);
CREATE INDEX IF NOT EXISTS idx_player_stats_source_season_fetched
  ON player_stats(source, season, fetched_at DESC);
CREATE INDEX IF NOT EXISTS idx_player_stats_metrics_gin ON player_stats USING GIN(metrics);
CREATE INDEX IF NOT EXISTS idx_player_stats_metrics_normalized_gin
  ON player_stats USING GIN(metrics_normalized);

CREATE TABLE IF NOT EXISTS player_valuations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  player_id UUID NOT NULL REFERENCES players(id),
  value_eur BIGINT NOT NULL CHECK (value_eur >= 0),
  date DATE NOT NULL,
  source TEXT NOT NULL DEFAULT 'transfermarkt' CHECK (source IN ('transfermarkt')),
  fetched_at TIMESTAMPTZ NOT NULL,
  UNIQUE(player_id, source, date)
);

CREATE INDEX IF NOT EXISTS idx_player_valuations_lookup
  ON player_valuations(player_id, date DESC);

CREATE TABLE IF NOT EXISTS user_templates (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID,
  name TEXT NOT NULL,
  description TEXT,
  position TEXT CHECK (position IN ('GK', 'DEF', 'MID', 'FWD') OR position IS NULL),
  weights JSONB NOT NULL,
  filters JSONB NOT NULL DEFAULT '{}'::jsonb,
  is_public BOOLEAN NOT NULL DEFAULT FALSE,
  is_curated BOOLEAN NOT NULL DEFAULT FALSE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_user_templates_user ON user_templates(user_id);
CREATE TABLE IF NOT EXISTS computed_values (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  player_id UUID NOT NULL REFERENCES players(id),
  template_id UUID NOT NULL REFERENCES user_templates(id),
  season TEXT NOT NULL,
  value NUMERIC NOT NULL CHECK (value >= 0 AND value <= 100),
  computed_at TIMESTAMPTZ NOT NULL,
  UNIQUE(player_id, template_id, season)
);

CREATE INDEX IF NOT EXISTS idx_computed_values_ranking
  ON computed_values(template_id, season, value DESC);
CREATE INDEX IF NOT EXISTS idx_computed_values_freshness
  ON computed_values(template_id, season, computed_at);

CREATE TABLE IF NOT EXISTS sync_log (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  source TEXT NOT NULL CHECK (
    source IN ('fbref', 'transfermarkt', 'reep', 'understat', 'sofascore', 'api_football', 'sportmonks')
  ),
  entity_type TEXT NOT NULL,
  entity_id TEXT,
  status TEXT NOT NULL CHECK (status IN ('running', 'ok', 'error', 'skipped')),
  started_at TIMESTAMPTZ NOT NULL,
  finished_at TIMESTAMPTZ,
  error_msg TEXT,
  rows_affected INT,
  CONSTRAINT sync_log_finished_for_terminal_status CHECK (
    (status = 'running' AND finished_at IS NULL)
    OR (status <> 'running' AND finished_at IS NOT NULL)
  )
);

CREATE INDEX IF NOT EXISTS idx_sync_log_incremental
  ON sync_log(source, entity_type, entity_id, status, finished_at DESC);

ALTER TABLE leagues ADD COLUMN IF NOT EXISTS id_understat TEXT UNIQUE;
ALTER TABLE teams ADD COLUMN IF NOT EXISTS id_understat TEXT;
ALTER TABLE teams ADD COLUMN IF NOT EXISTS id_sofascore TEXT;
ALTER TABLE reep_people ADD COLUMN IF NOT EXISTS id_understat TEXT;
ALTER TABLE players ADD COLUMN IF NOT EXISTS id_understat TEXT UNIQUE;
ALTER TABLE user_templates ADD COLUMN IF NOT EXISTS description TEXT;
ALTER TABLE user_templates ADD COLUMN IF NOT EXISTS filters JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE user_templates ADD COLUMN IF NOT EXISTS is_curated BOOLEAN NOT NULL DEFAULT FALSE;
CREATE INDEX IF NOT EXISTS idx_reep_people_understat ON reep_people(id_understat);
CREATE INDEX IF NOT EXISTS idx_teams_fbref ON teams(id_fbref);
CREATE INDEX IF NOT EXISTS idx_teams_transfermarkt ON teams(id_transfermarkt);
CREATE INDEX IF NOT EXISTS idx_teams_understat ON teams(id_understat);
CREATE INDEX IF NOT EXISTS idx_user_templates_curated ON user_templates(is_curated, is_public);
CREATE INDEX IF NOT EXISTS idx_teams_sofascore ON teams(id_sofascore);

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'teams_id_fbref_key') THEN
    ALTER TABLE teams DROP CONSTRAINT teams_id_fbref_key;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'teams_id_transfermarkt_key') THEN
    ALTER TABLE teams DROP CONSTRAINT teams_id_transfermarkt_key;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'teams_id_understat_key') THEN
    ALTER TABLE teams DROP CONSTRAINT teams_id_understat_key;
  END IF;

  IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'player_stats_source_check') THEN
    ALTER TABLE player_stats DROP CONSTRAINT player_stats_source_check;
  END IF;
  ALTER TABLE player_stats
    ADD CONSTRAINT player_stats_source_check
    CHECK (source IN ('fbref', 'transfermarkt', 'understat', 'sofascore'));

  IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'roster_entries_source_check') THEN
    ALTER TABLE roster_entries DROP CONSTRAINT roster_entries_source_check;
  END IF;
  ALTER TABLE roster_entries
    ADD CONSTRAINT roster_entries_source_check
    CHECK (source IN ('fbref', 'transfermarkt', 'understat'));

  IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'sync_log_source_check') THEN
    ALTER TABLE sync_log DROP CONSTRAINT sync_log_source_check;
  END IF;
  ALTER TABLE sync_log
    ADD CONSTRAINT sync_log_source_check
    CHECK (
      source IN ('fbref', 'transfermarkt', 'reep', 'understat', 'sofascore', 'api_football', 'sportmonks')
    );
END $$;

CREATE OR REPLACE FUNCTION prevent_player_stats_update()
RETURNS trigger AS $$
BEGIN
  IF NEW.player_id = OLD.player_id
    AND NEW.season = OLD.season
    AND NEW.source = OLD.source
    AND NEW.league_id IS NOT DISTINCT FROM OLD.league_id
    AND NEW.goals IS NOT DISTINCT FROM OLD.goals
    AND NEW.assists IS NOT DISTINCT FROM OLD.assists
    AND NEW.minutes IS NOT DISTINCT FROM OLD.minutes
    AND NEW.xg IS NOT DISTINCT FROM OLD.xg
    AND NEW.xa IS NOT DISTINCT FROM OLD.xa
    AND NEW.metrics IS NOT DISTINCT FROM OLD.metrics
    AND NEW.fetched_at = OLD.fetched_at
    AND NEW.metrics_normalized IS DISTINCT FROM OLD.metrics_normalized THEN
    RETURN NEW;
  END IF;
  RAISE EXCEPTION 'player_stats is append-only; insert a new fetched_at snapshot instead';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_prevent_player_stats_update ON player_stats;
CREATE TRIGGER trg_prevent_player_stats_update
BEFORE UPDATE ON player_stats
FOR EACH ROW EXECUTE FUNCTION prevent_player_stats_update();

CREATE OR REPLACE FUNCTION prevent_player_stats_delete()
RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'player_stats is append-only and cannot be deleted';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_prevent_player_stats_delete ON player_stats;
CREATE TRIGGER trg_prevent_player_stats_delete
BEFORE DELETE ON player_stats
FOR EACH ROW EXECUTE FUNCTION prevent_player_stats_delete();
