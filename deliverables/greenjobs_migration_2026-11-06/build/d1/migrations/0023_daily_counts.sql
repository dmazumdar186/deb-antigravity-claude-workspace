-- 0023: daily view and click totals per job and per advert (client, 3 Dec 2026: "how can we get stats for clients
-- with how many views and clicks they had on jobs"). Additive only, every statement IF NOT EXISTS: safe to run twice,
-- and safe on the staging database, which already has this same table from an earlier unreleased build.
--   daily_counts: one row per day + board + kind + thing counted. kind = view | apply_click (ref = the job id),
--     ad_click (ref = the advert id; tag = the advertiser's name slug). Totals only: no visitor, address, browser or
--     cookie is ever stored. Until this table exists the Worker counts nothing per day and everything else works.
-- Down: ../migrations_down/0023_daily_counts.down.sql (kept outside migrations/ so wrangler never applies it).
CREATE TABLE IF NOT EXISTS daily_counts (
  day    TEXT NOT NULL CHECK (day GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
  site   TEXT NOT NULL CHECK (site IN ('ie','uk')),
  kind   TEXT NOT NULL CHECK (kind IN ('view','apply_click','ad_click')),
  ref    TEXT NOT NULL CHECK (length(ref) BETWEEN 1 AND 200),
  tag    TEXT NOT NULL DEFAULT '' CHECK (length(tag) <= 120),
  n      INTEGER NOT NULL DEFAULT 0 CHECK (n >= 0),
  PRIMARY KEY (day, site, kind, ref)
) STRICT;
CREATE INDEX IF NOT EXISTS daily_counts_ref ON daily_counts (kind, ref, day);
CREATE INDEX IF NOT EXISTS daily_counts_tag ON daily_counts (kind, tag, day);
