// Keeps the finished films for zeraphim.tech in Cloudflare R2. Every request needs the films key, which the site and the
// PCs get by unlocking it with the site's login. A <video> can't send a key, so it gets a link that is signed and runs out.
const KEY_HASH = "@@HASH@@";                              // SHA-256 of the films key, which is random and 32 bytes long
const PAGE = "https://zeraphim.tech";
const CAP = 9.5e9;                                       // stop before the 10 GB that are free
const PART = 50 * 1024 * 1024, LINK = 12 * 3600;         // bytes per upload piece, seconds a video link works
const ID = /^town2?-[a-z0-9-]{1,60}$/, VERSION = /^[0-9a-f-]{36}$/;

const hex = b => [...new Uint8Array(b)].map(x => x.toString(16).padStart(2, "0")).join("");
const text = s => new TextEncoder().encode(s);
class Stop extends Error { constructor(status, message) { super(message); this.status = status; } }

async function signer(env) {
  let o = await env.FILMS.get("secret");
  if (!o) { await env.FILMS.put("secret", crypto.getRandomValues(new Uint8Array(32)), {onlyIf: {etagDoesNotMatch: "*"}}); o = await env.FILMS.get("secret"); }
  return crypto.subtle.importKey("raw", await o.arrayBuffer(), {name: "HMAC", hash: "SHA-256"}, false, ["sign", "verify"]);
}
async function all(env, prefix) {
  const out = []; let cursor;
  do { const r = await env.FILMS.list({prefix, cursor}); out.push(...r.objects); cursor = r.truncated ? r.cursor : null; } while (cursor);
  return out;
}
const read = async (env, name) => { const o = await env.FILMS.get(name); return o ? o.json() : null; };
const films = async env => (await Promise.all((await all(env, "meta/")).map(o => read(env, o.key)))).filter(Boolean);
async function used(env) {
  const old = Date.now() - 7 * 864e5;                    // R2 throws unfinished uploads away after 7 days
  const waiting = await Promise.all((await all(env, "pending/")).filter(o => o.uploaded > old).map(o => read(env, o.key)));
  return [...await all(env, "film/"), ...await all(env, "poster/"), ...waiting.filter(Boolean)].reduce((n, x) => n + x.size, 0);
}
const drop = (env, version) => env.FILMS.delete([`film/${version}.mp4`, `poster/${version}.jpg`]);

async function list(env, origin) {
  const k = await signer(env), until = Math.floor(Date.now() / 1000) + LINK;
  const link = async (kind, f, more = "") => `${origin}/${kind}/${f.version}?until=${until}${more}&sig=${hex(await crypto.subtle.sign("HMAC", k, text(`${kind}/${f.version}/${until}`)))}`;
  const out = await Promise.all((await films(env)).map(async f => ({...f, video: await link("film", f), poster: f.poster ? await link("poster", f) : null, download: await link("film", f, `&name=${encodeURIComponent(f.title)}`)})));
  return {films: out.sort((a, b) => b.added - a.added), used: await used(env), cap: CAP};
}

async function media(req, env, url, kind, version) {
  const until = Number(url.searchParams.get("until")), sig = (url.searchParams.get("sig") || "").match(/[0-9a-f]{2}/g);
  if (!sig || !(until > Date.now() / 1000) || !await crypto.subtle.verify("HMAC", await signer(env), Uint8Array.from(sig, x => parseInt(x, 16)), text(`${kind}/${version}/${until}`))) throw new Stop(403, "This link has run out. Reload the page.");
  const name = kind === "film" ? `film/${version}.mp4` : `poster/${version}.jpg`, ranged = req.headers.has("range");
  let o;
  try { o = req.method === "HEAD" ? await env.FILMS.head(name) : await env.FILMS.get(name, ranged ? {range: req.headers} : {}); } catch { throw new Stop(416, "No such part."); }
  if (!o) throw new Stop(404, "This film is gone.");
  const h = new Headers({"content-type": kind === "film" ? "video/mp4" : "image/jpeg", "accept-ranges": "bytes", "cache-control": "private, max-age=3600", etag: o.httpEtag, "x-content-type-options": "nosniff"});
  const title = url.searchParams.get("name");
  if (title) h.set("content-disposition", `attachment; filename="film.mp4"; filename*=UTF-8''${encodeURIComponent(title.replace(/[\\/:*?"<>|]/g, "").slice(0, 100) + ".mp4").replace(/['()]/g, escape)}`);
  let status = 200, length = o.size;
  if (ranged && o.range && req.method !== "HEAD") {
    const from = o.range.offset ?? Math.max(0, o.size - o.range.suffix); if (from >= o.size) throw new Stop(416, "No such part."); length = o.range.length ?? o.size - from;
    h.set("content-range", `bytes ${from}-${from + length - 1}/${o.size}`); status = 206;
  }
  h.set("content-length", length);
  return new Response(req.method === "HEAD" ? null : o.body, {status, headers: h});
}

