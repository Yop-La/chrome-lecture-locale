import { callSlack, downloadSlackFile } from './slack-api.js';

const APP_URL = 'https://app.slack.com/client/*';
const HOST_NAME = 'local.slack_search_chrome';
let bridge;

// Seules ces opérations sont acceptées depuis le terminal. Elles ne font que lire.
const OPERATIONS = {
  search: (p) => ['search.messages', {
    query: p.query, count: p.count, page: p.page, sort: p.sort, sort_dir: p.sort_dir, highlight: false,
  }],
  thread: (p) => ['conversations.replies', {
    channel: p.channel, ts: p.ts, limit: p.limit, cursor: p.cursor,
  }],
  history: (p) => ['conversations.history', {
    channel: p.channel, oldest: p.oldest, latest: p.latest, limit: p.limit, cursor: p.cursor, inclusive: true,
  }],
  channel: (p) => ['conversations.info', { channel: p.channel }],
  user: (p) => ['users.info', { user: p.user }],
  file: (p) => ['files.info', { file: p.file }],
};

const MAX_FILE_BYTES = 30 * 1024 * 1024;

const ID = /^[A-Z0-9]{8,14}$/;
const TS = /^\d{10}\.\d{6}$/;

function workspaceId(url) {
  return /^https:\/\/app\.slack\.com\/client\/([TE][A-Z0-9]+)(?:[/?#]|$)/.exec(url ?? '')?.[1];
}

function validate(op, p) {
  const int = (v, lo, hi) => v === undefined || (Number.isInteger(v) && v >= lo && v <= hi);
  switch (op) {
    case 'search':
      return typeof p.query === 'string' && p.query.trim() && p.query.length <= 500
        && int(p.count, 1, 100) && int(p.page, 1, 100)
        && [undefined, 'score', 'timestamp'].includes(p.sort)
        && [undefined, 'asc', 'desc'].includes(p.sort_dir);
    case 'thread':
      return ID.test(p.channel ?? '') && TS.test(p.ts ?? '') && int(p.limit, 1, 1000);
    case 'history':
      return ID.test(p.channel ?? '') && int(p.limit, 1, 1000)
        && [p.oldest, p.latest].every((t) => t === undefined || TS.test(t) || /^\d{10}$/.test(t));
    case 'channel':
      return ID.test(p.channel ?? '');
    case 'user':
      return ID.test(p.user ?? '');
    case 'file':
      return /^F[A-Z0-9]{8,14}$/.test(p.file ?? '');
    default:
      return false;
  }
}

async function handle(request) {
  const op = request?.op;
  const params = request?.params ?? {};
  if (!Object.hasOwn(OPERATIONS, op) || typeof params !== 'object' || !validate(op, params)) {
    return { ok: false, error: 'requete_invalide' };
  }
  if (params.cursor !== undefined && (typeof params.cursor !== 'string' || params.cursor.length > 500)) {
    return { ok: false, error: 'requete_invalide' };
  }

  const { workspace } = await chrome.storage.local.get('workspace');
  if (!workspace) {
    return { ok: false, error: 'espace_non_associe', hint: "Dans Slack, clique sur l'icône de l'extension." };
  }
  const tabs = (await chrome.tabs.query({ url: APP_URL })).filter((t) => workspaceId(t.url) === workspace);
  const tab = tabs.find((t) => t.active) ?? tabs[0];
  if (!tab?.id) {
    return { ok: false, error: 'onglet_slack_absent', hint: "Ouvre l'espace Slack associé dans ce profil du navigateur." };
  }

  const run = async (func, args) => {
    const [execution] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, world: 'MAIN', func, args });
    return execution?.result ?? { ok: false, error: 'aucune_reponse_onglet' };
  };
  const [method, apiParams] = OPERATIONS[op](params);
  const info = await run(callSlack, [method, apiParams, workspace]);
  if (op !== 'file' || info?.ok !== true) return info;

  // Fichier : métadonnées puis téléchargement par l'onglet, avec la session Slack.
  const f = info.file || {};
  const url = f.url_private_download || f.url_private;
  const meta = { id: f.id, name: f.name, title: f.title, filetype: f.filetype, mimetype: f.mimetype, size: f.size };
  if (!url) return { ok: false, error: 'fichier_sans_url', file: meta };
  const data = await run(downloadSlackFile, [url, MAX_FILE_BYTES]);
  if (data?.ok !== true) return { ...data, file: meta };
  return { ok: true, file: meta, content_type: data.content_type, base64: data.base64 };
}

function connect() {
  if (bridge) return;
  const port = chrome.runtime.connectNative(HOST_NAME);
  bridge = port;
  port.onDisconnect.addListener(() => {
    bridge = undefined;
  });
  port.onMessage.addListener(async (request) => {
    let result;
    try {
      result = await handle(request);
    } catch {
      result = { ok: false, error: 'erreur_extension' };
    }
    if (bridge === port) port.postMessage(result);
  });
}

chrome.runtime.onStartup.addListener(connect);
chrome.runtime.onInstalled.addListener(connect);
chrome.action.onClicked.addListener(async (tab) => {
  const workspace = workspaceId(tab.url);
  if (!workspace) {
    await chrome.action.setBadgeText({ text: '!' });
    await chrome.action.setTitle({ title: 'Ouvre Slack dans Chrome et clique à nouveau.' });
    return;
  }
  await chrome.storage.local.set({ workspace });
  await chrome.action.setBadgeText({ text: 'OK' });
  await chrome.action.setTitle({ title: 'Espace Slack associé. Clique pour reconnecter le terminal.' });
  connect();
});
