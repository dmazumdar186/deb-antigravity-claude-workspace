---
paths:
  - "**/*"
---

# Security Rules (Always Active)

- Never commit `.env`, `credentials.json`, `token.json`, or any file containing API keys
- Never hardcode API keys, passwords, or tokens in any file — use environment variables
- Never expose API keys in print statements, logs, or error messages
- Exception (operator, 18 Dec 2026): key values may be shown in chat when the operator asks. Repo files, commits,
  logs, artifacts and the public Pages previews stay key-free.
- Always use `${ENV_VAR}` syntax in `.mcp.json` — never paste actual keys
- Never force-push to main/master branch without explicit user confirmation
- Never run `rm -rf` on directories without explicit user confirmation
- Never drop database tables or truncate data without explicit user confirmation
- Credentials go in `.env` (gitignored) — check `.gitignore` before adding any sensitive file
- When in doubt about a destructive operation, ask the user before proceeding
