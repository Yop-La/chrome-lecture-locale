#!/usr/bin/env bash
# Removes the Native Messaging manifests and the skills installed by install.sh.
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BROWSERS="${1:-all}"

command -v python3 >/dev/null || { echo "python3 not found." >&2; exit 1; }
python3 "$DIR/slack/slack-chrome.py" uninstall --browsers "$BROWSERS"
python3 "$DIR/drive/drive-chrome.py" uninstall --browsers "$BROWSERS"

for name in browser-control slack-search slack-thread drive-search drive-read; do
  target="$HOME/.claude/skills/$name"
  if [ -f "$target/.claude-chrome-toolkit" ]; then
    rm -rf "$target"
    echo "Skill removed: $target"
  fi
done

echo
echo "Still to do by hand: remove the extensions in chrome://extensions."
echo "Optional caches to delete: ~/.cache/slack-chrome and ~/.cache/drive-chrome."
