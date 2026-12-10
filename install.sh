#!/usr/bin/env bash
# Installe le pont Native Messaging et les skills Claude Code. macOS et Linux. Dépendance : python3 (3.9 ou plus).
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SLACK_ID=""; DRIVE_ID=""; PILOTAGE=0; BROWSERS="chrome"; SKILLS=1; FORCE=0

usage() {
  cat <<USAGE
Usage : ./install.sh [--pilotage] [--slack ID_EXTENSION] [--drive ID_EXTENSION] [--browsers chrome|chromium|edge|brave|arc|vivaldi|all|liste,séparée,par,virgules] [--no-skills] [--force]

ID_EXTENSION : identifiant de 32 lettres affiché dans chrome://extensions après avoir chargé le dossier extension/.
--pilotage installe la skill de pilotage du navigateur (guide : pilotage/README.md).
Au moins une des options --pilotage, --slack ou --drive est requise. Tu peux relancer le script quand tu as le second identifiant.
USAGE
}

while [ $# -gt 0 ]; do
  case "$1" in
    --pilotage) PILOTAGE=1; shift ;;
    --slack) SLACK_ID="${2:-}"; shift 2 ;;
    --drive) DRIVE_ID="${2:-}"; shift 2 ;;
    --browsers) BROWSERS="${2:-}"; shift 2 ;;
    --no-skills) SKILLS=0; shift ;;
    --force) FORCE=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Option inconnue : $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [ -z "$SLACK_ID" ] && [ -z "$DRIVE_ID" ] && [ "$PILOTAGE" -eq 0 ]; then usage >&2; exit 2; fi
command -v python3 >/dev/null || { echo "python3 est introuvable." >&2; exit 1; }
case "$(uname -s)" in
  Darwin|Linux) ;;
  *) echo "Système non pris en charge (macOS et Linux seulement)." >&2; exit 1 ;;
esac

install_skills() {  # $@ : noms de skills
  local dest="$HOME/.claude/skills" name
  mkdir -p "$dest"
  for name in "$@"; do
    if [ -e "$dest/$name" ] && [ ! -f "$dest/$name/.claude-chrome-toolkit" ] && [ "$FORCE" -ne 1 ]; then
      echo "Skill $name : un dossier existe déjà et ne vient pas de ce dépôt. Ignoré (utilise --force pour l'écraser)."
      continue
    fi
    rm -rf "$dest/$name"
    mkdir -p "$dest/$name"
    python3 - "$DIR/skills/$name/SKILL.md" "$dest/$name/SKILL.md" "$DIR" <<'PY'
import sys
src, out, root = sys.argv[1:]
open(out, "w", encoding="utf-8").write(open(src, encoding="utf-8").read().replace("@@INSTALL_DIR@@", root))
PY
    : > "$dest/$name/.claude-chrome-toolkit"
    echo "Skill installée : $dest/$name"
  done
}

if [ "$PILOTAGE" -eq 1 ]; then
  install_skills chrome-pilotage
  echo "Pilotage : suis pilotage/README.md (serveur MCP, débogage distant, autorisation macOS), puis lance pilotage/check.sh."
fi
if [ -n "$SLACK_ID" ]; then
  python3 "$DIR/slack/slack-chrome.py" install "$SLACK_ID" --browsers "$BROWSERS"
  [ "$SKILLS" -eq 1 ] && install_skills slack-search slack-thread
fi
if [ -n "$DRIVE_ID" ]; then
  python3 "$DIR/drive/drive-chrome.py" install "$DRIVE_ID" --browsers "$BROWSERS"
  [ "$SKILLS" -eq 1 ] && install_skills drive-search drive-read
fi

if [ -n "$SLACK_ID" ] || [ -n "$DRIVE_ID" ]; then
cat <<EOF2

Étapes manuelles restantes (Slack et Drive) :
 1. Dans le navigateur, ouvre chrome://extensions (ou edge://extensions, brave://extensions...) et active le « Mode développeur ».
 2. « Charger l'extension non empaquetée » puis choisis :
$( [ -n "$SLACK_ID" ] && echo "      Slack : $DIR/slack/extension" )
$( [ -n "$DRIVE_ID" ] && echo "      Drive : $DIR/drive/extension" )
    (L'identifiant doit être celui que tu as passé au script. Sinon relance install.sh avec le bon.)
 3. Ouvre l'onglet du service (https://app.slack.com ou https://drive.google.com) dans ce même navigateur, connecté, puis clique sur l'icône de l'extension : le badge « OK » apparaît.
 4. Laisse l'onglet ouvert, puis teste :
$( [ -n "$SLACK_ID" ] && echo "      python3 $DIR/slack/slack-chrome.py search 'test' --count 3" )
$( [ -n "$DRIVE_ID" ] && echo "      python3 $DIR/drive/drive-chrome.py probe" )
Ne déplace pas ce dossier après l'installation : relance install.sh si tu le fais.
EOF2
fi
