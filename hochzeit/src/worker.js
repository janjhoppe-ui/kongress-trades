import page from './page.js';
// Cloudflare Worker. Die Seite kommt aus ./public, die Fotos liegen in Workers KV (kostenlos).
const MAX_BYTES = 2 * 1024 * 1024;
const json = (obj, status = 200) =>
  new Response(JSON.stringify(obj), { status, headers: { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' } });

export default {
  async fetch(req, env) {
    const url = new URL(req.url);

    if (url.pathname === '/api/photos' && req.method === 'GET') {
      const out = [];
      let cursor;
      do {
        const l = await env.PHOTOS.list({ cursor });
        for (const k of l.keys) {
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

    const del = url.pathname.match(/^\/api\/photos\/([a-f0-9]{16})$/);
    if (del && req.method === 'DELETE') {
      if (!env.ADMIN_TOKEN || req.headers.get('x-admin-token') !== env.ADMIN_TOKEN) return json({ error: 'Nicht erlaubt.' }, 403);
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
