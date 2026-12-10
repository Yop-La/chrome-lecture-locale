#!/usr/bin/env bash
# Installs the Native Messaging bridge and the Claude Code skills. macOS and Linux. Dependency: python3 (3.9 or later).
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SLACK_ID=""; DRIVE_ID=""; BROWSER_CONTROL=0; BROWSERS="chrome"; SKILLS=1; FORCE=0

usage() {
  cat <<USAGE
Usage: ./install.sh [--browser-control] [--slack EXTENSION_ID] [--drive EXTENSION_ID] [--browsers chrome|chromium|edge|brave|arc|vivaldi|all|comma,separated,list] [--no-skills] [--force]

EXTENSION_ID: 32-letter ID shown in chrome://extensions after loading the extension/ folder.
--browser-control installs the browser control skill (guide: browser-control/README.md).
At least one of --browser-control, --slack or --drive is required. You can rerun the script when you have the second ID.
USAGE
}

while [ $# -gt 0 ]; do
  case "$1" in
    --browser-control) BROWSER_CONTROL=1; shift ;;
    --slack) SLACK_ID="${2:-}"; shift 2 ;;
    --drive) DRIVE_ID="${2:-}"; shift 2 ;;
    --browsers) BROWSERS="${2:-}"; shift 2 ;;
    --no-skills) SKILLS=0; shift ;;
    --force) FORCE=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [ -z "$SLACK_ID" ] && [ -z "$DRIVE_ID" ] && [ "$BROWSER_CONTROL" -eq 0 ]; then usage >&2; exit 2; fi
command -v python3 >/dev/null || { echo "python3 not found." >&2; exit 1; }
case "$(uname -s)" in
  Darwin|Linux) ;;
  *) echo "Unsupported system (macOS and Linux only)." >&2; exit 1 ;;
esac

install_skills() {  # $@: skill names
  local dest="$HOME/.claude/skills" name
  mkdir -p "$dest"
  for name in "$@"; do
    if [ -e "$dest/$name" ] && [ ! -f "$dest/$name/.claude-chrome-toolkit" ] && [ "$FORCE" -ne 1 ]; then
      echo "Skill $name: a folder already exists and does not come from this repository. Skipped (use --force to overwrite it)."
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
    echo "Skill installed: $dest/$name"
  done
}

if [ "$BROWSER_CONTROL" -eq 1 ]; then
  install_skills browser-control
  echo "Browser control: follow browser-control/README.md (MCP server, remote debugging, macOS permission), then run browser-control/check.sh."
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

Remaining manual steps (Slack and Drive):
 1. In the browser, open chrome://extensions (or edge://extensions, brave://extensions...) and turn on "Developer mode".
 2. Click "Load unpacked" and choose:
$( [ -n "$SLACK_ID" ] && echo "      Slack: $DIR/slack/extension" )
$( [ -n "$DRIVE_ID" ] && echo "      Drive: $DIR/drive/extension" )
    (The ID must be the one you passed to the script. Otherwise rerun install.sh with the right one.)
 3. Open the service tab (https://app.slack.com or https://drive.google.com) in that same browser, signed in, then click the extension icon: the "OK" badge appears.
 4. Keep the tab open, then test:
$( [ -n "$SLACK_ID" ] && echo "      python3 $DIR/slack/slack-chrome.py search 'test' --count 3" )
$( [ -n "$DRIVE_ID" ] && echo "      python3 $DIR/drive/drive-chrome.py probe" )
Do not move this folder after installing: rerun install.sh if you do.
EOF2
fi
