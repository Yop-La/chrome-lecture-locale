// Exécutée par Chrome dans l'onglet Slack (monde de la page), comme Slack Web lui-même.
// Elle appelle une seule méthode de l'API Slack et renvoie la réponse.
// Le jeton de session reste dans l'onglet : il n'est jamais renvoyé à l'extension ni au terminal.
// Cette fonction doit rester autonome : Chrome la sérialise, elle ne voit rien de ce fichier.
export async function callSlack(method, params, workspace) {
  const READ_ONLY = [
    'search.messages',
    'conversations.replies',
    'conversations.history',
    'conversations.info',
    'users.info',
    'files.info',
  ];
  if (!READ_ONLY.includes(method)) {
    return { ok: false, error: 'methode_refusee' };
  }
  if (location.origin !== 'https://app.slack.com') {
    return { ok: false, error: 'onglet_hors_slack' };
  }

  // Slack Web range la configuration locale des espaces dans localStorage.localConfig_v2.
  let config;
  try {
    config = JSON.parse(localStorage.getItem('localConfig_v2') || '{}');
  } catch {
    return { ok: false, error: 'config_slack_illisible' };
  }
  const team = config?.teams?.[workspace];
  const token = team?.token;
  if (typeof token !== 'string' || !token.startsWith('xoxc-')) {
    return { ok: false, error: 'session_introuvable', hint: 'Reconnecte-toi à Slack Web dans ce profil.' };
  }
  const base = typeof team.url === 'string' && /^https:\/\/[a-z0-9-]+(\.enterprise)?\.slack\.com\/$/.test(team.url)
    ? team.url
    : 'https://app.slack.com/';

  const body = new FormData();
  body.append('token', token);
  for (const [key, value] of Object.entries(params || {})) {
    if (value !== undefined && value !== null && value !== '') body.append(key, String(value));
  }

  // On essaie d'abord l'adresse de l'espace, puis la même origine que la page (app.slack.com).
  // credentials: 'include' : Chrome ajoute le cookie de session, comme pour Slack Web.
  const hosts = [...new Set([base, 'https://app.slack.com/'])];
  const failures = [];
  let response;
  for (const host of hosts) {
    try {
      response = await fetch(`${host}api/${method}`, { method: 'POST', body, credentials: 'include' });
      break;
    } catch (e) {
      failures.push(`${new URL(host).hostname}: ${e?.name || 'Error'} ${e?.message || ''}`.trim());
    }
  }
  if (!response) {
    return { ok: false, error: 'reseau', hint: failures.join(' | ') };
  }
  if (response.status === 429) {
    return { ok: false, error: 'trop_de_requetes', retry_after: Number(response.headers.get('Retry-After')) || 30 };
  }
  let data;
  try {
    data = await response.json();
  } catch {
    return { ok: false, error: `reponse_illisible_http_${response.status}` };
  }
  if (data && typeof data === 'object') delete data.token;
  return data;
}

// Télécharge un fichier Slack avec la session de l'onglet et le renvoie encodé en base64.
// N'accepte que des adresses de fichiers Slack (url_private renvoyée par files.info).
export async function downloadSlackFile(url, maxBytes) {
  let parsed;
  try {
    parsed = new URL(url);
  } catch {
    return { ok: false, error: 'url_invalide' };
  }
  const host = parsed.hostname;
  const slackHost = host === 'files.slack.com' || host.endsWith('.slack.com');
  if (parsed.protocol !== 'https:' || !slackHost) {
    return { ok: false, error: 'url_hors_slack' };
  }
  let response;
  try {
    response = await fetch(parsed.href, { credentials: 'include' });
  } catch (e) {
    return { ok: false, error: 'reseau', hint: `${e?.name || 'Error'} ${e?.message || ''}`.trim() };
  }
  if (!response.ok) {
    return { ok: false, error: `http_${response.status}` };
  }
  const type = response.headers.get('Content-Type') || '';
  if (type.startsWith('text/html')) {
    return { ok: false, error: 'page_de_connexion', hint: 'Slack a renvoyé une page web au lieu du fichier.' };
  }
  const buffer = await response.arrayBuffer();
  if (buffer.byteLength > maxBytes) {
    return { ok: false, error: 'fichier_trop_gros', size: buffer.byteLength };
  }
  const bytes = new Uint8Array(buffer);
  let binary = '';
  for (let i = 0; i < bytes.length; i += 0x8000) {
    binary += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  }
  return { ok: true, content_type: type, size: bytes.length, base64: btoa(binary) };
}
