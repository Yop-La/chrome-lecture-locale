#!/usr/bin/env bash
# Retire les manifestes Native Messaging et les skills installés par install.sh.
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BROWSERS="${1:-all}"

command -v python3 >/dev/null || { echo "python3 est introuvable." >&2; exit 1; }
python3 "$DIR/slack/slack-chrome.py" uninstall --browsers "$BROWSERS"
python3 "$DIR/drive/drive-chrome.py" uninstall --browsers "$BROWSERS"

for name in chrome-pilotage slack-search slack-thread drive-search drive-read; do
  target="$HOME/.claude/skills/$name"
  if [ -f "$target/.claude-chrome-toolkit" ]; then
    rm -rf "$target"
    echo "Skill retirée : $target"
  fi
done

echo
echo "Reste à faire à la main : retirer les extensions dans chrome://extensions."
echo "Caches facultatifs à supprimer : ~/.cache/slack-chrome et ~/.cache/drive-chrome."
