/* Serves the game's pictures, sounds and fonts from the device when they were saved once,
 * or fetches them from the network when the player chose to stream.
 *
 * How a file is found (saved mode): the game always asks for img/<folder>/<name>.jpg|png.
 * Depending on the quality the player chose, this script answers with the original, or
 * with the smaller copy from img-med/ or img-low/ (WebP) — see storage.js, shared with
 * the page, so both sides agree on the path. Where the saved copy lives depends on the
 * backend the player chose: a folder they picked ("Gwent"), the browser's on-device
 * storage, or the older browser cache (players who downloaded before this change).
 * Code files (html/js/css) are fetched fresh when online, so updates never get stuck
 * behind an old copy.
 */
importScripts("storage.js");

const ASSETS = "gwent-assets-v2";
const CODE = "gwent-code-v1";
const CONF = "gwent-config-v1";
const SCOPE = self.registration.scope;                 // ends with "/"
const ASSET_RE = /\.(png|jpe?g|webp|gif|svg|ico|mp3|ogg|wav|m4a|woff2?|ttf|otf)$/i;
const IMG_RE = /\.(png|jpe?g)$/i;
let config = null;                                     // { mode: "saved"|"stream", backend, quality }
let dirHandle = null, dirPending = null, dirFailedAt = 0;

async function loadConfig() {
    if (config) return config;
    try {
        const r = await (await caches.open(CONF)).match(SCOPE + "__config");
        if (r) config = await r.json();
    } catch (e) { }
    if (!config || (config.mode !== "saved" && config.mode !== "stream")) {
        // players from before this change only stored a quality: their files are in the cache
        let q = null;
        try {
            const r = await (await caches.open(CONF)).match(SCOPE + "__quality");
            if (r) q = (await r.text()).trim();
        } catch (e) { }
        config = q ? { mode: "saved", backend: "cache", quality: q } : { mode: "stream", backend: null, quality: "med" };
    }
    return config;
}
async function saveConfig(c) {
    config = c;
    try { await (await caches.open(CONF)).put(SCOPE + "__config", new Response(JSON.stringify(c))); } catch (e) { }
}

// ---- the picked folder (Chrome/Edge): its handle lives in IndexedDB, readable from here ----
function openIDB() {
    return new Promise((res, rej) => {
        const rq = indexedDB.open("gwent-storage", 1);
        rq.onsuccess = () => res(rq.result);
        rq.onerror = () => rej(rq.error);
    });
}
// The picked folder. A failed look is not remembered for good (it used to be: one early miss, before the page had
// stored the folder, switched saved pictures off until the browser restarted this worker). Failures are retried
// after a short pause, and requests that arrive together share one look.
function getDirHandle() {
    if (dirHandle) return Promise.resolve(dirHandle);
    if (dirPending) return dirPending;
    if (Date.now() - dirFailedAt < 1500) return Promise.resolve(null);
    dirPending = (async () => {
        try {
            const db = await openIDB();
            const h = await new Promise((res, rej) => {
                const rq = db.transaction("meta").objectStore("meta").get("dir");
                rq.onsuccess = () => res(rq.result || null);
                rq.onerror = () => rej(rq.error);
            });
            if (h) dirHandle = await h.getDirectoryHandle("Gwent", { create: true });
        } catch (e) { dirHandle = null; }
        if (!dirHandle) dirFailedAt = Date.now();
        return dirHandle;
    })().finally(() => { dirPending = null; });
    return dirPending;
}
async function opfsDir(create) {
    try {
        const root = await navigator.storage.getDirectory();
        return await root.getDirectoryHandle("Gwent", { create: !!create });
    } catch (e) { return null; }
}
function walkDir(root, rel, create) {
    const parts = rel.split("/");
    let p = Promise.resolve(root);
    for (let i = 0; i < parts.length - 1; i++)
        p = p.then(d => d.getDirectoryHandle(parts[i], { create: !!create }));
    return p;
}
async function readFromDir(root, rel) {
    if (!root) return null;
    try {
        const d = await walkDir(root, rel, false);
        const fh = await d.getFileHandle(rel.split("/").pop());
        const f = await fh.getFile();
        return new Response(f, { headers: { "Content-Type": f.type || "application/octet-stream" } });
    } catch (e) { return null; }
}
async function writeToDir(root, rel, res) {
    if (!root) return false;
    try {
        const d = await walkDir(root, rel, true);
        const fh = await d.getFileHandle(rel.split("/").pop(), { create: true });
        const w = await fh.createWritable();
        await w.write(await res.arrayBuffer());
        await w.close();
        return true;
    } catch (e) { lastErr = rel + " :: " + e; return false; }
}
async function countDir(root) {
    if (!root) return 0;
    let n = 0;
    async function walk(d) {
        for await (const h of d.values()) { if (h.kind === "file") n++; else await walk(h); }
    }
    try { await walk(root); } catch (e) { }
    return n;
}

