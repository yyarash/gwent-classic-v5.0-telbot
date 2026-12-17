// Exercises the real offline.js in Node with stubbed browser APIs.
// Run: node tests/test_offline.js
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

const sleep = ms => new Promise(r => setTimeout(r, ms));
const manifest = JSON.parse(fs.readFileSync(__dirname + "/../assets-manifest.json", "utf8"));

function makeEl(tag) {
    const el = {
        tag, children: [], style: {}, dataset: {}, textContent: "", disabled: false, checked: false,
        value: "", name: "", _handlers: {}, _byId: {}, _inputs: [], _spans: [],
        appendChild(c) { el.children.push(c); return c; },
        addEventListener(t, f) { (el._handlers[t] = el._handlers[t] || []).push(f); },
        click() { if (el.onclick) el.onclick(); (el._handlers.click || []).forEach(f => f()); },
        set innerHTML(h) {
            el._html = h;
            for (const m of h.matchAll(/id="([^"]+)"/g)) el._byId[m[1]] = makeEl("div");
            for (const m of h.matchAll(/<input[^>]*name="([^"]+)"[^>]*value="([^"]+)"/g)) {
                const inp = makeEl("input"); inp.name = m[1]; inp.value = m[2]; el._inputs.push(inp);
            }
            for (const m of h.matchAll(/data-q="([^"]+)"/g)) {
                const s = makeEl("span"); s.dataset.q = m[1]; el._spans.push(s);
            }
        },
        get innerHTML() { return el._html || ""; },
        querySelector(sel) {
            if (sel.startsWith("#")) return el._byId[sel.slice(1)] || null;
            const nm = sel.match(/name="([^"]+)"/);
            if (nm) {
                const val = sel.match(/\[value="([^"]+)"/);
                const list = el._inputs.filter(i => i.name === nm[1]);
                if (val) return list.find(i => i.value === val[1]) || null;
                if (sel.includes(":checked")) return list.find(i => i.checked) || null;
                return list[0] || null;
            }
            return null;
        },
        querySelectorAll(sel) { return sel === ".off-sz" ? el._spans : []; },
    };
    return el;
}

function makeContext(shared) {
    const fsMap = shared.fsMap;   // path -> string|Buffer, the fake on-device storage
    const opfsRoot = {
        kind: "directory", name: "",
        async getDirectoryHandle(name, opts) {
            if (!fsMap.has("dir:" + name) && !(opts && opts.create)) throw new Error("no dir");
            fsMap.set("dir:" + name, true);
            return makeDir(name);
        },
    };
    function makeDir(prefix) {
        return {
            kind: "directory", name: prefix,
            async getDirectoryHandle(name, opts) {
                const key = "dir:" + prefix + "/" + name;
                if (!fsMap.has(key) && !(opts && opts.create)) throw new Error("no dir");
                fsMap.set(key, true);
                return makeDir(prefix + "/" + name);
            },
            async getFileHandle(name, opts) {
                const key = "file:" + prefix + "/" + name;
                if (!fsMap.has(key) && !(opts && opts.create)) throw new Error("no file");
                return {
                    async getFile() {
                        const v = fsMap.get(key);
                        const buf = Buffer.isBuffer(v) ? v : Buffer.from(String(v));
                        return { size: buf.length, text: async () => buf.toString(), arrayBuffer: async () => buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength) };
                    },
                    async createWritable() {
                        let chunks = [];
                        return {
                            async write(d) { chunks.push(Buffer.isBuffer(d) ? d : Buffer.from(typeof d === "string" ? d : new Uint8Array(d))); },
                            async close() { fsMap.set(key, Buffer.concat(chunks)); },
                        };
                    },
                };
            },
            async values() {
                const out = [];
                for (const k of fsMap.keys()) if (k.startsWith("file:" + prefix + "/")) out.push({ kind: "file" });
                return { [Symbol.asyncIterator]: async function* () { yield* out; }, forEach(f) { out.forEach(f); } };
            },
        };
    }
    const idbStore = shared.idbStore;
    const ctx = {
        console, setTimeout, clearTimeout, Promise, JSON, Math, Array, Object, Error, Buffer, URL,
        location: { protocol: "https:" },
        localStorage: {
            _m: shared.localStorage,
            getItem(k) { return shared.localStorage.has(k) ? shared.localStorage.get(k) : null; },
            setItem(k, v) { shared.localStorage.set(k, v); },
        },
        indexedDB: {
            open() {
                const rq = {};
                const store = {
                    get(k) {
                        const r = {};
                        setTimeout(() => { r.result = idbStore.has(k) ? idbStore.get(k) : undefined; if (r.onsuccess) r.onsuccess(); });
                        return r;
                    },
                    put(v, k) {
                        const r = {};
                        setTimeout(() => { idbStore.set(k, v); if (r.onsuccess) r.onsuccess(); });
                        return r;
                    },
                };
                setTimeout(() => {
                    rq.result = { transaction() { return { objectStore() { return store; } }; } };
                    if (rq.onsuccess) rq.onsuccess();
                });
                return rq;
            },
        },
        navigator: {
            serviceWorker: {
                ready: Promise.resolve(),
                get controller() { return shared.swController; },
                addEventListener() { },
            },
            storage: {
                persist: async () => true,
                getDirectory: async () => opfsRoot,
            },
        },
        caches: { open: async () => ({ keys: async () => [], match: async () => null, put: async () => { } }) },
        fetch: async (url) => {
            if (String(url).includes("assets-manifest.json"))
                return { ok: true, json: async () => manifest };
            return { ok: true, arrayBuffer: async () => new Uint8Array(10).buffer };
        },
        document: {
            readyState: "complete", body: makeEl("body"),
            createElement: t => makeEl(t),
            addEventListener() { },
        },
    };
    ctx.window = ctx;
    ctx.self = ctx;
    ctx.globalThis = ctx;
    ctx.MessageChannel = class {
        constructor() {
            this.port1 = {};
            this.port2 = { postMessage: (data) => { if (this.port1.onmessage) this.port1.onmessage({ data }); } };
        }
    };
    shared.swController = {
        postMessage(msg, ports) {
            setTimeout(() => ports[0].postMessage({ mode: "stream", backend: null, quality: "med", saved: 0, err: null }), 0);
        },
    };
    ctx._loadListeners = [];
    ctx.window.addEventListener = (t, f) => { if (t === "load") ctx._loadListeners.push(f); };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(__dirname + "/../storage.js", "utf8"), ctx);
    vm.runInContext(fs.readFileSync(__dirname + "/../offline.js", "utf8"), ctx);
    return ctx;
}

