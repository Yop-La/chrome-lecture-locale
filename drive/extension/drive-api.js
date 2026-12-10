// Run by Chrome inside the drive.google.com tab (page world), like the Drive UI itself.
// It signs the call with the tab's session (SAPISIDHASH header computed in place), then returns the response.
// The cookie, the key and the signature stay in the tab: never sent back, never written.
// Must stay self-contained: Chrome serializes it.
export async function driveCall(spec) {
  const { method, path, query, jsonBody, mediaBase64, mediaType, metaJson } = spec;
  // Last-resort safeguards: no DELETE, no sharing route.
  if (!['GET', 'POST', 'PATCH', 'PUT'].includes(method)) return { ok: false, error: 'method_refused' };
  if (!/^(upload\/)?drive\/v2internal\/files(\/[A-Za-z0-9_-]+(\/(copy|trash|touch))?)?$/.test(path)) {
    return { ok: false, error: 'path_refused' };
  }
  if (location.origin !== 'https://drive.google.com') return { ok: false, error: 'tab_not_drive' };

  // Public API key of the Drive UI: read from the page itself.
  let key = window.__driveChromeKey;
  if (!key) {
    const html = document.documentElement.innerHTML;
    key = /"(AIza[0-9A-Za-z_-]{35})"/.exec(html)?.[1];
    if (!key) {
      try { key = /"(AIza[0-9A-Za-z_-]{35})"/.exec(await (await fetch('/drive/my-drive', { credentials: 'include' })).text())?.[1]; } catch {}
    }
    if (key) window.__driveChromeKey = key;
  }
  if (!key) return { ok: false, error: 'api_key_not_found', hint: "The Drive page does not expose its key: needs adapting." };

  const sapisid = /(?:^|;\s*)(?:SAPISID|__Secure-3PAPISID)=([^;]+)/.exec(document.cookie)?.[1];
  if (!sapisid) return { ok: false, error: 'session_not_found', hint: 'Sign in to Drive in this profile.' };
  const ts = Math.floor(Date.now() / 1000);
  const digest = await crypto.subtle.digest('SHA-1', new TextEncoder().encode(`${ts} ${sapisid} https://drive.google.com`));
  const hash = [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('');

  const params = new URLSearchParams({ key, ...(query || {}) });
  // Variants tried in order, only if Google answers "Origin doesn't match" (request not processed).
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
      attempts.push(`${v.name}: network ${e?.name || ''}`.trim());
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
  return { ok: false, error: 'origin_refused', detail: attempts.join(' | '), page_origin: location.origin };
}
