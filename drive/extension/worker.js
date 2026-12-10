import { driveCall } from './drive-api.js';

const HOST_NAME = 'local.drive_chrome';
let bridge;
const MAX_BYTES = 30 * 1024 * 1024;
const ID = /^[A-Za-z0-9_-]{10,100}$/;
const FIELDS = 'id,title,mimeType,modifiedDate,createdDate,fileSize,parents(id),ownerNames,alternateLink,trashed,webContentLink,exportLinks';
const FOLDER = 'application/vnd.google-apps.folder';
const GDOC = 'application/vnd.google-apps.document';

// Lecture : toujours autorisée.
const READ_OPS = new Set(['search', 'meta', 'ls', 'export', 'probe']);
// Écriture : liste fixe. Refusée sans `confirmed: true`, que seul le pont pose après le « oui » de l'utilisateur.
// Absents volontairement : suppression définitive, partage, permissions.
const WRITE_OPS = new Set(['mkdir', 'newdoc', 'upload', 'rename', 'move', 'copy', 'trash', 'replace']);

const int = (v, lo, hi) => v === undefined || (Number.isInteger(v) && v >= lo && v <= hi);
const str = (v, max = 300) => typeof v === 'string' && v.length > 0 && v.length <= max;

function validate(op, p) {
  switch (op) {
    case 'search': return str(p.q, 500) && int(p.count, 1, 100);
    case 'ls': return ID.test(p.id ?? '') && int(p.count, 1, 200);
    case 'meta': return ID.test(p.id ?? '');
    case 'export': return ID.test(p.id ?? '') && ['doc', 'sheet', 'slides', 'file'].includes(p.kind)
      && (p.gid === undefined || /^\d{1,12}$/.test(p.gid)) && [undefined, 'txt', 'csv', 'pdf', 'html', 'md'].includes(p.format);
    case 'probe': return p.ref === undefined || (ID.test(p.ref.id ?? '') && ['doc', 'sheet', 'slides', 'file'].includes(p.ref.kind) && (p.ref.gid === undefined || /^\d{1,12}$/.test(p.ref.gid)));
    case 'mkdir': return str(p.name) && (p.parent === undefined || ID.test(p.parent));
    case 'newdoc': return str(p.name) && (p.parent === undefined || ID.test(p.parent))
      && [undefined, 'doc', 'sheet', 'slides'].includes(p.kind);
    case 'upload': return str(p.name) && (p.parent === undefined || ID.test(p.parent)) && str(p.mime, 100)
      && typeof p.base64 === 'string' && p.base64.length <= 1_000_000;
    case 'rename': return ID.test(p.id ?? '') && str(p.name);
    case 'move': return ID.test(p.id ?? '') && ID.test(p.to ?? '') && (p.from === undefined || ID.test(p.from));
    case 'copy': return ID.test(p.id ?? '') && (p.name === undefined || str(p.name)) && (p.parent === undefined || ID.test(p.parent));
    case 'trash': return ID.test(p.id ?? '');
    case 'replace': return ID.test(p.id ?? '') && ['doc', 'sheet'].includes(p.kind) && typeof p.base64 === 'string' && p.base64.length <= 1_000_000;
    default: return false;
  }
}

const NEW_MIME = { doc: GDOC, sheet: 'application/vnd.google-apps.spreadsheet', slides: 'application/vnd.google-apps.presentation' };

function exportUrl(p) {
  const id = p.id;
  switch (p.kind) {
    case 'doc': return `https://docs.google.com/document/d/${id}/export?format=${p.format || 'txt'}`;
    case 'sheet': return `https://docs.google.com/spreadsheets/d/${id}/export?format=${p.format || 'csv'}${p.gid ? `&gid=${p.gid}` : ''}`;
    case 'slides': return `https://docs.google.com/presentation/d/${id}/export?format=${p.format || 'txt'}`;
    default: return `https://drive.google.com/uc?export=download&id=${id}`;
  }
}

async function fetchBinary(url) {
  let response;
  try {
    response = await fetch(url, { credentials: 'include' });
  } catch (e) {
    return { ok: false, error: 'reseau', hint: `${e?.name || 'Error'} ${e?.message || ''}`.trim() };
  }
  if (!response.ok) return { ok: false, error: `http_${response.status}` };
  const type = response.headers.get('Content-Type') || '';
  const buffer = await response.arrayBuffer();
  if (buffer.byteLength > MAX_BYTES) return { ok: false, error: 'fichier_trop_gros', size: buffer.byteLength };
  const bytes = new Uint8Array(buffer);
  let binary = '';
  for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return { ok: true, content_type: type, size: bytes.length, base64: btoa(binary) };
}

