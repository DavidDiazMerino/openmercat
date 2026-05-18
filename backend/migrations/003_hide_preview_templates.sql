UPDATE user_templates
SET is_public = false,
    updated_at = now()
WHERE is_curated = false
  AND is_public = true
  AND name LIKE 'preview %';
