#!/usr/bin/env bash
# version.sh <workspace>           prints the global layer's version stamp "<epoch>.<hash>":
#   epoch = committer time of the newest commit touching the layer files (0 outside git), so stamps ORDER;
#   hash  = content hash of everything the installed layer is built from (dispatcher, runner, generator,
#           installer, the repo's .claude/settings.json).
# version.sh --newer <workspace> <installed stamp> [<installed workspace>]
#   exit 0 only when <workspace> should (re)install: nothing installed, an old hash-only stamp, a newer epoch, or
#   the same epoch with different content FROM THE SAME checkout (local edits). Never a downgrade, so two checkouts
#   cannot ping-pong the install.
# install.sh writes the stamp to ~/.claude/global_layer/VERSION; dispatch.sh and session-start.sh compare.
set +e
stamp() {
  local ws="$1" g="$1/scripts/global_layer" h t
  h="$(command -v sha256sum || command -v shasum)"
  [ -n "$h" ] || return 0
  t="$(git -C "$ws" log -1 --format=%ct -- scripts/global_layer .claude/settings.json 2>/dev/null)"
  printf '%s.%s\n' "${t:-0}" "$(cat "$g/dispatch.sh" "$g/dispatch_run.py" "$g/build_user_settings.py" \
    "$g/install.sh" "$g/pushback.sh" "$g/cost_ledger.py" "$ws/.claude/settings.json" 2>/dev/null | tr -d '\r' | $h | cut -c1-16)"
}
if [ "${1:-}" = "--newer" ]; then
  want="$(stamp "${2:-}")"; have="${3:-}"; from="${4:-}"
  [ -n "$want" ] || exit 1
  case "$have" in
    [0-9]*.*) ;;
    *) exit 0 ;;  # nothing installed, or a pre-ordering hash-only stamp
  esac
  wt="${want%%.*}"; ht="${have%%.*}"
  [ "$wt" -gt "$ht" ] 2>/dev/null && exit 0
  [ "$wt" = "$ht" ] && [ "$want" != "$have" ] && [ -n "$from" ] && [ "${from%/}" = "${2%/}" ] && exit 0
  exit 1
fi
WS="${1:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
stamp "$WS"
