/* Saves pictures, sounds and fonts in the browser so later visits load from the device.
 *
 * Picture quality: the game always asks for img/<folder>/<name>.jpg|png. Depending on the quality
 * the player chose (high / med / low) this script quietly answers with the original, or with the
 * smaller copy from img-med/ or img-low/ (WebP). The game's own code is not involved.
 * Code files (html/js/css) are fetched fresh when online, so updates never get stuck behind an old copy.
 */
const ASSETS = "gwent-assets-v2";
const CODE = "gwent-code-v1";
const CONF = "gwent-config-v1";
const SCOPE = self.registration.scope;                 // ends with "/"
const ASSET_RE = /\.(png|jpe?g|webp|gif|svg|ico|mp3|ogg|wav|m4a|woff2?|ttf|otf)$/i;
const IMG_RE = /\.(png|jpe?g)$/i;
const filling = new Set();
let quality = null;                                    // "high" | "med" | "low"

async function getQuality() {
    if (quality) return quality;
    try {
        const r = await (await caches.open(CONF)).match(SCOPE + "__quality");
        if (r) quality = (await r.text()).trim();
    } catch (e) { }
    if (quality !== "high" && quality !== "low") quality = "med";   // medium unless the player chose otherwise
    return quality;
}

// which quality does a saved picture belong to?  (null = not a quality-dependent picture)
function tierOf(url) {
    const rel = url.startsWith(SCOPE) ? url.slice(SCOPE.length).split("?")[0] : "";
    if (rel.startsWith("img-med/")) return "med";
    if (rel.startsWith("img-low/")) return "low";
    if (rel.startsWith("img/") && IMG_RE.test(rel)) return "high";
    return null;
}

function effectiveUrl(url, q) {
    if (q === "high") return url;
    const rel = url.startsWith(SCOPE) ? url.slice(SCOPE.length).split("?")[0] : "";
    if (!rel.startsWith("img/") || rel.startsWith("img/sm_old/") || !IMG_RE.test(rel)) return url;
    return SCOPE + "img-" + q + "/" + rel.slice(4).replace(IMG_RE, ".webp");
}

async function setQuality(q) {
    if (q !== "high" && q !== "med" && q !== "low") return;
    quality = q;
    await (await caches.open(CONF)).put(SCOPE + "__quality", new Response(q));
    // keep only the chosen quality, to save space
    const cache = await caches.open(ASSETS);
    for (const k of await cache.keys()) { const t = tierOf(k.url); if (t && t !== q) await cache.delete(k); }
}

async function status() {
    const cache = await caches.open(ASSETS);
    const keys = await cache.keys();
    return { quality: await getQuality(), saved: keys.length, err: lastErr };
}

// On install, also save the page and its scripts/styles, so the very next visit works even offline.
async function precacheCode() {
    try {
        const cache = await caches.open(CODE);
        const idx = await fetch(SCOPE + "index.html", { cache: "reload" });
        if (!idx.ok) return;
        const html = await idx.clone().text();
        await cache.put(SCOPE + "index.html", idx.clone());
        await cache.put(SCOPE, idx);
        const urls = new Set([SCOPE + "assets-manifest.json"]);
        for (const m of html.matchAll(/(?:src|href)\s*=\s*["']([^"']+\.(?:js|css))["']/gi)) urls.add(new URL(m[1], SCOPE).href);
        await Promise.all([...urls].map(async u => {
            try { const r = await fetch(u, { cache: "reload" }); if (r.ok) await cache.put(u, r); } catch (e) { }
        }));
    } catch (e) { }
}
self.addEventListener("install", e => { self.skipWaiting(); e.waitUntil(precacheCode()); });
self.addEventListener("activate", e => e.waitUntil((async () => {
    for (const k of await caches.keys())
        if ((k.startsWith("gwent-assets-") && k !== ASSETS) || (k.startsWith("gwent-code-") && k !== CODE)) await caches.delete(k);
    await self.clients.claim();
})()));

self.addEventListener("message", e => {
    const d = e.data || {}, port = e.ports && e.ports[0];
    let job = null;
    if (d.type === "setQuality") job = setQuality(d.q).then(status);
    else if (d.type === "status") job = status();
    else if (d.type === "clear") job = (async () => { await caches.delete(ASSETS); return status(); })();
    if (job) e.waitUntil(job.then(r => port && port.postMessage(r), () => port && port.postMessage(null)));
});

// Answers carry "no-cache" so the browser's own memory cache never keeps showing a picture of the
// previous quality: it asks this script each time, and this script answers from the device.
function fresh(res) {
    if (!res || res.status !== 200) return res;
    const h = new Headers(res.headers);
    h.set("Cache-Control", "no-cache");
    return new Response(res.body, { status: res.status, statusText: res.statusText, headers: h });
}

let lastErr = null;
async function save(cache, url, res) { try { await cache.put(url, res); } catch (e) { lastErr = url + " :: " + e; /* storage full: skip */ } }

function rangeFrom(hit, req) {
    return hit.arrayBuffer().then(buf => {
        const m = /bytes=(\d*)-(\d*)/.exec(req.headers.get("range") || "");
        const s = m && m[1] ? parseInt(m[1], 10) : 0;
        const e = Math.min(m && m[2] ? parseInt(m[2], 10) : buf.byteLength - 1, buf.byteLength - 1);
        const part = buf.slice(s, e + 1);
        return new Response(part, { status: 206, headers: {
            "Content-Type": hit.headers.get("Content-Type") || "audio/mpeg",
            "Content-Range": "bytes " + s + "-" + e + "/" + buf.byteLength,
            "Content-Length": String(part.byteLength) } });
    });
}

async function assetFirst(req) {
    const cache = await caches.open(ASSETS);
    if (req.headers.has("range")) {                       // audio is often requested in pieces
        const hit = await cache.match(req.url);
        if (hit) return rangeFrom(hit, req);
        if (!filling.has(req.url)) {
            filling.add(req.url);
            fetch(req.url).then(r => r.status === 200 && save(cache, req.url, r)).catch(() => { }).then(() => filling.delete(req.url));
        }
        return fetch(req);
    }
    const q = await getQuality();
    const eff = effectiveUrl(req.url, q);
    const hit = await cache.match(eff);
    if (hit) return fresh(hit);
    if (eff !== req.url) {
        try {
            const r = await fetch(eff);
            if (r.status === 200) { save(cache, eff, r.clone()); return fresh(r); }
        } catch (e) { }
        // the smaller copy is missing or unreachable: fall back to the original picture
    }
    const res = await fetch(req.url);
    if (res.status === 200) save(cache, req.url, res.clone());
    return fresh(res);
}

async function codeFirst(req) {
    const cache = await caches.open(CODE);
    try {
        const res = await fetch(req);
        if (res.status === 200) save(cache, req.url, res.clone());
        return res;
    } catch (e) {
        const hit = await cache.match(req.url) || await cache.match(req.url.split("?")[0]);
        if (hit) return hit;
        throw e;
    }
}

self.addEventListener("fetch", e => {
    const req = e.request;
    if (req.method !== "GET") return;
    const url = new URL(req.url);
    if (url.origin !== location.origin) return;
    if (ASSET_RE.test(url.pathname)) e.respondWith(assetFirst(req));
    else if (/\.(html|js|css|json)$/i.test(url.pathname) || url.pathname.endsWith("/")) e.respondWith(codeFirst(req));
});
