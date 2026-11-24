// Playwright for the asset builders (guides, OG image). Pinned in package.json devDependencies; run `npm ci` first.
// Browsers: `npx playwright install chromium`, or set PLAYWRIGHT_BROWSERS_PATH to an existing install.
import { existsSync } from 'node:fs';
if (!process.env.PLAYWRIGHT_BROWSERS_PATH && existsSync('/opt/pw-browsers')) process.env.PLAYWRIGHT_BROWSERS_PATH = '/opt/pw-browsers';
const pw = await import('playwright');
export const { chromium, devices } = pw.default || pw;
