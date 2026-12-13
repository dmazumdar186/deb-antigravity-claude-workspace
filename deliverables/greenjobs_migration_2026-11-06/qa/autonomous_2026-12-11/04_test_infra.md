# Phase 4: Workers test infrastructure (`@cloudflare/vitest-plugin`)

Worktree: `/home/user/deb-antigravity-claude-workspace/.claude/worktrees/agent-a0e649791fa522f3f` (branch `worktree-agent-a0e649791fa522f3f`). Nothing committed or pushed. Package: `execution/gtm_client_workflows/greenjobs_redesign/platform_worker/`.

## Verdict

Compatible, with the plugin pinned to **1.9.0** and **vitest 5.1.2**. The newest plugin, 1.11.3, is not compatible with the pinned wrangler.

## npm evidence (checked with `npm view` on 2026-12-11)

| Package | Version | Published | Age | Dependency fact | Decision |
|---|---|---|---|---|---|
| `@cloudflare/vitest-plugin` | 1.11.3 | 2026-12-10 | < 2 weeks | pins `miniflare 5.20261208.1`; wrangler 4.166.0 pins `miniflare 5.20261119.0-beta` | Rejected: miniflare mismatch with wrangler |
| `@cloudflare/vitest-plugin` | 1.8.5 | (older) | > 2 weeks | pins `wrangler 4.165.0` and `miniflare 5.20261118.0-beta` | Rejected: would downgrade wrangler from the pinned 4.166.0 |
| `@cloudflare/vitest-plugin` | **1.9.0** | 2026-11-20 | 21 days | `miniflare 5.20261119.0-beta` (exact match); peer `vitest ^4.1.0 \|\| ^5.0.0`; `zod 4.6.6`, `esbuild 0.28.2`, `cjs-module-lexer 1.2.3` | **Chosen** |
| `vitest` | **5.1.2** | 2026-11-25 | 16 days | `engines.node ^22.12.0`; local Node is v22.23.5 | **Chosen** |

`npm install -D --save-exact @cloudflare/vitest-plugin@1.9.0 vitest@5.1.2` reported "added 37 packages, and changed 2 packages" (log: `scratchpad/npm_install_vitest.log`). Label: **verified** (install ran; plugin and vitest versions read from the lockfile).

## Changes in the worktree

| File | Change |
|---|---|
| `platform_worker/package.json` | Added `scripts.test = "vitest run"`; devDependencies `@cloudflare/vitest-plugin 1.9.0`, `vitest 5.1.2` (exact), `wrangler 4.166.0` unchanged |
| `platform_worker/package-lock.json` | +1160 / -8 lines from the install. `wrangler`, `miniflare` and `workerd` versions unchanged |
| `platform_worker/vitest.config.mjs` (new) | `cloudflareTest({ remoteBindings: false, wrangler: { configPath: ./wrangler.toml }, miniflare: { bindings: { ACCOUNTS_ENABLED: '1', TEST_SCHEMA_SQL, TEST_MIGRATIONS } } })`; `include: test/**/*.test.mjs`; `setupFiles: test/setup.mjs` |
| `platform_worker/test/setup.mjs` (new) | Applies the base `build/d1/schema.sql` statements, then the migrations in `build/d1/migrations/` via `applyD1Migrations` (migration 0001 needs the base `jobs` table) |
| `platform_worker/test/bindings.test.mjs` (new) | D1 bound-parameter writes and reads (hostile SQL-looking bound value stored as data); R2 put/get/list/head through `cvStore(env)` with a synthetic `accounts/<id>/cv/` key; missing-key get returns null; Durable Object `RateCounter` raw wire reads (`{n, allowed}` sequence for limit 2: 1 and 2 allowed, 3 blocked); `sharedHit` boolean; non-integer bucket returns 400 |
| `platform_worker/test/auth.test.mjs` (new) | `sessionCookie` attributes (`__Host-gj_acct`, `Path=/`, `Secure`, `HttpOnly`, `SameSite=Lax`); `/ie/account/cv` returns 401 with no cookie, with an unknown cookie, and with a malformed cookie; a real session created in local D1 is not 401 |

Persistence: the first draft set `d1Persist`, `r2Persist` and `durableObjectsPersist` under `.tmp/platform-worker-vitest`. That directory was never created, so the options were not doing what the comment claimed. They were removed and the comment corrected. The config now writes no state path; each run uses per-run synthetic keys. Label: **verified** (directory absent after three runs; `.wrangler/` absent).

No changes to CI files, to `tests/greenjobs_redesign/platform/`, or to any existing test. pytest, Node `--test` and Playwright are untouched.

## Commands and results

| Command | Result | Label |
|---|---|---|
| `npm ci --prefix platform_worker` (before install) | rc 0, 82 packages, 6 s | verified |
| `npx vitest run` run 1 / 2 / 3 (in `platform_worker`) | rc 0 each; Test Files 2 passed; Tests 12 passed; wall 3.6 s, 3.3 s, 3.6 s | verified (3 of 3 identical) |
| Safeguard: a throwaway `expect(1).toBe(2)` test, run alone, then deleted | rc 1 (failure reported), file removed | verified: the suite can fail |
| `npm test` (the new script), Node v22.23.5 | rc 0; Test Files 2 passed; Tests 12 passed; wall 2.8 s | verified |
| Test runs with remote bindings | `remoteBindings: false` in config; no network capture taken | implemented-unverified |

## Requirement coverage

| Requirement | Test | Label |
|---|---|---|
| D1 read/write with bound params | `bindings.test.mjs` D1 block | verified (passes in local miniflare D1) |
| R2 put/get/list for CV objects | `bindings.test.mjs` R2 block | verified (local miniflare R2) |
| Durable Object rate-counter increments | `bindings.test.mjs` RateCounter block | verified (local DO) |
| Session cookie HttpOnly/Secure/SameSite=Lax | `auth.test.mjs` cookie test | verified |
| Protected route without session returns 401/403 | `auth.test.mjs` 401 tests (status only, body not asserted) | verified |

The 401 response is an HTML error page, not JSON, so the body is not asserted. The assertion is status only.

## Caveats

1. **Transitive type bump.** Top-level `@types/node` moved from 18.19.130 to 26.6.12 (required by vitest 5.1.2 / vite 8.4.2), and `undici-types` changes with it. Wrangler's nested `cloudflare` package still uses `@types/node` 18.19.130. This is type-only and was not overridden. Label: **verified** from the lockfile diff; runtime impact **not-tested**.
2. **Not wired into CI.** The `greenjobs_ci.yml` file is off-limits for this task. Label: **blocked** (CI change needed).
3. **Top-level D1 id is a placeholder** (`REPLACE_WITH_D1_ID` in `wrangler.toml`), and staging envs hold a remote D1 id that these tests never reference. Local tests use `remoteBindings: false`. Label: **verified** from the config text.
4. **Only one negative check** (the throwaway assertion). There is no mutation pass over the auth or rate-counter assertions. Label: **not-tested**.
5. **Local Node 22 only.** Node 22 is the target; the CI runner's Node version was not checked. Label: **not-tested**.
6. The test-run host had other sessions using CPU; timings are indicative only.

## Files created or left in place by this work

- `platform_worker/node_modules/` (git-ignored; vitest caches under `node_modules/.vite/` and `node_modules/.vitest-cache/`).
- No new files under `.tmp/`. Existing `.tmp/` entries belong to other sessions and were not touched.
