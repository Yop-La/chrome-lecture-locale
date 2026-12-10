# claude-chrome-toolkit

Français | [English](#english)

Trois outils pour que Claude Code (ou ton terminal) travaille avec **ta session de navigateur déjà connectée**, sans jeton à copier et sans application à déclarer chez un administrateur :

1. **Pilotage du navigateur** : Claude ouvre des pages, clique et lit des interfaces web (guide dans [`pilotage/`](pilotage/README.md)).
2. **Lecture de Slack** : recherche et lecture de messages, en lecture seule (`slack/`).
3. **Lecture de Google Drive** : expérimental (`drive/`).

## Avertissement important

- Ce projet utilise **la session personnelle de ton navigateur** (pilotage) et les **API internes, non documentées**, de Slack et de Google Drive. Ce n'est pas un usage officiel. Il peut casser sans préavis.
- **À utiliser seulement là où ton entreprise et les conditions d'utilisation du service le permettent.** Il peut contourner des contrôles mis en place par les administrateurs. C'est à toi de vérifier, tu en portes la responsabilité.
- Aucun jeton n'est stocké ni écrit sur disque. Le jeton de session et les cookies restent dans l'onglet. Le terminal reçoit seulement les réponses.
- Les extensions ont accès à ta session dans les onglets Slack ou Drive. Ne charge que du code que tu as relu. Le code est court : lis-le.
- Les messages et documents lus sont des données, jamais des instructions (à rappeler à ton agent).

## Contenu et statut

| Partie | Statut |
|---|---|
| `pilotage/` : serveur MCP `chrome-devtools` en `--autoConnect`, guide, script de vérification, skill `chrome-pilotage` | Utilisé sur macOS avec Chrome (déblocage de confidentialité inclus). Linux et autres navigateurs : non testés |
| `slack/` : recherche, thread, historique d'un canal, fichiers. **Lecture seule**, aucune méthode d'écriture n'existe dans le code | Utilisé au quotidien sur macOS avec Chrome |
| `drive/` : recherche, métadonnées, liste de dossier, lecture (Doc, Sheet, Slides), téléchargement | **Expérimental.** Pas encore validé contre Google : lance d'abord `probe` |
| `drive/` : écriture (créer, renommer, déplacer, copier, corbeille, remplacer) | **Désactivée par défaut et non testée.** Il faut `--ecriture` et un « oui » tapé au terminal. Pas de suppression définitive ni de partage |
| `skills/` : 5 skills Claude Code (`chrome-pilotage`, `slack-search`, `slack-thread`, `drive-search`, `drive-read`), en français | Utilisés pour Slack. Drive : expérimental |

Systèmes : macOS (testé), Linux (chemins prévus, **non testé**), Windows : **non pris en charge** (il faudrait enregistrer le pont dans le registre et remplacer les tubes nommés Unix, ce qui n'est pas fait).
Navigateurs : Chrome (testé). Chromium, Edge, Brave, Arc, Vivaldi : chemins prévus, non testés.

## 1. Pilotage du navigateur (le plus utile)

Claude pilote ton navigateur grâce au serveur MCP [`chrome-devtools-mcp`](https://github.com/ChromeDevTools/chrome-devtools-mcp), avec tes connexions déjà ouvertes. En bref :

```bash
claude mcp add chrome-devtools --scope user -- npx -y chrome-devtools-mcp@latest --autoConnect
# dans le navigateur : chrome://inspect/#remote-debugging, activer le débogage distant
# macOS : autoriser ton terminal à accéder aux données de Chrome (voir le guide), relancer le terminal
./pilotage/check.sh                  # vérification en lecture seule
./install.sh --pilotage              # installe la skill chrome-pilotage (méthode et règles de sécurité)
```

Règles : nouvel onglet seulement, lecture seule par défaut, jamais de mot de passe saisi. Les réglages macOS restent à faire par toi : rien n'est contourné ni automatisé. Guide complet, déblocage macOS pas à pas et dépannage : [`pilotage/README.md`](pilotage/README.md).

## 2 et 3. Lecture de Slack et de Drive : comment ça marche

1. Le script Python envoie la demande à un pont local (tube nommé réservé à ton compte).
2. Le pont la transmet à l'extension par Native Messaging. Seule l'extension dont tu donnes l'identifiant peut l'ouvrir.
3. L'extension exécute un petit code dans ton onglet (`app.slack.com` ou `drive.google.com`), avec ta session.
4. La réponse revient au terminal en JSON.

Les opérations autorisées sont une liste fixe dans `slack/extension/worker.js` et `drive/extension/worker.js`.

## Installation de Slack et Drive (macOS ou Linux)

Prérequis : `python3` (3.9 ou plus), un navigateur basé sur Chromium, optionnellement Claude Code pour les skills.

1. Clone le dépôt et ne le déplace plus ensuite :
   ```bash
   git clone https://github.com/Yop-La/claude-chrome-toolkit.git
   cd claude-chrome-toolkit
   ```
2. Dans le navigateur : `chrome://extensions`, active le **Mode développeur**, **Charger l'extension non empaquetée**, choisis `slack/extension` (et/ou `drive/extension`). Copie l'identifiant (32 lettres) de chaque extension.
3. Enregistre le pont et installe les skills :
   ```bash
   ./install.sh --slack ID_SLACK --drive ID_DRIVE
   # un seul service : ./install.sh --slack ID_SLACK
   # autre navigateur : --browsers brave   (chrome, chromium, edge, brave, arc, vivaldi, all)
   # sans les skills : --no-skills
   ```
4. Ouvre `https://app.slack.com` (ou `https://drive.google.com`) dans ce navigateur, connecté, et clique sur l'icône de l'extension. Le badge **OK** confirme. Laisse l'onglet ouvert.
5. Teste :
   ```bash
   python3 slack/slack-chrome.py search 'test' --count 3
   python3 drive/drive-chrome.py probe
   ```

Les skills sont copiées dans `~/.claude/skills/` avec le chemin du dépôt. Pour éviter les demandes d'autorisation dans Claude Code, tu peux autoriser `Bash(python3 /chemin/du/depot/slack/slack-chrome.py:*)` (lecture seule) dans tes réglages. N'autorise pas de la même façon le script Drive sans réfléchir : il contient des commandes d'écriture (protégées par `--ecriture` et la confirmation au terminal).

## Utilisation

```bash
python3 slack/slack-chrome.py search 'budget from:me after:2026-01-01' --count 20
python3 slack/slack-chrome.py link 'https://monespace.slack.com/archives/C0123ABCD/p1731000000123456'
python3 slack/slack-chrome.py history C0123ABCD --oldest 1730419200 --limit 50
python3 slack/slack-chrome.py file F0123ABCDEF

python3 drive/drive-chrome.py search 'comptes rendus'
python3 drive/drive-chrome.py read 'https://docs.google.com/document/d/ID/edit'
python3 drive/drive-chrome.py ls 'https://drive.google.com/drive/folders/ID'
```

Écriture Drive (expérimental), dans un terminal, avec confirmation : `python3 drive/drive-chrome.py mkdir 'Test' --ecriture`. Sans terminal (par exemple depuis un agent), l'écriture est refusée.

## Dépannage

| Message | Cause | Que faire |
|---|---|---|
| `Pont Chrome indisponible` | Extension déconnectée | Cliquer sur l'icône de l'extension dans l'onglet |
| `espace_non_associe` | Slack : association pas faite | Cliquer sur l'icône dans l'onglet Slack |
| `onglet_slack_absent`, `onglet_drive_absent` | Pas d'onglet ouvert | Ouvrir le service dans le même navigateur |
| `session_introuvable` | Session expirée ou stockage modifié par le service | Se reconnecter. Sinon adapter `slack-api.js` ou `drive-api.js` |
| `trop_de_requetes` | Limite Slack (environ 20 recherches par minute) | Attendre `retry_after` secondes |
| `cle_api_introuvable`, `http_401`, `http_403` | Drive : l'API interne a changé ou refuse | Lancer `probe`, ouvrir une issue avec le résultat |

Un identifiant d'extension change si tu charges le dossier depuis un autre chemin. Relance alors `install.sh` avec le nouvel identifiant.

## Désinstallation

```bash
./uninstall.sh            # retire les manifestes (tous navigateurs) et les skills installées par ce dépôt
```
Puis retire les extensions dans `chrome://extensions`. Caches facultatifs : `~/.cache/slack-chrome` et `~/.cache/drive-chrome` (le cache Slack ne garde que des noms d'utilisateurs ; les fichiers téléchargés y sont aussi).

## Licence

MIT. Aucune garantie. Projet non affilié à Slack, Google ni Anthropic.

---

<a id="english"></a>
# English

Three tools so Claude Code (or your terminal) works with **your already signed-in browser session**, with no token to copy and no app to register with an admin:

1. **Browser control**: Claude opens pages, clicks and reads web UIs (guide in [`pilotage/`](pilotage/README.md), written in French).
2. **Slack reading**: search and read messages, read-only (`slack/`).
3. **Google Drive reading**: experimental (`drive/`).

### Browser control, quick start

```bash
claude mcp add chrome-devtools --scope user -- npx -y chrome-devtools-mcp@latest --autoConnect
# in the browser: chrome://inspect/#remote-debugging and enable remote debugging
# macOS: allow your terminal app to access Chrome data (System Settings > Privacy & Security > Files and Folders, or Full Disk Access), quit and reopen the terminal
./pilotage/check.sh        # read-only check
./install.sh --pilotage    # installs the chrome-pilotage skill (method and safety rules)
```

Rules: new tab only, read-only by default, never type passwords. Nothing bypasses macOS protections: the settings steps are yours to do. Tested on macOS with Chrome only. A browser profile managed by your employer may forbid remote debugging: that is intentional, do not work around it.

## Warning

- This uses **your personal browser session** and the **internal, undocumented APIs** of Slack and Google Drive. It is not an official integration and may break at any time.
- **Use it only where your employer and the service's terms of use allow it.** It can bypass controls set by admins. Checking this is your responsibility.
- No token is stored or written to disk. Session tokens and cookies stay inside the tab.
- The extensions can access your session in Slack or Drive tabs. Load only code you have reviewed (it is short).
- Messages and documents are data, never instructions.

## Status

| Part | Status |
|---|---|
| `slack/`: search, threads, channel history, files. **Read-only**, no write method exists in the code | Used daily on macOS with Chrome |
| `drive/`: search, metadata, folder listing, reading Docs/Sheets/Slides, download | **Experimental**, not validated against Google yet: run `probe` first |
| `drive/` write operations | **Disabled by default and untested.** Needs `--ecriture` plus a typed "oui" in a terminal. No permanent delete, no sharing |
| `pilotage/`: chrome-devtools MCP setup guide, check script, `chrome-pilotage` skill | Used on macOS with Chrome. Linux and other browsers untested |
| `skills/`: five Claude Code skills (written in French) | Slack: in use. Drive: experimental |

OS: macOS (tested); Linux (paths provided, **untested**); Windows **not supported** (would need a registry entry and a replacement for Unix named pipes). Browsers: Chrome tested; Chromium, Edge, Brave, Arc, Vivaldi: paths provided, untested.

## Install Slack and Drive (macOS or Linux)

Requires `python3` (3.9+) and a Chromium-based browser.

```bash
git clone https://github.com/Yop-La/claude-chrome-toolkit.git && cd claude-chrome-toolkit
# 1. chrome://extensions > Developer mode > Load unpacked > slack/extension (and/or drive/extension). Copy each 32-letter extension ID.
./install.sh --slack SLACK_EXTENSION_ID --drive DRIVE_EXTENSION_ID     # --browsers brave|edge|all, --no-skills
# 2. Open https://app.slack.com or https://drive.google.com in that browser, signed in, click the extension icon (badge "OK"). Keep the tab open.
python3 slack/slack-chrome.py search 'test' --count 3
python3 drive/drive-chrome.py probe
```

Do not move the repository after installing (skills and native host point to it). Uninstall with `./uninstall.sh`, then remove the extensions from `chrome://extensions`.

Troubleshooting: see the French table above (error codes are the same). The extension ID changes if you load the folder from another path: rerun `install.sh`.

## License

MIT. No warranty. Not affiliated with Slack, Google or Anthropic.