async function begin(env, d) {
  if (!ID.test(d.id || "")) throw new Stop(400, "The id must look like town-17 or town2-34.");
  for (const k of ["title", "description"]) if (typeof d[k] !== "string" || !d[k].trim()) throw new Stop(400, `The ${k} is missing.`);
  if (!(d.size > 0)) throw new Stop(400, "The size is missing.");
  const now = await used(env);
  if (now + d.size > CAP) throw new Stop(507, `Not enough room: ${(now / 1e9).toFixed(1)} of ${CAP / 1e9} GB are used. Delete a film on the site first.`);
  const version = crypto.randomUUID(), up = await env.FILMS.createMultipartUpload(`film/${version}.mp4`, {httpMetadata: {contentType: "video/mp4"}});
  await env.FILMS.put(`pending/${version}`, JSON.stringify({id: d.id, title: d.title.trim().slice(0, 200), description: d.description.trim().slice(0, 5000), size: d.size, upload: up.uploadId}));
  return {version, part: PART};
}
async function finish(env, version, d) {
  const p = await read(env, `pending/${version}`); if (!p) throw new Stop(404, "No such upload.");
  const o = await env.FILMS.resumeMultipartUpload(`film/${version}.mp4`, p.upload).complete(d.parts);
  if (o.size !== p.size) { await drop(env, version); await env.FILMS.delete(`pending/${version}`); throw new Stop(400, "The film arrived incomplete. Send it again."); }
  if (d.poster) await env.FILMS.put(`poster/${version}.jpg`, Uint8Array.from(atob(d.poster), c => c.charCodeAt(0)), {httpMetadata: {contentType: "image/jpeg"}});
  const before = await read(env, `meta/${p.id}.json`), {upload, ...f} = p;
  await env.FILMS.put(`meta/${p.id}.json`, JSON.stringify({...f, version, poster: !!d.poster, added: Date.now(), uploaded: null}));
  await env.FILMS.delete(`pending/${version}`);
  if (before) await drop(env, before.version);           // the same episode again replaces the old file
  return {ok: true, replaced: !!before};
}

async function answer(req, env) {
  const url = new URL(req.url), [, what, id, n] = url.pathname.split("/"), m = req.method;
  if ((what === "film" || what === "poster") && VERSION.test(id || "") && (m === "GET" || m === "HEAD")) return media(req, env, url, what, id);
  const key = (req.headers.get("authorization") || "").replace(/^Bearer /, "");
  if (hex(await crypto.subtle.digest("SHA-256", text(key))) !== KEY_HASH) throw new Stop(401, "Not signed in.");
  if (what === "films" && !id && m === "GET") return Response.json(await list(env, url.origin));
  if (what === "films" && !id && m === "POST") return Response.json(await begin(env, await req.json()));
  if (what === "films" && ID.test(id || "")) {
    const f = await read(env, `meta/${id}.json`); if (!f) throw new Stop(404, "This film is gone.");
    if (m === "PATCH") { const d = await req.json(); await env.FILMS.put(`meta/${id}.json`, JSON.stringify({...f, uploaded: d.uploaded ? Date.now() : null})); return Response.json({ok: true}); }
    if (m === "DELETE") { await drop(env, f.version); await env.FILMS.delete(`meta/${id}.json`); return Response.json({ok: true}); }
  }
  if (what === "upload" && VERSION.test(id || "")) {
    if (m === "POST") return Response.json(await finish(env, id, await req.json()));
    const p = await read(env, `pending/${id}`); if (!p) throw new Stop(404, "No such upload.");
    const up = env.FILMS.resumeMultipartUpload(`film/${id}.mp4`, p.upload);
    if (m === "PUT" && n > 0 && n <= 200) return Response.json(await up.uploadPart(Number(n), req.body));
    if (m === "DELETE") { await up.abort(); await env.FILMS.delete(`pending/${id}`); return Response.json({ok: true}); }
  }
  throw new Stop(404, "Nothing here.");
}

export default {
  async fetch(req, env) {
    let r;
    if (req.method === "OPTIONS") r = new Response(null, {status: 204, headers: {"access-control-allow-methods": "GET, PATCH, DELETE", "access-control-allow-headers": "authorization, content-type", "access-control-max-age": "86400"}});
    else try { r = await answer(req, env); } catch (e) { if (!e.status) console.error(e); r = Response.json({error: e.status ? e.message : "Something went wrong."}, {status: e.status || 500}); }
    r = new Response(r.body, r); r.headers.set("access-control-allow-origin", env.PAGE || PAGE); r.headers.set("vary", "origin");
    return r;
  },
};
