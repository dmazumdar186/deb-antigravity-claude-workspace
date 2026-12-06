-- 0015: staff sign-in fallback IdP (platform_worker/src/staff_idp.js, P0 4 Dec 2026).
-- One row per sign-in attempt. Only hashes are stored: id_hash = sha256 of the flow id, code_hash = HMAC of the
-- 6-digit code, auth_code_hash = sha256 of the one-time authorization code. email is NULL for a decoy flow (an
-- address not on STAFF_EMAILS: nothing is sent and the typed address is not kept). Rows are deleted a day after expiry.
-- Down: ../migrations_down/0015_staff_idp.down.sql (kept outside migrations/ so wrangler never applies it).
CREATE TABLE IF NOT EXISTS staff_idp_flows (
  id_hash TEXT PRIMARY KEY,
  email TEXT,
  code_hash TEXT,
  client_id TEXT NOT NULL,
  redirect_uri TEXT NOT NULL,
  state TEXT NOT NULL,
  nonce TEXT,
  code_challenge TEXT,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'verified', 'redeemed', 'burned')),
  auth_code_hash TEXT,
  auth_expires_at TEXT
);
CREATE INDEX IF NOT EXISTS staff_idp_flows_auth ON staff_idp_flows (auth_code_hash);
CREATE INDEX IF NOT EXISTS staff_idp_flows_expires ON staff_idp_flows (expires_at);
