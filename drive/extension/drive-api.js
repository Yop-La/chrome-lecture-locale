// Exécutée par Chrome dans l'onglet drive.google.com (monde de la page), comme l'interface Drive.
// Elle signe l'appel avec la session de l'onglet (en-tête SAPISIDHASH calculé sur place) puis renvoie la réponse.
// Le cookie, la clé et la signature restent dans l'onglet : jamais renvoyés, jamais écrits.
// Doit rester autonome : Chrome la sérialise.
export async function driveCall(spec) {
  const { method, path, query, jsonBody, mediaBase64, mediaType, metaJson } = spec;
  // Garde-fous de dernier recours : aucun DELETE, aucune route de partage.
  if (!['GET', 'POST', 'PATCH', 'PUT'].includes(method)) return { ok: false, error: 'methode_refusee' };
  if (!/^(upload\/)?drive\/v2internal\/files(\/[A-Za-z0-9_-]+(\/(copy|trash|touch))?)?$/.test(path)) {
    return { ok: false, error: 'chemin_refuse' };
  }
  if (location.origin !== 'https://drive.google.com') return { ok: false, error: 'onglet_hors_drive' };

  // Clé d'API publique de l'interface Drive : lue dans la page elle-même.
  let key = window.__driveChromeKey;
  if (!key) {
    const html = document.documentElement.innerHTML;
    key = /"(AIza[0-9A-Za-z_-]{35})"/.exec(html)?.[1];
    if (!key) {
      try { key = /"(AIza[0-9A-Za-z_-]{35})"/.exec(await (await fetch('/drive/my-drive', { credentials: 'include' })).text())?.[1]; } catch {}
    }
    if (key) window.__driveChromeKey = key;
  }
  if (!key) return { ok: false, error: 'cle_api_introuvable', hint: "La page Drive n'expose pas sa clé : à adapter." };

  const sapisid = /(?:^|;\s*)(?:SAPISID|__Secure-3PAPISID)=([^;]+)/.exec(document.cookie)?.[1];
  if (!sapisid) return { ok: false, error: 'session_introuvable', hint: 'Connecte-toi à Drive dans ce profil.' };
  const ts = Math.floor(Date.now() / 1000);
  const digest = await crypto.subtle.digest('SHA-1', new TextEncoder().encode(`${ts} ${sapisid} https://drive.google.com`));
  const hash = [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('');

  const params = new URLSearchParams({ key, ...(query || {}) });
  // Variantes essayées dans l'ordre, seulement si Google répond « Origin doesn't match » (requête non traitée).
  const variants = [
    { name: 'clients6', host: 'https://clients6.google.com', extra: {} },
    { name: 'clients6+x-origin', host: 'https://clients6.google.com', extra: { 'X-Origin': 'https://drive.google.com', 'X-Referer': 'https://drive.google.com' } },
    { name: 'content.googleapis', host: 'https://content.googleapis.com', extra: { 'X-Origin': 'https://drive.google.com', 'X-Referer': 'https://drive.google.com' } },
  ];
  const headers = {
    Authorization: `SAPISIDHASH ${ts}_${hash}`,
    'X-Goog-AuthUser': '0',
  };
  let body;
  if (mediaBase64 !== undefined) {
    const bin = Uint8Array.from(atob(mediaBase64), (c) => c.charCodeAt(0));
    if (metaJson) {
      const boundary = 'drivechrome' + ts;
      const enc = new TextEncoder();
      const parts = [
        enc.encode(`--${boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n${JSON.stringify(metaJson)}\r\n--${boundary}\r\nContent-Type: ${mediaType}\r\n\r\n`),
        bin,
        enc.encode(`\r\n--${boundary}--`),
      ];
      body = new Blob(parts);
      headers['Content-Type'] = `multipart/related; boundary=${boundary}`;
    } else {
      body = new Blob([bin]);
      headers['Content-Type'] = mediaType;
    }
  } else if (jsonBody !== undefined) {
    body = JSON.stringify(jsonBody);
    headers['Content-Type'] = 'application/json';
  }
  const attempts = [];
  for (const v of variants) {
    let response;
    try {
      response = await fetch(`${v.host}/${path}?${params}`, { method, headers: { ...headers, ...v.extra }, body, credentials: 'include' });
    } catch (e) {
      attempts.push(`${v.name}: reseau ${e?.name || ''}`.trim());
      continue;
    }
    const text = await response.text();
    let data;
    try { data = JSON.parse(text); } catch { data = undefined; }
    if (response.ok) return { ok: true, status: response.status, data, variant: v.name };
    const detail = data?.error?.message || text.slice(0, 200);
    attempts.push(`${v.name}: http_${response.status} ${detail}`);
    if (!(response.status === 400 && /Origin doesn't match/i.test(detail))) {
      return { ok: false, error: `http_${response.status}`, detail, variant: v.name };
    }
  }
  return { ok: false, error: 'origine_refusee', detail: attempts.join(' | '), page_origin: location.origin };
}
