import page from './page.js';
// Cloudflare Worker. Die Seite kommt aus ./public, die Fotos liegen in Workers KV (kostenlos).
const MAX_BYTES = 2 * 1024 * 1024;
const json = (obj, status = 200) =>
  new Response(JSON.stringify(obj), { status, headers: { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' } });

const enc = new TextEncoder();
async function hmac(key, msg) {
  const k = await crypto.subtle.importKey('raw', enc.encode(key), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  const sig = new Uint8Array(await crypto.subtle.sign('HMAC', k, enc.encode(msg)));
  return [...sig].map(x => x.toString(16).padStart(2, '0')).join('');
}
function same(a, b) {
  if (a.length !== b.length) return false;
  let r = 0;
  for (let i = 0; i < a.length; i++) r |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return r === 0;
}
async function tokenOk(env, tok) {
  if (!env.ADMIN_PASSWORD || !tok) return false;
  const [exp, sig] = tok.split('.');
  if (!sig || !(Number(exp) > Date.now())) return false;
  return same(sig, await hmac(env.ADMIN_PASSWORD, 'admin:' + exp));
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);

    if (url.pathname === '/api/photos' && req.method === 'GET') {
      const out = [];
      let cursor;
      do {
        const l = await env.PHOTOS.list({ cursor });
        for (const k of l.keys) {
          if (!/^[a-f0-9]{16}$/.test(k.name)) continue;
          out.push({ id: k.name, url: '/uploads/' + k.name + '.jpg', caption: k.metadata?.caption || '', created: k.metadata?.created || 0 });
        }
        cursor = l.list_complete ? undefined : l.cursor;
      } while (cursor);
      out.sort((a, b) => b.created - a.created);
      return json({ photos: out });
    }

    if (url.pathname === '/api/photos' && req.method === 'POST') {
      if (!(req.headers.get('content-type') || '').startsWith('image/jpeg')) return json({ error: 'Nur JPEG.' }, 415);
      const body = await req.arrayBuffer();
      const b = new Uint8Array(body);
      if (body.byteLength > MAX_BYTES) return json({ error: 'Datei zu groß.' }, 413);
      if (body.byteLength < 1000 || b[0] !== 0xff || b[1] !== 0xd8 || b[2] !== 0xff) return json({ error: 'Kein gültiges Foto.' }, 400);
      let caption = '';
      try { caption = decodeURIComponent(req.headers.get('x-caption') || ''); } catch {}
      caption = caption.replace(/[\u0000-\u001f\u007f]/g, '').trim().slice(0, 40);
      const id = [...crypto.getRandomValues(new Uint8Array(8))].map(x => x.toString(16).padStart(2, '0')).join('');
      const created = Date.now();
      await env.PHOTOS.put(id, body, { metadata: { caption, created } });
      return json({ id, url: '/uploads/' + id + '.jpg', caption, created }, 201);
    }

    if (url.pathname === '/api/admin/login' && req.method === 'POST') {
      if (!env.ADMIN_PASSWORD) return json({ error: 'Admin ist nicht eingerichtet.' }, 403);
      const ip = req.headers.get('cf-connecting-ip') || 'x';
      const rlKey = 'rl:' + ip;
      const tries = Number(await env.PHOTOS.get(rlKey)) || 0;
      if (tries >= 8) return json({ error: 'Zu viele Versuche, bitte später erneut probieren.' }, 429);
      let body = {};
      try { body = await req.json(); } catch {}
      const norm = s => String(s || '').trim().toLowerCase();
      const ok = same(await hmac('cmp', norm(body.password)), await hmac('cmp', norm(env.ADMIN_PASSWORD)));
      if (!ok) {
        await env.PHOTOS.put(rlKey, String(tries + 1), { expirationTtl: 600 });
        return json({ error: 'Falsches Passwort.' }, 401);
      }
      const exp = Date.now() + 12 * 3600 * 1000;
      return json({ token: exp + '.' + await hmac(env.ADMIN_PASSWORD, 'admin:' + exp) });
    }

    const del = url.pathname.match(/^\/api\/photos\/([a-f0-9]{16})$/);
    if (del && req.method === 'DELETE') {
      if (!(await tokenOk(env, (req.headers.get('authorization') || '').replace(/^Bearer /, '')))) return json({ error: 'Nicht angemeldet.' }, 401);
      await env.PHOTOS.delete(del[1]);
      return json({ ok: true });
    }

    const up = url.pathname.match(/^\/uploads\/([a-f0-9]{16})\.jpg$/);
    if (up && req.method === 'GET') {
      const data = await env.PHOTOS.get(up[1], 'arrayBuffer');
      if (!data) return new Response('Nicht gefunden', { status: 404 });
      return new Response(data, { headers: { 'Content-Type': 'image/jpeg', 'Cache-Control': 'public, max-age=31536000, immutable', 'X-Content-Type-Options': 'nosniff' } });
    }

    if (url.pathname === '/' || url.pathname === '/index.html') {
      return new Response(page, { headers: { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-cache', 'X-Content-Type-Options': 'nosniff' } });
    }
    return new Response('Nicht gefunden', { status: 404 });
  }
};
