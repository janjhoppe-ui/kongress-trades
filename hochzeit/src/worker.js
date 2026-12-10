import page from './page.js';

// Alle Fotos liegen in einer Durable Object Datenbank (SQLite). Sie ist sofort konsistent
// und im kostenlosen Cloudflare Tarif enthalten.
const MAX_BYTES = 1536 * 1024;
const json = (obj, status = 200) =>
  new Response(JSON.stringify(obj), { status, headers: { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' } });

export class Store {
  constructor(state) {
    this.sql = state.storage.sql;
    this.sql.exec('CREATE TABLE IF NOT EXISTS photos (id TEXT PRIMARY KEY, caption TEXT, created INTEGER, data BLOB)');
    this.sql.exec('CREATE TABLE IF NOT EXISTS tries (ip TEXT PRIMARY KEY, n INTEGER, t INTEGER)');
  }
  async fetch(req) {
    const u = new URL(req.url);
    const id = u.searchParams.get('id');
    if (u.pathname === '/list') {
      return json(this.sql.exec('SELECT id, caption, created FROM photos ORDER BY created DESC').toArray());
    }
    if (u.pathname === '/add') {
      this.sql.exec('INSERT INTO photos VALUES (?, ?, ?, ?)', id, u.searchParams.get('caption') || '', Date.now(), await req.arrayBuffer());
      return json({ ok: true });
    }
    if (u.pathname === '/get') {
      const row = this.sql.exec('SELECT data FROM photos WHERE id = ?', id).toArray()[0];
      return row ? new Response(row.data) : new Response('', { status: 404 });
    }
    if (u.pathname === '/del') {
      this.sql.exec('DELETE FROM photos WHERE id = ?', id);
      return json({ ok: true });
    }
    // Zugriffsbremse für den Admin Login
    const ip = u.searchParams.get('ip') || 'x';
    const row = this.sql.exec('SELECT n, t FROM tries WHERE ip = ?', ip).toArray()[0];
    const n = row && Date.now() - row.t < 600000 ? row.n : 0;
    if (u.pathname === '/tries') return json({ n });
    if (u.pathname === '/fail') {
      this.sql.exec('INSERT OR REPLACE INTO tries VALUES (?, ?, ?)', ip, n + 1, Date.now());
      return json({ n: n + 1 });
    }
    return new Response('', { status: 404 });
  }
}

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
    const store = env.STORE.get(env.STORE.idFromName('main'));
    const call = (path, init) => store.fetch('https://store' + path, init);

    if (url.pathname === '/api/photos' && req.method === 'GET') {
      const rows = await (await call('/list')).json();
      return json({ photos: rows.map(r => ({ id: r.id, url: '/uploads/' + r.id + '.jpg', caption: r.caption, created: r.created })) });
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
      await call('/add?id=' + id + '&caption=' + encodeURIComponent(caption), { method: 'POST', body });
      return json({ id, url: '/uploads/' + id + '.jpg', caption, created: Date.now() }, 201);
    }

    if (url.pathname === '/api/admin/login' && req.method === 'POST') {
      if (!env.ADMIN_PASSWORD) return json({ error: 'Admin ist nicht eingerichtet.' }, 403);
      const ip = encodeURIComponent(req.headers.get('cf-connecting-ip') || 'x');
      const { n } = await (await call('/tries?ip=' + ip)).json();
      if (n >= 8) return json({ error: 'Zu viele Versuche, bitte später erneut probieren.' }, 429);
      let body = {};
      try { body = await req.json(); } catch {}
      const norm = s => String(s || '').trim().toLowerCase();
      const ok = same(await hmac('cmp', norm(body.password)), await hmac('cmp', norm(env.ADMIN_PASSWORD)));
      if (!ok) { await call('/fail?ip=' + ip); return json({ error: 'Falsches Passwort.' }, 401); }
      const exp = Date.now() + 12 * 3600 * 1000;
      return json({ token: exp + '.' + await hmac(env.ADMIN_PASSWORD, 'admin:' + exp) });
    }

    const del = url.pathname.match(/^\/api\/photos\/([a-f0-9]{16})$/);
    if (del && req.method === 'DELETE') {
      if (!(await tokenOk(env, (req.headers.get('authorization') || '').replace(/^Bearer /, '')))) return json({ error: 'Nicht angemeldet.' }, 401);
      await call('/del?id=' + del[1]);
      return json({ ok: true });
    }

    const up = url.pathname.match(/^\/uploads\/([a-f0-9]{16})\.jpg$/);
    if (up && req.method === 'GET') {
      const r = await call('/get?id=' + up[1]);
      if (!r.ok) return new Response('Nicht gefunden', { status: 404 });
      return new Response(r.body, { headers: { 'Content-Type': 'image/jpeg', 'Cache-Control': 'public, max-age=31536000, immutable', 'X-Content-Type-Options': 'nosniff' } });
    }

    if (url.pathname === '/' || url.pathname === '/index.html') {
      return new Response(page, { headers: { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-cache', 'X-Content-Type-Options': 'nosniff' } });
    }
    return new Response('Nicht gefunden', { status: 404 });
  }
};
