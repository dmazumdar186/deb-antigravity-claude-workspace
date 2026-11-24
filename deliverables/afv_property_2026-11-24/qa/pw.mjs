// Locate Playwright (scratch tools dir, repo, or global) for the AFV QA scripts.
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
process.env.PLAYWRIGHT_BROWSERS_PATH ||= '/opt/pw-browsers';
const tries = [process.env.PW_PATH, new URL('../site/node_modules/playwright', import.meta.url).pathname, '/tmp/claude-0/-home-user-deb-antigravity-claude-workspace/4b106df3-9271-52bb-a60a-4a7a48cb75cd/scratchpad/tools/node_modules/playwright', 'playwright', '/opt/node22/lib/node_modules/playwright'].filter(Boolean);
let pw; for (const t of tries) { try { pw = require(t); break; } catch {} }
if (!pw) { console.error('playwright not found; set PW_PATH'); process.exit(2); }
export const { chromium, devices } = pw;
export const GL_ARGS = ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'];
export function axePath() { for (const t of [new URL('../site/node_modules/axe-core/axe.min.js', import.meta.url).pathname, '/tmp/claude-0/-home-user-deb-antigravity-claude-workspace/4b106df3-9271-52bb-a60a-4a7a48cb75cd/scratchpad/tools/node_modules/axe-core/axe.min.js']) { try { require.resolve(t); return t; } catch {} } return null; }
// sandbox egress goes through HTTPS_PROXY; local dev servers bypass it (a proxied 127.0.0.1 request gets 405)
export const LAUNCH_OPTS = process.env.HTTPS_PROXY ? { proxy: { server: process.env.HTTPS_PROXY, bypass: '127.0.0.1,localhost' } } : {};
