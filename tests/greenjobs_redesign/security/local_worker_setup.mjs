// Writes the isolated local config that the tenant-isolation suite runs against (wrangler dev --local, port 8787).
// Generated into .tmp/security_qa (gitignored). Secrets are fixed placeholders, never real keys; no value is printed.
// Three rewrites of the platform wrangler.toml top-level section:
//   1. main -> an entry shim (finding F1: the named FALLBACK_HEADER export stops workerd starting in dev);
//   2. HOST_SITE_MAP -> "localhost" => ie (the harness talks to localhost:8787; a port-less key is what matches);
//   3. D1 database_id -> a local UUID, plus migrations_dir (the top-level binding has none).
// Usage: node tests/greenjobs_redesign/security/local_worker_setup.mjs
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, '../../..');
const WORKER = path.join(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/platform_worker');
const QA = path.join(REPO, '.tmp', 'security_qa');
const MIGRATIONS = path.join(REPO, 'deliverables/greenjobs_migration_2026-11-06/build/d1/migrations');

mkdirSync(QA, { recursive: true });

const srcToml = readFileSync(path.join(WORKER, 'wrangler.toml'), 'utf8');
const topLevel = srcToml.split('\n');
const firstEnv = topLevel.findIndex((l) => l.startsWith('[env.'));
const top = (firstEnv === -1 ? topLevel : topLevel.slice(0, firstEnv)).join('\n');

const rewrites = [
  [/^main = .*$/m, `main = ${JSON.stringify(path.join(QA, 'entry.js'))}`],
  [/^HOST_SITE_MAP = .*$/m, `HOST_SITE_MAP = '{"localhost":"ie"}'`],
  // The harness seeds CV bytes with `r2 object put` into this bucket; the Worker must bind the same name.
  [/^bucket_name = "greenjobs-cvs"$/m, 'bucket_name = "greenjobs-cvs-security-qa-local"'],
  [/^database_id = "REPLACE_WITH_D1_ID"$/m,
    `database_id = "00000000-0000-4000-8000-000000000000"\nmigrations_dir = ${JSON.stringify(MIGRATIONS)}`],
];
let toml = top;
for (const [re, to] of rewrites) {
  if (!re.test(toml)) throw new Error(`wrangler.toml rewrite target not found: ${re}`);
  toml = toml.replace(re, to);
}
writeFileSync(path.join(QA, 'wrangler.toml'), toml + '\n');

writeFileSync(path.join(QA, 'entry.js'), [
  '// Dev-only entry shim (finding F1): re-exports the product default handler and RateCounter only.',
  `export { default } from ${JSON.stringify(path.join(WORKER, 'src/index.js'))};`,
  `export { RateCounter } from ${JSON.stringify(path.join(WORKER, 'src/rate_counter.js'))};`,
  '',
].join('\n'));

// Placeholder secrets for a local-only run. Never real keys.
writeFileSync(path.join(QA, '.dev.vars'), [
  'ACCOUNT_SIGNING_KEY=local-placeholder-account-signing-key-0000000000000000',
  'BUILD_TOKEN=local-placeholder-build-token-0000000000000000',
  'LIST_MAIL_SIGNING_KEY=local-placeholder-list-mail-key-0000000000000000',
  'ACCOUNTS_ENABLED=1',
  'EMPLOYER_POSTING_ENABLED=1',
  'DRY_RUN=1',
  'MAIL_PROVIDER=none',
  '',
].join('\n'));

console.log(`wrote ${path.relative(REPO, path.join(QA, 'wrangler.toml'))}, entry.js, .dev.vars`);
