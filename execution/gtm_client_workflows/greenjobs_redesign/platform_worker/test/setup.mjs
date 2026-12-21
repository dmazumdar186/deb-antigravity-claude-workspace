// Builds the local test database the way the offline harness does: base schema first, then the
// real D1 migrations. Each statement runs in one batch; the schema has no triggers.
import { applyD1Migrations, env } from 'cloudflare:test';

const statements = env.TEST_SCHEMA_SQL.split(/;\s*$/m)
  .map((s) => s.trim())
  .filter((s) => s.replace(/--[^\n]*/g, '').trim().length > 0);
await env.DB.batch(statements.map((s) => env.DB.prepare(s)));
await applyD1Migrations(env.DB, env.TEST_MIGRATIONS);
