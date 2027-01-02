-- Down for 0022: drops the automatic-closure marker table; jobs keep their status (closed rows stay closed).
DROP TABLE IF EXISTS job_auto_closures;
