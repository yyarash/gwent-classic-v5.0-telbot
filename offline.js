/* "Pictures & sounds" window: choose the picture quality and whether to download everything now
 * or as you play. The saving itself is done by sw.js; this file is only the window and the progress bar. */
(function () {
    "use strict";
    if (!("serviceWorker" in navigator) || location.protocol.indexOf("http") !== 0) return;

    const KEY = "gwent-pics";
    const IDX = { high: 1, med: 2, low: 3 };
    const NAME = { high: "High", med: "Medium", low: "Low" };
    let conf = null, manifest = null, running = false, cancelled = false;
    try { conf = JSON.parse(localStorage.getItem(KEY)); } catch (e) { }
    const store = () => { try { localStorage.setItem(KEY, JSON.stringify(conf)); } catch (e) { } };
    const sleep = ms => new Promise(r => setTimeout(r, ms));
    const mb = n => (n / 1e6 >= 10 ? Math.round(n / 1e6) : (n / 1e6).toFixed(1)) + " MB";

    // ---- talking to the service worker ----
    async function controller() {
        const reg = await navigator.serviceWorker.ready;
        if (!navigator.serviceWorker.controller)
            await new Promise(r => { navigator.serviceWorker.addEventListener("controllerchange", () => r(), { once: true }); setTimeout(r, 5000); });
        return navigator.serviceWorker.controller || null;
    }
    async function ask(msg) {
        const w = await controller();
        if (!w) return null;
        return new Promise(res => {
            const ch = new MessageChannel();
            ch.port1.onmessage = e => res(e.data);
            w.postMessage(msg, [ch.port2]);
            setTimeout(() => res(null), 15000);
        });
    }
    async function loadManifest() {
        if (manifest) return manifest;
        try { manifest = await (await fetch("assets-manifest.json", { cache: "no-cache" })).json(); } catch (e) { manifest = null; }
        return manifest;
    }
    const totals = () => {
        const t = { high: 0, med: 0, low: 0 };
        if (manifest) for (const f of manifest.files) { t.high += f[1]; t.med += f[2]; t.low += f[3]; }
        return t;
    };

    // ---- the window ----
    const box = document.createElement("div");
    box.id = "off-dlg";
    box.style.cssText = "display:none;position:fixed;inset:0;z-index:99991;background:rgba(0,0,0,.82);align-items:center;justify-content:center;font-family:sans-serif;color:#e8c26a";
    box.innerHTML =
        '<div style="background:#1c1710;border:2px solid #8a6a22;border-radius:12px;padding:20px 24px;width:460px;max-width:94vw;font-size:14px">' +
        '<h2 style="margin:0 0 6px;font-size:20px;text-align:center">Pictures &amp; sounds</h2>' +
        '<div style="color:#cdbb8a;margin-bottom:10px;text-align:center">Save the game\'s files on this device, so it loads fast next time.</div>' +
        '<div style="font-weight:700;margin:8px 0 2px">Picture quality</div>' +
        '<label style="display:block;margin:3px 0"><input type="radio" name="off-q" value="high"> <b>High</b> – sharpest <span class="off-sz" data-q="high"></span></label>' +
        '<label style="display:block;margin:3px 0"><input type="radio" name="off-q" value="med"> <b>Medium</b> – recommended <span class="off-sz" data-q="med"></span></label>' +
        '<label style="display:block;margin:3px 0"><input type="radio" name="off-q" value="low"> <b>Low</b> – smallest, blurrier <span class="off-sz" data-q="low"></span></label>' +
        '<div style="font-weight:700;margin:12px 0 2px">Downloading</div>' +
        '<label style="display:block;margin:3px 0"><input type="radio" name="off-m" value="all"> Download everything now, then play from this device</label>' +
        '<label style="display:block;margin:3px 0"><input type="radio" name="off-m" value="go"> Download as I play (starts at once)</label>' +
        '<div id="off-bar" style="height:12px;background:#3a3122;border-radius:6px;margin:14px 0 4px;overflow:hidden"><div id="off-fill" style="height:100%;width:0;background:#e1b95a"></div></div>' +
        '<div id="off-txt" style="min-height:2.6em;color:#cdbb8a"></div>' +
        '<div style="text-align:center;margin-top:8px"><button id="off-go"></button> <button id="off-stop"></button> <button id="off-close"></button></div>' +
        '</div>';
    document.body.appendChild(box);
    const $ = s => box.querySelector(s);
    const primary = "background:#e1b95a;color:#1c1710;border:0;border-radius:8px;padding:8px 16px;font:700 14px sans-serif;margin:3px;cursor:pointer";
    const plain = "background:#3a3122;color:#e8c26a;border:1px solid #8a6a22;border-radius:8px;padding:7px 14px;font:600 13px sans-serif;margin:3px;cursor:pointer";
    $("#off-go").style.cssText = primary; $("#off-stop").style.cssText = plain; $("#off-close").style.cssText = plain;
    $("#off-go").textContent = "Start"; $("#off-stop").textContent = "Pause"; $("#off-close").textContent = "Close";
    $("#off-stop").style.display = "none";
    const say = t => { $("#off-txt").textContent = t; };
    const chosen = n => { const e = box.querySelector('input[name="' + n + '"]:checked'); return e && e.value; };
    const setChoice = (n, v) => { const e = box.querySelector('input[name="' + n + '"][value="' + v + '"]'); if (e) e.checked = true; };
    const progress = f => { $("#off-fill").style.width = Math.round(f * 100) + "%"; };

    async function refresh() {
        await loadManifest();
        const t = totals();
        box.querySelectorAll(".off-sz").forEach(s => { s.textContent = manifest ? "(" + mb(t[s.dataset.q]) + " in total)" : ""; });
        const st = await ask({ type: "status" });
        if (!running) {
            if (conf && conf.done) say("Saved on this device: " + NAME[conf.quality] + " quality, everything downloaded.");
            else if (st && st.saved) say(st.saved + " files saved on this device so far (" + NAME[st.quality] + " quality).");
            else say("");
        }
        updateButton();
    }

    function openDialog() {
        setChoice("off-q", (conf && conf.quality) || "med");
        setChoice("off-m", (conf && conf.mode) || "all");
        progress(conf && conf.done ? 1 : 0);
        box.style.display = "flex";
        refresh();
    }
    function closeDialog() {
        if (!conf) { conf = { quality: "med", mode: "go", done: false }; store(); }   // "decide later" = medium, as you play
        box.style.display = "none";
    }
    $("#off-close").onclick = closeDialog;
    $("#off-stop").onclick = () => { cancelled = true; $("#off-stop").disabled = true; };

    async function downloadAll(q) {
        const w = await controller();
        if (!w) { say("The saving helper is not active yet. Reload the page once and try again."); return false; }
        if (!(await loadManifest())) { say("Could not read the file list. Check your connection and try again."); return false; }
        try { if (navigator.storage && navigator.storage.persist) navigator.storage.persist(); } catch (e) { }
        running = true; cancelled = false;
        $("#off-go").disabled = true; $("#off-stop").style.display = ""; $("#off-stop").disabled = false;
        const files = manifest.files, ix = IDX[q], total = totals()[q], queue = files.slice();
        let got = 0, n = 0; const failed = [];
        const upd = () => { progress(total ? got / total : 1); say(n + " / " + files.length + " files  ·  " + mb(got) + " / " + mb(total) + (failed.length ? "  ·  " + failed.length + " failed" : "")); };
        upd();
        async function worker() {
            while (!cancelled) {
                const f = queue.shift(); if (!f) return;
                let ok = false;
                for (let a = 0; a < 3 && !ok && !cancelled; a++) {
                    try { const r = await fetch(f[0]); if (r.ok) { await r.arrayBuffer(); ok = true; } } catch (e) { }
                    if (!ok) await sleep(400 * (a + 1));
                }
                if (ok) { got += f[ix]; n++; } else if (!cancelled) failed.push(f[0]);
                upd();
            }
        }
        await Promise.all(Array.from({ length: 6 }, worker));
        running = false;
        $("#off-go").disabled = false; $("#off-stop").style.display = "none";
        if (cancelled) { say("Paused at " + n + " / " + files.length + " files. Press Start to continue; saved files are kept."); return false; }
        if (failed.length) { say(failed.length + " files could not be downloaded. Press Start to try those again."); return false; }
        progress(1); say("Done. Everything is saved on this device (" + NAME[q] + " quality). It will now load from here.");
        return true;
    }

    $("#off-go").onclick = async () => {
        if (running) return;
        const q = chosen("off-q") || "med", mode = chosen("off-m") || "all";
        const r = await ask({ type: "setQuality", q });
        if (!r) { say("The saving helper is not active yet. Reload the page once and try again."); return; }
        if (conf && conf.quality !== q) conf.done = false;
        conf = { quality: q, mode, done: !!(conf && conf.done && conf.quality === q) };
        store();
        if (mode === "go") { progress(0); say("Saved: " + NAME[q] + " quality. Files are stored on this device as you play."); conf.done = false; store(); updateButton(); return; }
        const ok = await downloadAll(q);
        conf.done = ok; store(); updateButton();
    };

    // ---- the small button in the deck builder ----
    const btn = document.createElement("button");
    btn.id = "off-open";
    btn.style.cssText = "position:absolute;left:1%;bottom:1.2%;z-index:5;background:rgba(28,23,16,.85);color:#e8c26a;border:1px solid #8a6a22;border-radius:8px;padding:5px 10px;font:600 12px sans-serif;cursor:pointer";
    btn.onclick = openDialog;
    function updateButton() { btn.textContent = "⬇ Pictures & sounds" + (conf ? " · " + NAME[conf.quality] + (conf.done ? " ✓" : "") : ""); }
    updateButton();
    (typeof dm !== "undefined" && dm.elem ? dm.elem : document.body).appendChild(btn);

    // first visit: offer the choice (medium + download everything is pre-selected)
    window.addEventListener("load", () => { if (!conf) setTimeout(openDialog, 2500); });
    window.NETPICS = { open: openDialog };
})();