async function readBackend(rel, cfg) {
    if (cfg.backend === "folder") return readFromDir(await getDirHandle(), rel);
    if (cfg.backend === "opfs") return readFromDir(await opfsDir(false), rel);
    if (cfg.backend === "cache") {
        try { return await (await caches.open(ASSETS)).match(SCOPE + rel); } catch (e) { return null; }
    }
    return null;
}
async function writeBackend(rel, res, cfg) {
    if (cfg.backend === "folder") return writeToDir(await getDirHandle(), rel, res);
    if (cfg.backend === "opfs") return writeToDir(await opfsDir(true), rel, res);
    if (cfg.backend === "cache") {
        try { await (await caches.open(ASSETS)).put(SCOPE + rel, res); return true; }
        catch (e) { lastErr = rel + " :: " + e; return false; }
    }
    return false;
}
async function savedCount(cfg) {
    if (cfg.backend === "cache") {
        try { return (await (await caches.open(ASSETS)).keys()).length; } catch (e) { return 0; }
    }
    if (cfg.backend === "opfs") return countDir(await opfsDir(false));
    if (cfg.backend === "folder") return countDir(await getDirHandle());
    return 0;
}

async function status() {
    const cfg = await loadConfig();
    return { mode: cfg.mode, backend: cfg.backend, quality: cfg.quality, saved: await savedCount(cfg), err: lastErr };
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
    if (d.type === "setConfig") {
        dirHandle = null; dirFailedAt = 0;      // the folder may have changed: look it up again
        job = saveConfig(d.config).then(status);
    }
    else if (d.type === "setQuality") job = loadConfig().then(async cfg => {
        cfg.quality = d.q; await saveConfig(cfg);
        if (cfg.backend === "cache") {   // keep only the chosen quality, to save space
            const cache = await caches.open(ASSETS);
            for (const k of await cache.keys()) {
                const rel = k.url.startsWith(SCOPE) ? k.url.slice(SCOPE.length).split("?")[0] : "";
                const t = rel.startsWith("img-med/") ? "med" : rel.startsWith("img-low/") ? "low" :
                    (rel.startsWith("img/") && IMG_RE.test(rel) ? "high" : null);
                if (t && t !== d.q) await cache.delete(k);
            }
        }
        return status();
    });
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
    const cfg = await loadConfig();
    const rel = req.url.startsWith(SCOPE) ? req.url.slice(SCOPE.length).split("?")[0] : null;
    if (cfg.mode !== "saved" || !rel) return fetch(req);   // streaming (or undecided): network only, save nothing
    const eff = self.GwentStorage.effectiveRel(rel, cfg.quality || "med");
    if (req.headers.has("range")) {                       // audio is often requested in pieces
        const hit = await readBackend(eff, cfg);
        if (hit) return rangeFrom(hit, req);
        fetch(req.url).then(r => { if (r.status === 200) writeBackend(eff, r, cfg); }).catch(() => { });
        return fetch(req);
    }
    const hit = await readBackend(eff, cfg);
    if (hit) return fresh(hit);
    try {
        const r = await fetch(SCOPE + eff);
        if (r.status === 200) { await writeBackend(eff, r.clone(), cfg); return fresh(r); }
    } catch (e) { }
    if (eff !== rel) {
        // the smaller copy is missing or unreachable: fall back to the original picture,
        // but save it under the smaller copy's path, so the next visit finds it there
        try {
            const r = await fetch(req.url);
            if (r.status === 200) { await writeBackend(eff, r.clone(), cfg); return fresh(r); }
        } catch (e) { }
    }
    return fetch(req.url);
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
