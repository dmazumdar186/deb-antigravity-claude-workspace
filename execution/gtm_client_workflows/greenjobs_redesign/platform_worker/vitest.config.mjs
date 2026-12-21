// Local-only Workers test config. Every binding resolves to local miniflare state:
// remoteBindings is false, so nothing reaches production D1 / R2 / Durable Objects.
// State is not persisted to disk by this config (no .tmp/ or wrangler state path is set);
// each run starts from the base schema and uses per-run synthetic keys.
import { randomBytes } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { cloudflareTest, readD1Migrations } from '@cloudflare/vitest-plugin';
import { defineConfig } from 'vitest/config';

const SCHEMA = fileURLToPath(
  new URL('../../../../deliverables/greenjobs_migration_2026-11-06/build/d1/schema.sql', import.meta.url),
);
const MIGRATIONS = fileURLToPath(
  new URL('../../../../deliverables/greenjobs_migration_2026-11-06/build/d1/migrations', import.meta.url),
);

export default defineConfig(async () => ({
  plugins: [
    cloudflareTest({
      remoteBindings: false,
      wrangler: { configPath: fileURLToPath(new URL('./wrangler.toml', import.meta.url)) },
      miniflare: {
        bindings: {
          // The protected-route test needs the accounts router enabled; production keeps it "0".
          ACCOUNTS_ENABLED: '1',
          // Synthetic Access staff configuration for the staff-positive suite (test/staff_positive.test.mjs).
          // The team domain is a reserved .invalid name; its JWKS is served by a fetch stub in that test only.
          ACCESS_TEAM_DOMAIN: 'staff-test.example.invalid',
          ACCESS_AUD: 'staff-test-aud-0001',
          STAFF_EMAILS: 'staff.test@example.invalid',
          // Per-run synthetic account signing key (generated here, never stored). Without it every account route answers 503.
          ACCOUNT_SIGNING_KEY: randomBytes(32).toString('hex'),
          TEST_SCHEMA_SQL: readFileSync(SCHEMA, 'utf8'),
          TEST_MIGRATIONS: await readD1Migrations(MIGRATIONS),
        },
      },
    }),
  ],
  test: {
    include: ['test/**/*.test.mjs'],
    setupFiles: ['test/setup.mjs'],
    testTimeout: 20000,
  },
}));
