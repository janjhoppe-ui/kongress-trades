// Kleiner Server ohne Abhängigkeiten. Speichert Fotos und liefert die Seite aus.
const http = require('http');
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const PORT = process.env.PORT || 3000;
const DATA = process.env.DATA_DIR || path.join(__dirname, 'data');
const ADMIN_PASSWORD = process.env.ADMIN_PASSWORD || '';
const PUBLIC = path.join(__dirname, 'public');
const UPLOADS = path.join(DATA, 'uploads');
const INDEX = path.join(DATA, 'photos.json');
const MAX_BYTES = 6 * 1024 * 1024;

fs.mkdirSync(UPLOADS, { recursive: true });
let photos = [];
try { photos = JSON.parse(fs.readFileSync(INDEX, 'utf8')); } catch { photos = []; }

function save() {
  fs.writeFileSync(INDEX + '.tmp', JSON.stringify(photos));
  fs.renameSync(INDEX + '.tmp', INDEX);
}

const MIME = {
  '.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8', '.svg': 'image/svg+xml',
  '.jpg': 'image/jpeg', '.png': 'image/png', '.ico': 'image/x-icon'
};

const hits = new Map(); // einfache Bremse gegen Spam
function limited(ip) {
  const now = Date.now();
  const list = (hits.get(ip) || []).filter(t => now - t < 10 * 60 * 1000);
  list.push(now);
  hits.set(ip, list);
  return list.length > 30;
}


const fails = new Map();
function failCount(ip) {
  const list = (fails.get(ip) || []).filter(t => Date.now() - t < 10 * 60 * 1000);
  fails.set(ip, list);
  return list.length;
}
function hmac(msg) { return crypto.createHmac('sha256', ADMIN_PASSWORD).update(msg).digest('hex'); }
function tokenOk(tok) {
  if (!ADMIN_PASSWORD || !tok) return false;
  const [exp, sig] = tok.split('.');
  if (!sig || !(Number(exp) > Date.now())) return false;
  const a = Buffer.from(sig), b = Buffer.from(hmac('admin:' + exp));
  return a.length === b.length && crypto.timingSafeEqual(a, b);
}

function json(res, code, obj) {
  res.writeHead(code, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
  res.end(JSON.stringify(obj));
}

function readBody(req) {
  return new Promise((resolve, reject) => {
    const chunks = []; let size = 0;
    req.on('data', c => {
      size += c.length;
      if (size > MAX_BYTES) { reject(new Error('too large')); req.destroy(); return; }
      chunks.push(c);
    });
    req.on('end', () => resolve(Buffer.concat(chunks)));
    req.on('error', reject);
  });
}

const server = http.createServer(async (req, res) => {
  res.setHeader('X-Content-Type-Options', 'nosniff');
  const url = new URL(req.url, 'http://x');
  const ip = req.headers['x-forwarded-for']?.split(',')[0].trim() || req.socket.remoteAddress;

  try {
    if (url.pathname === '/api/photos' && req.method === 'GET') {
      return json(res, 200, { photos });
    }

    if (url.pathname === '/api/photos' && req.method === 'POST') {
      if (limited(ip)) return json(res, 429, { error: 'Zu viele Uploads, bitte kurz warten.' });
      if (!(req.headers['content-type'] || '').startsWith('image/jpeg')) return json(res, 415, { error: 'Nur JPEG.' });
      const body = await readBody(req);
      if (body.length < 1000 || body[0] !== 0xff || body[1] !== 0xd8 || body[2] !== 0xff) {
        return json(res, 400, { error: 'Kein gültiges Foto.' });
      }
      let caption = '';
      try { caption = decodeURIComponent(req.headers['x-caption'] || ''); } catch { caption = ''; }
      caption = caption.replace(/[\u0000-\u001f\u007f]/g, '').trim().slice(0, 40);
      const id = crypto.randomBytes(8).toString('hex');
      fs.writeFileSync(path.join(UPLOADS, id + '.jpg'), body);
      const photo = { id, url: '/uploads/' + id + '.jpg', caption, created: Date.now() };
      photos.unshift(photo);
      save();
      return json(res, 201, photo);
    }

    if (url.pathname === '/api/admin/login' && req.method === 'POST') {
      if (!ADMIN_PASSWORD) return json(res, 403, { error: 'Admin ist nicht eingerichtet.' });
      if (failCount(ip) >= 8) return json(res, 429, { error: 'Zu viele Versuche, bitte später erneut probieren.' });
      let body = {};
      try { body = JSON.parse((await readBody(req)).toString() || '{}'); } catch {}
      const norm = s => crypto.createHash('sha256').update(String(s || '').trim().toLowerCase()).digest();
      if (!crypto.timingSafeEqual(norm(body.password), norm(ADMIN_PASSWORD))) {
        fails.set(ip, [...(fails.get(ip) || []), Date.now()]);
        await new Promise(r => setTimeout(r, 400));
        return json(res, 401, { error: 'Falsches Passwort.' });
      }
      const exp = Date.now() + 12 * 3600 * 1000;
      return json(res, 200, { token: exp + '.' + hmac('admin:' + exp) });
    }

    const del = url.pathname.match(/^\/api\/photos\/([a-f0-9]{16})$/);
    if (del && req.method === 'DELETE') {
      if (!tokenOk((req.headers.authorization || '').replace(/^Bearer /, ''))) return json(res, 401, { error: 'Nicht angemeldet.' });
      photos = photos.filter(p => p.id !== del[1]);
      save();
      fs.rmSync(path.join(UPLOADS, del[1] + '.jpg'), { force: true });
      return json(res, 200, { ok: true });
    }

    if (/^\/uploads\/[a-f0-9]{16}\.jpg$/.test(url.pathname)) {
      const file = path.join(UPLOADS, path.basename(url.pathname));
      if (!fs.existsSync(file)) { res.writeHead(404); return res.end(); }
      res.writeHead(200, { 'Content-Type': 'image/jpeg', 'Cache-Control': 'public, max-age=31536000, immutable' });
      return fs.createReadStream(file).pipe(res);
    }

    if (req.method !== 'GET') { res.writeHead(405); return res.end(); }
    let rel = url.pathname === '/' ? '/index.html' : url.pathname;
    const file = path.normalize(path.join(PUBLIC, rel));
    if (!file.startsWith(PUBLIC + path.sep) || !fs.existsSync(file) || !fs.statSync(file).isFile()) {
      res.writeHead(404); return res.end('Nicht gefunden');
    }
    res.writeHead(200, { 'Content-Type': MIME[path.extname(file)] || 'application/octet-stream' });
    fs.createReadStream(file).pipe(res);
  } catch (e) {
    if (!res.headersSent) json(res, 500, { error: 'Serverfehler' });
  }
});

server.listen(PORT, () => console.log('Läuft auf http://localhost:' + PORT));