function findBox(ctx) {
    // the dialog is the div appended to body with id off-dlg
    return ctx.document.body.children.find(c => c._byId && c._byId["off-go"]);
}

async function main() {
    // --- 1. first visit: the window opens by itself ---
    let shared = { fsMap: new Map(), idbStore: new Map(), localStorage: new Map() };
    let ctx = makeContext(shared);
    await sleep(1200);   // init() opens the window by itself, shortly after load — no second load event
    let box = findBox(ctx);
    assert(box, "dialog element exists");
    assert.strictEqual(box.style.display, "flex", "first visit opens the choice window");
    assert.strictEqual(box.querySelector("#off-close").style.display, "none", "the first choice cannot be closed without choosing");
    box.querySelector("#off-close").click();
    assert.strictEqual(box.style.display, "flex", "closing is refused until a choice is made");

    // --- 2. choose Save once (on-device storage here: no folder picker in this stub) ---
    const setChoice = (name, value) => {
        const inp = box.querySelector('input[name="' + name + '"][value="' + value + '"]');
        assert(inp, "choice " + name + "=" + value + " exists");
        box.querySelectorAll && box._inputs.filter(i => i.name === name).forEach(i => { i.checked = false; });
        inp.checked = true;
    };
    setChoice("off-mode", "save");
    setChoice("off-q", "med");
    box.querySelector("#off-go").click();
    // wait for the whole download to finish and be verified
    let done = false;
    for (let i = 0; i < 200 && !done; i++) {
        await sleep(100);
        done = shared.idbStore.get("config") && shared.idbStore.get("config").done === true;
    }
    assert(done, "download finishes and is marked done");
    await sleep(300);   // the window closes one step after the save is recorded
    const cfg = shared.idbStore.get("config");
    assert.strictEqual(cfg.mode, "saved");
    assert.strictEqual(cfg.backend, "opfs", "no folder picker here, so on-device storage is used");
    assert(shared.fsMap.has("file:Gwent/.gwent-complete.json"), "the completion marker was written");
    const marker = JSON.parse(shared.fsMap.get("file:Gwent/.gwent-complete.json").toString());
    assert.strictEqual(marker.files, 1992, "marker covers every manifest file");
    assert.strictEqual(marker.quality, "med");
    const savedFiles = [...shared.fsMap.keys()].filter(k => k.startsWith("file:Gwent/") && !k.endsWith(MARKER)).length;
    assert.strictEqual(savedFiles, 1992, "every file was written to the Gwent folder");
    assert.strictEqual(box.style.display, "none", "once saved, the window closes by itself so the game can start");

    // --- 3. second visit: the save is verified, the window stays shut ---
    const ctx2 = makeContext(shared);
    await sleep(1200);
    const box2 = findBox(ctx2);
    // (the stub does not parse cssText, so an untouched window reads as undefined, not "none")
    assert.notStrictEqual(box2.style.display, "flex", "a verified save does not ask again");

    // --- 4. stream choice: nothing is saved, nothing is asked again ---
    shared = { fsMap: new Map(), idbStore: new Map(), localStorage: new Map() };
    ctx = makeContext(shared);
    await sleep(1200);
    box = findBox(ctx);
    setChoice("off-mode", "stream");
    box.querySelector("#off-go").click();
    await sleep(300);
    assert.strictEqual(shared.idbStore.get("config").mode, "stream");
    assert.strictEqual(box.style.display, "none", "stream choice closes the window");
    assert.strictEqual([...shared.fsMap.keys()].length, 0, "streaming saves nothing");

    // --- 5. legacy migration: an old download keeps its files ---
    shared = { fsMap: new Map(), idbStore: new Map(),
        localStorage: new Map([["gwent-pics", JSON.stringify({ quality: "high", mode: "all", done: true })]]) };
    ctx = makeContext(shared);
    await sleep(300);
    assert.strictEqual(shared.idbStore.get("config").mode, "saved");
    assert.strictEqual(shared.idbStore.get("config").backend, "cache");
    assert.strictEqual(shared.idbStore.get("config").quality, "high");

    console.log("ALL OFFLINE CHECKS PASSED");
}
const MARKER = ".gwent-complete.json";
main().catch(e => { console.error(e); process.exit(1); });
