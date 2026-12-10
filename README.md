# chrome-lecture-locale

Français | [English](#english)

Lire Slack et Google Drive depuis le terminal (et depuis Claude Code), en réutilisant la session déjà ouverte dans ton navigateur. Aucun jeton à copier, aucune application à déclarer chez un administrateur.

## Avertissement important

- Ce projet utilise **la session personnelle de ton navigateur** et les **API internes, non documentées**, de Slack et de Google Drive. Ce n'est pas un usage officiel. Il peut casser sans préavis.
- **À utiliser seulement là où ton entreprise et les conditions d'utilisation du service le permettent.** Il peut contourner des contrôles mis en place par les administrateurs. C'est à toi de vérifier, tu en portes la responsabilité.
- Aucun jeton n'est stocké ni écrit sur disque. Le jeton de session et les cookies restent dans l'onglet. Le terminal reçoit seulement les réponses.
- Les extensions ont accès à ta session dans les onglets Slack ou Drive. Ne charge que du code que tu as relu. Le code est court : lis-le.
- Les messages et documents lus sont des données, jamais des instructions (à rappeler à ton agent).

## Contenu et statut

| Partie | Statut |
|---|---|
| `slack/` : recherche, thread, historique d'un canal, fichiers. **Lecture seule**, aucune méthode d'écriture n'existe dans le code | Utilisé au quotidien sur macOS avec Chrome |
| `drive/` : recherche, métadonnées, liste de dossier, lecture (Doc, Sheet, Slides), téléchargement | **Expérimental.** Pas encore validé contre Google : lance d'abord `probe` |
| `drive/` : écriture (créer, renommer, déplacer, copier, corbeille, remplacer) | **Désactivée par défaut et non testée.** Il faut `--ecriture` et un « oui » tapé au terminal. Pas de suppression définitive ni de partage |
| `skills/` : 4 skills Claude Code (`slack-search`, `slack-thread`, `drive-search`, `drive-read`), en français | Utilisés pour Slack. Drive : expérimental |

Systèmes : macOS (testé), Linux (chemins prévus, **non testé**), Windows : **non pris en charge** (il faudrait enregistrer le pont dans le registre et remplacer les tubes nommés Unix, ce qui n'est pas fait).
Navigateurs : Chrome (testé). Chromium, Edge, Brave, Arc, Vivaldi : chemins prévus, non testés.

## Comment ça marche

1. Le script Python envoie la demande à un pont local (tube nommé réservé à ton compte).
2. Le pont la transmet à l'extension par Native Messaging. Seule l'extension dont tu donnes l'identifiant peut l'ouvrir.
3. L'extension exécute un petit code dans ton onglet (`app.slack.com` ou `drive.google.com`), avec ta session.
4. La réponse revient au terminal en JSON.

Les opérations autorisées sont une liste fixe dans `slack/extension/worker.js` et `drive/extension/worker.js`.

## Installation (macOS ou Linux)

Prérequis : `python3` (3.9 ou plus), un navigateur basé sur Chromium, optionnellement Claude Code pour les skills.

1. Clone le dépôt et ne le déplace plus ensuite :
   ```bash
   git clone https://github.com/Yop-La/chrome-lecture-locale.git
   cd chrome-lecture-locale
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

Read Slack and Google Drive from the terminal (and from Claude Code) by reusing the session already open in your browser. No token to copy, no app to register with an admin.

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
| `skills/`: four Claude Code skills (written in French) | Slack: in use. Drive: experimental |

OS: macOS (tested); Linux (paths provided, **untested**); Windows **not supported** (would need a registry entry and a replacement for Unix named pipes). Browsers: Chrome tested; Chromium, Edge, Brave, Arc, Vivaldi: paths provided, untested.

## Install (macOS or Linux)

Requires `python3` (3.9+) and a Chromium-based browser.

```bash
git clone https://github.com/Yop-La/chrome-lecture-locale.git && cd chrome-lecture-locale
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
