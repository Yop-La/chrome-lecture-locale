#!/usr/bin/env bash
# Checks, read-only, that browser control by Claude Code is ready.
# It changes no setting and bypasses no protection: it only tells you what to do.
# Usage: ./check.sh [chrome|chromium|edge|brave]   (default: chrome)
set -u
BROWSER="${1:-chrome}"
ok() { printf '  [OK] %s\n' "$1"; }
ko() { printf '  [TO DO] %s\n' "$1"; FAIL=1; }
FAIL=0

case "$(uname -s)" in
  Darwin) BASE="$HOME/Library/Application Support" ;;
  Linux)  BASE="$HOME/.config" ;;
  *) echo "Unsupported system (macOS and Linux only)."; exit 1 ;;
esac
case "$(uname -s):$BROWSER" in
  Darwin:chrome) DIR="$BASE/Google/Chrome" ;;
  Darwin:chromium) DIR="$BASE/Chromium" ;;
  Darwin:edge) DIR="$BASE/Microsoft Edge" ;;
  Darwin:brave) DIR="$BASE/BraveSoftware/Brave-Browser" ;;
  Linux:chrome) DIR="$BASE/google-chrome" ;;
  Linux:chromium) DIR="$BASE/chromium" ;;
  Linux:edge) DIR="$BASE/microsoft-edge" ;;
  Linux:brave) DIR="$BASE/BraveSoftware/Brave-Browser" ;;
  *) echo "Unknown browser: $BROWSER (chrome, chromium, edge, brave)"; exit 1 ;;
esac

echo "1. Tools"
if command -v node >/dev/null; then
  major="$(node -v | sed 's/^v//; s/\..*//')"
  if [ "${major:-0}" -ge 20 ] 2>/dev/null; then ok "node $(node -v)"; else ko "node $(node -v) is too old (20 or later required)"; fi
else ko "node not found (install Node.js 20 or later)"; fi
command -v npx >/dev/null && ok "npx found" || ko "npx not found"
if command -v claude >/dev/null; then
  ok "claude (Claude Code) found"
  if claude mcp list 2>/dev/null | grep -q "chrome-devtools"; then ok "chrome-devtools MCP server registered"
  else ko "MCP server missing. Add it: claude mcp add chrome-devtools --scope user -- npx -y chrome-devtools-mcp@latest --autoConnect"; fi
else ko "claude command not found"; fi

echo "2. Browser ($BROWSER)"
if [ -d "$DIR" ]; then ok "profile folder found"; else ko "profile folder not found: $DIR"; fi
FILE="$DIR/DevToolsActivePort"
if [ ! -e "$FILE" ]; then
  ko "DevToolsActivePort missing: the browser is closed or remote debugging is not enabled (open chrome://inspect/#remote-debugging and enable it)"
elif head -c 1 "$FILE" >/dev/null 2>&1; then
  ok "DevToolsActivePort readable: remote debugging is active"
else
  ko "DevToolsActivePort exists but is not readable from this terminal. On macOS this is the privacy block: see browser-control/README.md, step "Allow the terminal""
fi

echo
[ "$FAIL" -eq 0 ] && echo "All set. In Claude Code, ask it to list the tabs (list_pages tool)." || echo "Some items need attention (see above)."
exit "$FAIL"
