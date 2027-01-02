-- Down for 0023: drops the daily totals (they cannot be rebuilt: export the table first). The Worker keeps working
-- without it: job pages, apply links and adverts open as before, and the staff report says there are no figures yet.
DROP INDEX IF EXISTS daily_counts_tag;
DROP INDEX IF EXISTS daily_counts_ref;
DROP TABLE IF EXISTS daily_counts;
