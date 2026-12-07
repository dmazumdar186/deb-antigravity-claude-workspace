#!/usr/bin/env bash
# version.sh <workspace> — prints the global layer's version stamp: a hash of everything the installed layer
# is built from (dispatcher, runner, generator, installer, the repo's .claude/settings.json).
# install.sh writes it to ~/.claude/global_layer/VERSION; dispatch.sh and session-start.sh compare.
set +e
WS="${1:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
G="$WS/scripts/global_layer"
H="$(command -v sha256sum || command -v shasum)"
[ -n "$H" ] || exit 0
cat "$G/dispatch.sh" "$G/dispatch_run.py" "$G/build_user_settings.py" "$G/install.sh" "$WS/.claude/settings.json" 2>/dev/null \
  | tr -d '\r' | $H | cut -c1-16
