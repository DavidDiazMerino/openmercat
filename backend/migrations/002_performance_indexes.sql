CREATE INDEX IF NOT EXISTS idx_player_stats_source_season_fetched
  ON player_stats(source, season, fetched_at DESC);

CREATE INDEX IF NOT EXISTS idx_computed_values_freshness
  ON computed_values(template_id, season, computed_at);

CREATE INDEX IF NOT EXISTS idx_user_templates_public_updated
  ON user_templates(is_public, updated_at DESC);
