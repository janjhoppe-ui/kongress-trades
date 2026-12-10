// Cloudflare Worker. Die Seite kommt aus ./public, die Fotos liegen in R2.
const MAX_BYTES = 6 * 1024 * 1024;
const json = (obj, status = 200) =>
  new Response(JSON.stringify(obj), { status, headers: { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' } });

export default {
  async fetch(req, env) {
    const url = new URL(req.url);

    if (url.pathname === '/api/photos' && req.method === 'GET') {
      const out = [];
      let cursor;
      do {
        const l = await env.PHOTOS.list({ cursor, include: ['customMetadata'] });
        for (const o of l.objects) {
          out.push({ id: o.key.replace(/\.jpg$/, ''), url: '/uploads/' + o.key, caption: o.customMetadata?.caption || '', created: o.uploaded.getTime() });
        }
        cursor = l.truncated ? l.cursor : undefined;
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
      await env.PHOTOS.put(id + '.jpg', body, { httpMetadata: { contentType: 'image/jpeg' }, customMetadata: { caption } });
      return json({ id, url: '/uploads/' + id + '.jpg', caption, created: Date.now() }, 201);
    }

    const del = url.pathname.match(/^\/api\/photos\/([a-f0-9]{16})$/);
    if (del && req.method === 'DELETE') {
      if (!env.ADMIN_TOKEN || req.headers.get('x-admin-token') !== env.ADMIN_TOKEN) return json({ error: 'Nicht erlaubt.' }, 403);
      await env.PHOTOS.delete(del[1] + '.jpg');
      return json({ ok: true });
    }

    const up = url.pathname.match(/^\/uploads\/([a-f0-9]{16}\.jpg)$/);
    if (up && req.method === 'GET') {
      const o = await env.PHOTOS.get(up[1]);
      if (!o) return new Response('Nicht gefunden', { status: 404 });
      return new Response(o.body, { headers: { 'Content-Type': 'image/jpeg', 'Cache-Control': 'public, max-age=31536000, immutable', 'X-Content-Type-Options': 'nosniff' } });
    }

    return env.ASSETS.fetch(req);
  }
};
