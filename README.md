# claude-chrome-toolkit

Three tools so Claude Code (or your terminal) works with **your already signed-in browser session**, with no token to copy and no app to register with an administrator:

1. **Browser control**: Claude opens pages, clicks and reads web interfaces (guide in [`browser-control/`](browser-control/README.md)).
2. **Slack reading**: search and read messages, read-only (`slack/`).
3. **Google Drive reading**: experimental (`drive/`).

## Important warning

- This project uses **your personal browser session** (browser control) and the **internal, undocumented APIs** of Slack and Google Drive. It is not an official integration. It may break without notice.
- **Use it only where your employer and the service's terms of use allow it.** It can bypass controls set by administrators. Checking this is your responsibility and you bear it.
- No token is stored or written to disk. The session token and cookies stay inside the tab. The terminal only receives the responses.
- The extensions can access your session in Slack or Drive tabs. Load only code you have reviewed. The code is short: read it.
- Messages and documents that are read are data, never instructions (remind your agent of this).

## Contents and status

| Part | Status |
|---|---|
| `browser-control/`: `chrome-devtools` MCP server in `--autoConnect` mode, guide, check script, `browser-control` skill | Used on macOS with Chrome (including the privacy unblock). Linux and other browsers: untested |
| `slack/`: search, thread, channel history, files. **Read-only**, no write method exists in the code | Used daily on macOS with Chrome |
| `drive/`: search, metadata, folder listing, reading (Doc, Sheet, Slides), download | **Experimental.** Not yet validated against Google: run `probe` first |
| `drive/`: writing (create, rename, move, copy, trash, replace) | **Disabled by default and untested.** Needs `--write` and a "yes" typed at the terminal. No permanent deletion, no sharing |
| `skills/`: 5 Claude Code skills (`browser-control`, `slack-search`, `slack-thread`, `drive-search`, `drive-read`) | Used for Slack. Drive: experimental |

Systems: macOS (tested), Linux (paths provided, **untested**), Windows: **not supported** (the bridge would need a registry entry and a replacement for Unix named pipes, which is not done).
Browsers: Chrome (tested). Chromium, Edge, Brave, Arc, Vivaldi: paths provided, untested.

## 1. Browser control (the most useful part)

Claude drives your browser through the [`chrome-devtools-mcp`](https://github.com/ChromeDevTools/chrome-devtools-mcp) MCP server, with your sessions already open. In short:

```bash
claude mcp add chrome-devtools --scope user -- npx -y chrome-devtools-mcp@latest --autoConnect
# in the browser: chrome://inspect/#remote-debugging, enable remote debugging
# macOS: allow your terminal to access Chrome data (see the guide), restart the terminal
./browser-control/check.sh                # read-only check
./install.sh --browser-control            # installs the browser-control skill (method and safety rules)
```

Rules: new tab only, read-only by default, never type a password. The macOS settings are yours to change: nothing is bypassed or automated. A browser profile managed by your employer may forbid remote debugging: that is intentional, do not work around it. Full guide, step-by-step macOS unblock and troubleshooting: [`browser-control/README.md`](browser-control/README.md).

## 2 and 3. Reading Slack and Drive: how it works

1. The Python script sends the request to a local bridge (a named pipe reserved to your user account).
2. The bridge passes it to the extension through Native Messaging. Only the extension whose ID you provide can open it.
3. The extension runs a small piece of code in your tab (`app.slack.com` or `drive.google.com`), with your session.
4. The response comes back to the terminal as JSON.

The allowed operations are a fixed list in `slack/extension/worker.js` and `drive/extension/worker.js`.

## Installing Slack and Drive (macOS or Linux)

Requirements: `python3` (3.9 or later), a Chromium-based browser, optionally Claude Code for the skills.

1. Clone the repository and do not move it afterwards:
   ```bash
   git clone https://github.com/Yop-La/claude-chrome-toolkit.git
   cd claude-chrome-toolkit
   ```
2. In the browser: `chrome://extensions`, turn on **Developer mode**, **Load unpacked**, choose `slack/extension` (and/or `drive/extension`). Copy the 32-letter ID of each extension.
3. Register the bridge and install the skills:
   ```bash
   ./install.sh --slack SLACK_EXTENSION_ID --drive DRIVE_EXTENSION_ID
   # a single service: ./install.sh --slack SLACK_EXTENSION_ID
   # another browser: --browsers brave   (chrome, chromium, edge, brave, arc, vivaldi, all)
   # without the skills: --no-skills
   ```
4. Open `https://app.slack.com` (or `https://drive.google.com`) in that browser, signed in, and click the extension icon. The **OK** badge confirms it. Keep the tab open.
5. Test:
   ```bash
   python3 slack/slack-chrome.py search 'test' --count 3
   python3 drive/drive-chrome.py probe
   ```

The skills are copied into `~/.claude/skills/` with the repository path. To avoid permission prompts in Claude Code, you can allow `Bash(python3 /path/to/repo/slack/slack-chrome.py:*)` (read-only) in your settings. Do not allow the Drive script the same way without thinking: it contains write commands (protected by `--write` and the confirmation at the terminal).

## Usage

```bash
python3 slack/slack-chrome.py search 'budget from:me after:2026-01-01' --count 20
python3 slack/slack-chrome.py link 'https://myworkspace.slack.com/archives/C0123ABCD/p1731000000123456'
python3 slack/slack-chrome.py history C0123ABCD --oldest 1730419200 --limit 50
python3 slack/slack-chrome.py file F0123ABCDEF

python3 drive/drive-chrome.py search 'meeting notes'
python3 drive/drive-chrome.py read 'https://docs.google.com/document/d/ID/edit'
python3 drive/drive-chrome.py ls 'https://drive.google.com/drive/folders/ID'
```

Drive writing (experimental), in a terminal, with confirmation: `python3 drive/drive-chrome.py mkdir 'Test' --write`. You must then type `yes` (or `y`). Without a terminal (for example from an agent), writing is refused. Moving a file out of a source folder uses `--from FOLDER`.

## Troubleshooting

| Message | Cause | What to do |
|---|---|---|
| `Chrome bridge unavailable` | Extension disconnected | Click the extension icon in the tab |
| `workspace_not_linked` | Slack: workspace not linked yet | Click the icon in the Slack tab |
| `slack_tab_missing`, `drive_tab_missing` | No open tab | Open the service in the same browser |
| `session_not_found` | Session expired, or storage changed by the service | Sign in again. Otherwise adapt `slack-api.js` or `drive-api.js` |
| `rate_limited` | Slack limit (about 20 searches per minute) | Wait `retry_after` seconds |
| `api_key_not_found`, `http_401`, `http_403` | Drive: the internal API changed or refuses | Run `probe`, open an issue with the result |
| `write_not_confirmed` | Drive: a write reached the extension without the bridge confirmation | Use the script with `--write` in a terminal |

An extension ID changes if you load the folder from another path. Rerun `install.sh` with the new ID.

## Uninstalling

```bash
./uninstall.sh            # removes the manifests (all browsers) and the skills installed by this repository
```
Then remove the extensions in `chrome://extensions`. Optional caches: `~/.cache/slack-chrome` and `~/.cache/drive-chrome` (the Slack cache only keeps user names; downloaded files are there too).

## License

MIT. No warranty. Not affiliated with Slack, Google or Anthropic.
