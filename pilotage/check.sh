#!/usr/bin/env bash
# Vérifie, en lecture seule, que le pilotage du navigateur par Claude Code est prêt.
# Ne modifie aucun réglage et ne contourne aucune protection : il dit seulement quoi faire.
# Usage : ./check.sh [chrome|chromium|edge|brave]   (défaut : chrome)
set -u
BROWSER="${1:-chrome}"
ok() { printf '  [OK] %s\n' "$1"; }
ko() { printf '  [A FAIRE] %s\n' "$1"; FAIL=1; }
FAIL=0

case "$(uname -s)" in
  Darwin) BASE="$HOME/Library/Application Support" ;;
  Linux)  BASE="$HOME/.config" ;;
  *) echo "Système non pris en charge (macOS et Linux seulement)."; exit 1 ;;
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
  *) echo "Navigateur inconnu : $BROWSER (chrome, chromium, edge, brave)"; exit 1 ;;
esac

echo "1. Outils"
if command -v node >/dev/null; then
  major="$(node -v | sed 's/^v//; s/\..*//')"
  if [ "${major:-0}" -ge 20 ] 2>/dev/null; then ok "node $(node -v)"; else ko "node $(node -v) est trop ancien (20 ou plus requis)"; fi
else ko "node est introuvable (installe Node.js 20 ou plus)"; fi
command -v npx >/dev/null && ok "npx présent" || ko "npx est introuvable"
if command -v claude >/dev/null; then
  ok "claude (Claude Code) présent"
  if claude mcp list 2>/dev/null | grep -q "chrome-devtools"; then ok "serveur MCP chrome-devtools déclaré"
  else ko "serveur MCP absent. Ajoute-le : claude mcp add chrome-devtools --scope user -- npx -y chrome-devtools-mcp@latest --autoConnect"; fi
else ko "commande claude introuvable"; fi

echo "2. Navigateur ($BROWSER)"
if [ -d "$DIR" ]; then ok "dossier de profil trouvé"; else ko "dossier de profil introuvable : $DIR"; fi
FILE="$DIR/DevToolsActivePort"
if [ ! -e "$FILE" ]; then
  ko "DevToolsActivePort absent : le navigateur est fermé ou le débogage distant n'est pas activé (ouvre chrome://inspect/#remote-debugging et active-le)"
elif head -c 1 "$FILE" >/dev/null 2>&1; then
  ok "DevToolsActivePort lisible : le débogage distant est actif"
else
  ko "DevToolsActivePort existe mais n'est pas lisible depuis ce terminal. Sur macOS, c'est le blocage de confidentialité : voir pilotage/README.md, étape « Autoriser le terminal »"
fi

echo
[ "$FAIL" -eq 0 ] && echo "Tout est prêt. Dans Claude Code, demande de lister les onglets (outil list_pages)." || echo "Des points sont à faire (voir ci-dessus)."
exit "$FAIL"