// Traduit une opération en appel d'API Drive interne (exécuté dans l'onglet).
function apiSpec(op, p) {
  switch (op) {
    case 'search': return { method: 'GET', path: 'drive/v2internal/files', query: { q: p.q, maxResults: p.count ?? 20, fields: `items(${FIELDS}),nextPageToken`, orderBy: 'modifiedDate desc', supportsAllDrives: true, includeItemsFromAllDrives: true, ...(p.pageToken ? { pageToken: p.pageToken } : {}) } };
    case 'ls': return { method: 'GET', path: 'drive/v2internal/files', query: { q: `'${p.id}' in parents and trashed=false`, maxResults: p.count ?? 100, fields: `items(${FIELDS}),nextPageToken`, orderBy: 'folder,title', supportsAllDrives: true, includeItemsFromAllDrives: true, ...(p.pageToken ? { pageToken: p.pageToken } : {}) } };
    case 'meta': return { method: 'GET', path: `drive/v2internal/files/${p.id}`, query: { fields: FIELDS, supportsAllDrives: true } };
    case 'mkdir': return { method: 'POST', path: 'drive/v2internal/files', query: { fields: FIELDS, supportsAllDrives: true }, jsonBody: { title: p.name, mimeType: FOLDER, ...(p.parent ? { parents: [{ id: p.parent }] } : {}) } };
    case 'newdoc': return { method: 'POST', path: 'drive/v2internal/files', query: { fields: FIELDS, supportsAllDrives: true }, jsonBody: { title: p.name, mimeType: NEW_MIME[p.kind || 'doc'], ...(p.parent ? { parents: [{ id: p.parent }] } : {}) } };
    case 'upload': return { method: 'POST', path: 'upload/drive/v2internal/files', query: { uploadType: 'multipart', fields: FIELDS, supportsAllDrives: true }, mediaBase64: p.base64, mediaType: p.mime, metaJson: { title: p.name, mimeType: p.mime, ...(p.parent ? { parents: [{ id: p.parent }] } : {}) } };
    case 'rename': return { method: 'PATCH', path: `drive/v2internal/files/${p.id}`, query: { fields: FIELDS, supportsAllDrives: true }, jsonBody: { title: p.name } };
    case 'move': return { method: 'PATCH', path: `drive/v2internal/files/${p.id}`, query: { fields: FIELDS, supportsAllDrives: true, addParents: p.to, ...(p.from ? { removeParents: p.from } : {}) }, jsonBody: {} };
    case 'copy': return { method: 'POST', path: `drive/v2internal/files/${p.id}/copy`, query: { fields: FIELDS, supportsAllDrives: true }, jsonBody: { ...(p.name ? { title: p.name } : {}), ...(p.parent ? { parents: [{ id: p.parent }] } : {}) } };
    case 'trash': return { method: 'POST', path: `drive/v2internal/files/${p.id}/trash`, query: { fields: FIELDS, supportsAllDrives: true } };
    // Remplace tout le contenu d'un Doc (texte brut) ou d'un Sheet (csv). La mise en forme est perdue.
    case 'replace': return { method: 'PUT', path: `upload/drive/v2internal/files/${p.id}`, query: { uploadType: 'media', convert: true, fields: FIELDS, supportsAllDrives: true }, mediaBase64: p.base64, mediaType: p.kind === 'sheet' ? 'text/csv' : 'text/plain' };
    default: return undefined;
  }
}

async function handle(request) {
  const op = request?.op;
  const p = request?.params ?? {};
  const isWrite = WRITE_OPS.has(op);
  if ((!READ_OPS.has(op) && !isWrite) || typeof p !== 'object' || !validate(op, p)) return { ok: false, error: 'requete_invalide' };
  if (isWrite && request.confirmed !== true) return { ok: false, error: 'ecriture_non_confirmee' };

  if (op === 'export') {
    const r = await fetchBinary(exportUrl(p));
    if (r.ok && r.content_type.startsWith('text/html') && p.format !== 'html') {
      return { ok: false, error: 'page_de_connexion_ou_acces_refuse', hint: 'Google a renvoyé une page web (session absente ou droits insuffisants).' };
    }
    return r;
  }

  const tabs = await chrome.tabs.query({ url: 'https://drive.google.com/*' });
  const tab = tabs.find((t) => t.active) ?? tabs[0];
  if (!tab?.id) return { ok: false, error: 'onglet_drive_absent', hint: 'Ouvre drive.google.com dans ce profil du navigateur.' };
  const run = async (spec) => {
    const [execution] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, world: 'MAIN', func: driveCall, args: [spec] });
    return execution?.result ?? { ok: false, error: 'aucune_reponse_onglet' };
  };

  if (op === 'probe') {
    // Diagnostic : quels mécanismes marchent avec la seule session de l'onglet ? Seulement des codes, aucune donnée.
    const report = { onglet: new URL(tab.url).origin };
    const api = await run({ method: 'GET', path: 'drive/v2internal/files', query: { q: 'trashed=false', maxResults: 1, fields: 'items(id)' } });
    report.api_interne = api.ok ? `ok (variante ${api.variant})` : `${api.error} ${api.detail || api.hint || ''} ${api.page_origin ? `[page ${api.page_origin}]` : ''}`.trim();
    if (p.ref) {
      const e = await fetchBinary(exportUrl(p.ref));
      report.export = e.ok ? `ok ${e.content_type} ${e.size} octets` : e.error;
    } else {
      report.export = 'non testé (aucun lien donné : relancer probe avec un lien de Doc ou de Sheet)';
    }
    return { ok: true, report };
  }

  const result = await run(apiSpec(op, p));
  return result;
}

function connect() {
  if (bridge) return;
  const port = chrome.runtime.connectNative(HOST_NAME);
  bridge = port;
  port.onDisconnect.addListener(() => { bridge = undefined; });
  port.onMessage.addListener(async (request) => {
    let result;
    try { result = await handle(request); } catch { result = { ok: false, error: 'erreur_extension' }; }
    if (bridge === port) port.postMessage(result);
  });
}

chrome.runtime.onStartup.addListener(connect);
chrome.runtime.onInstalled.addListener(connect);
chrome.action.onClicked.addListener(async () => {
  await chrome.action.setBadgeText({ text: 'OK' });
  await chrome.action.setTitle({ title: 'Terminal connecté. Clique pour reconnecter.' });
  connect();
});
