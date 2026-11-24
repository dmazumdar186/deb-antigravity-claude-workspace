#!/usr/bin/env bash
# Hallmark gate over the built site. sloplint cannot resolve root-absolute stylesheet hrefs, so we lint a
# copy whose /assets/ links are rewritten to relative paths (content unchanged).
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"; SITE="$HERE/../site/public"; TMP="$(mktemp -d)"
cp -r "$SITE" "$TMP/site"; cd "$TMP/site"
find . -name '*.html' -not -path './admin/*' | while read -r f; do d=$(dirname "$f" | sed 's#^\./##; s#^\.$##'); up=""; [ -n "$d" ] && up=$(echo "$d" | sed 's#[^/]*#..#g')/; sed -i "s#href=\"/assets/css/#href=\"${up}assets/css/#g" "$f"; done
rm -rf admin
cd "$HERE/../../.."
node .claude/skills/site-redesign/scripts/hallmark_gate.mjs "$TMP/site" "$HERE/../HANDOFF.md" "$@"
