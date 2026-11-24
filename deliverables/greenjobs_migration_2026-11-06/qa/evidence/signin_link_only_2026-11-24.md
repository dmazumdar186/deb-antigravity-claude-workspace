# Sign-in evidence (copied 24 Nov from the build)

core.js:7 //   stored = sha256(token) only, 15 minutes, single use (UPDATE ... WHERE used_at IS NULL: a replay changes 0 rows)
core.js:19 export const TOKEN_TTL_MIN = 15;
routes.js:116 (no legacy password scheme): Enter the email address of your account and we will email you a sign-in link.
Strategies 24 Nov: no member or recruiter passwords or hashes exported, so password sign-in stays off (passwordSignInEnabled false) and every account signs in by emailed link.
