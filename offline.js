/* "Pictures & sounds": save the game's files once, or stream them as you play.
 *
 * Two choices, asked once on the first visit:
 *  - Save once: pick a quality, choose where the files go, and everything
 *    (images + sounds, from assets-manifest.json) is downloaded into a
 *    folder called "Gwent". Later visits load from there and never ask again.
 *    Where the folder can live depends on the browser:
 *      - Chrome / Edge (Windows, Android): a real folder picker; the player
 *        chooses the place, a "Gwent" folder is made inside it.
 *      - Safari / Firefox / iOS: no folder picker exists, so the files are
 *        saved in the browser's own on-device storage instead (same
 *        "download once" behaviour, just no visible folder).
 *  - Stream: files are fetched as needed while playing and nothing is kept.
 *
 * The single source of truth is what is actually saved, not a flag:
 * a download only counts as done when every file was written and a marker
 * file (.gwent-complete.json, with the manifest version, quality, file
 * count and total bytes) was written and read back. On every visit the
 * marker is checked; an incomplete or outdated save re-opens this window
 * in "repair" mode instead of silently re-downloading or lying about it.
 * The actual serving is done by sw.js; this file is only the window, the
 * download and the checks.
 */
(function () {
    "use strict";
    if (!("serviceWorker" in navigator) || location.protocol.indexOf("http") !== 0) return;
    var GS = window.GwentStorage;
    if (!GS) return;

    var KEY_OLD = "gwent-pics";                 // the old localStorage flag, read once for migration
    var MARKER = ".gwent-complete.json";
    var IMG_RE = /\.(png|jpe?g)$/i;              // the original pictures (the High set)
    var NAME = { high: "High", med: "Medium", low: "Low" };
    var canPickFolder = typeof window.showDirectoryPicker === "function";
    var conf = null, manifest = null, dirHandle = null, running = false, cancelled = false;

    var sleep = function (ms) { return new Promise(function (r) { setTimeout(r, ms); }); };
    var mb = function (n) { return (n / 1e6 >= 10 ? Math.round(n / 1e6) : (n / 1e6).toFixed(1)) + " MB"; };

    // ---- small IndexedDB: the config and, where the browser allows it, the chosen folder ----
    var dbp = null;
    function db() {
        if (dbp) return dbp;
        dbp = new Promise(function (res, rej) {
            var rq = indexedDB.open("gwent-storage", 1);
            rq.onupgradeneeded = function () { rq.result.createObjectStore("meta"); };
            rq.onsuccess = function () { res(rq.result); };
            rq.onerror = function () { rej(rq.error); };
        });
        return dbp;
    }
    function idbGet(key) {
        return db().then(function (d) {
            return new Promise(function (res) {
                var rq = d.transaction("meta").objectStore("meta").get(key);
                rq.onsuccess = function () { res(rq.result === undefined ? null : rq.result); };
                rq.onerror = function () { res(null); };
            });
        }).catch(function () { return null; });
    }
    function idbPut(key, value) {
        return db().then(function (d) {
            return new Promise(function (res) {
                var rq = d.transaction("meta", "readwrite").objectStore("meta").put(value, key);
                rq.onsuccess = function () { res(true); };
                rq.onerror = function () { res(false); };
            });
        }).catch(function () { return false; });
    }
    function saveConf() { return idbPut("config", conf); }

    // ---- talking to the service worker ----
    function controller() {
        return navigator.serviceWorker.ready.then(function () {
            if (navigator.serviceWorker.controller) return navigator.serviceWorker.controller;
            return new Promise(function (res) {
                navigator.serviceWorker.addEventListener("controllerchange", function () { res(navigator.serviceWorker.controller); }, { once: true });
                setTimeout(function () { res(navigator.serviceWorker.controller || null); }, 5000);
            });
        });
    }
    function ask(msg) {
        return controller().then(function (w) {
            if (!w) return null;
            return new Promise(function (res) {
                var ch = new MessageChannel();
                ch.port1.onmessage = function (e) { res(e.data); };
                w.postMessage(msg, [ch.port2]);
                setTimeout(function () { res(null); }, 15000);
            });
        });
    }
    function tellWorker() {
        return ask({ type: "setConfig", config: conf });
    }

    function loadManifest() {
        if (manifest) return Promise.resolve(manifest);
        return fetch("assets-manifest.json", { cache: "no-cache" }).then(function (r) { return r.json(); })
            .then(function (m) { manifest = m; return m; })
            .catch(function () { manifest = null; return null; });
    }
    var totals = function (q) { return GS.totalBytes(GS.downloadList(manifest, q)); };

    // ---- file helpers: the same code works for a picked folder and for on-device storage ----
    function split(rel) { return rel.split("/"); }
    function walkDir(root, rel, create) {
        var parts = split(rel), p = Promise.resolve(root);
        for (var i = 0; i < parts.length - 1; i++) {
            (function (name) { p = p.then(function (d) { return d.getDirectoryHandle(name, { create: !!create }); }); })(parts[i]);
        }
        return p;
    }
    function writeFile(root, rel, data) {
        return walkDir(root, rel, true).then(function (d) {
            return d.getFileHandle(split(rel).pop(), { create: true });
        }).then(function (fh) {
            return fh.createWritable().then(function (w) {
                return w.write(data).then(function () { return w.close(); });
            });
        });
    }
    function readFile(root, rel) {
        return walkDir(root, rel, false).then(function (d) {
            return d.getFileHandle(split(rel).pop());
        }).then(function (fh) { return fh.getFile(); });
    }
    function countFiles(root) {
        var n = 0;
        function walk(d) {
            return d.values().then(function (it) {
                var ps = [];
                it.forEach(function (h) { ps.push(h.kind === "file" ? Promise.resolve().then(function () { n++; }) : walk(h)); });
                return Promise.all(ps);
            });
        }
        return walk(root).then(function () { return n; }).catch(function () { return 0; });
    }
    function gwentDir() {
        if (dirHandle) return Promise.resolve(dirHandle);
        if (conf && conf.backend === "folder") {
            return idbGet("dir").then(function (h) {
                if (!h) return null;
                return h.getDirectoryHandle("Gwent", { create: true }).then(function (g) { dirHandle = g; return g; });
            }).catch(function () { return null; });
        }
        if (conf && conf.backend === "opfs" && navigator.storage && navigator.storage.getDirectory) {
            return navigator.storage.getDirectory().then(function (root) {
                return root.getDirectoryHandle("Gwent", { create: true });
            }).then(function (g) { dirHandle = g; return g; }).catch(function () { return null; });
        }
        return Promise.resolve(null);
    }
    function readMarker() {
        return gwentDir().then(function (g) {
            if (!g) return null;
            return readFile(g, MARKER).then(function (f) { return f.text(); })
                .then(function (t) { try { return JSON.parse(t); } catch (e) { return null; } })
                .catch(function () { return null; });
        });
    }
    function writeMarker(q, list) {
        return gwentDir().then(function (g) {
            if (!g) return false;
            var m = GS.markerFor(manifest, q, list);
            return writeFile(g, MARKER, JSON.stringify(m)).then(function () { return true; }).catch(function () { return false; });
        });
    }
    // Is the saved set actually complete and current? This, not a flag, decides whether to ask again.
    function verifySaved() {
        if (!conf || conf.mode !== "saved" || !manifest) return Promise.resolve(false);
        var list = GS.downloadList(manifest, conf.quality);
        if (conf.backend === "cache") {
            // the worker saves files in the background, so count a few times before concluding
            var tries = 0;
            function count() {
                return caches.open("gwent-assets-v2").then(function (c) { return c.keys(); })
                    .then(function (keys) {
                        if (keys.length >= list.length) return true;
                        if (++tries < 10) return sleep(500).then(count);
                        return false;
                    }).catch(function () { return false; });
            }
            return count();
        }
        return readMarker().then(function (m) { return GS.markerMatches(m, manifest, conf.quality, list); });
    }

    // ---- the window ----
    var box = document.createElement("div");
    box.id = "off-dlg";
    box.className = "off-root";                  // the look lives in offline.css
    box.style.cssText = "display:none";
    var ICON_CHEST = '<svg class="off-ico" viewBox="0 0 32 32" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round"><path d="M4 15a12 9 0 0 1 24 0v11H4z"/><path d="M4 17.5h24"/><rect x="13" y="15.5" width="6" height="7" rx="1.2"/><path d="M16 18.6v1.8"/></svg>';
    var ICON_WIND = '<svg class="off-ico" viewBox="0 0 32 32" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><path d="M3 11h16.5a3.5 3.5 0 1 0-3.5-3.5"/><path d="M3 17h23a3.5 3.5 0 1 1-3.5 3.5"/><path d="M3 23h11.5a3 3 0 1 1-3 3"/></svg>';
    var BANNERS = '<div class="off-banners" aria-hidden="true">' +
        '<img src="banners/skellige.webp" alt="" width="72" height="120" draggable="false">' +
        '<img src="banners/nilfgaard.webp" alt="" width="72" height="120" draggable="false">' +
        '<img src="banners/realms.webp" alt="" width="72" height="120" draggable="false">' +
        '<img src="banners/scoiatael.webp" alt="" width="72" height="120" draggable="false">' +
        '<img src="banners/monsters.webp" alt="" width="72" height="120" draggable="false">' +
        '</div>';
    box.innerHTML =
        '<div class="off-panel" role="dialog" aria-modal="true" aria-labelledby="off-title">' +
        '<i class="off-corner tl"></i><i class="off-corner tr"></i><i class="off-corner bl"></i><i class="off-corner br"></i>' +
        '<div class="off-head">' + BANNERS +
        '<h2 id="off-title"><span>Hankering For Some</span> <span>Gwent?</span></h2>' +
        '<div class="off-rule"><span></span></div>' +
        '<p class="off-eyebrow">Settle these before the first hand</p>' +
        '</div>' +
        '<div class="off-modes">' +
        '<label class="off-opt"><input type="radio" name="off-mode" value="save"><span class="off-optbody">' + ICON_CHEST +
        '<span class="off-opt-t">Save once on this device</span><span class="off-opt-d">Download everything now into a folder called <b>Gwent</b>. Later visits load from there, no downloading again.</span></span></label>' +
        '<label class="off-opt"><input type="radio" name="off-mode" value="stream"><span class="off-optbody">' + ICON_WIND +
        '<span class="off-opt-t">Stream as you play</span><span class="off-opt-d">Fetch pictures and sounds as needed, and keep nothing. Uses data every time.</span></span></label>' +
        '</div>' +
        '<div id="off-save" class="off-save">' +
        '<div class="off-sub">Picture quality</div>' +
        '<div class="off-qs">' +
        '<label class="off-q"><input type="radio" name="off-q" value="high"><span class="off-qbody"><b>High</b><em>sharpest</em><span class="off-sz" data-q="high"></span></span></label>' +
        '<label class="off-q"><input type="radio" name="off-q" value="med"><span class="off-qbody"><b>Medium</b><em>recommended</em><span class="off-sz" data-q="med"></span></span></label>' +
        '<label class="off-q"><input type="radio" name="off-q" value="low"><span class="off-qbody"><b>Low</b><em>smallest, blurrier</em><span class="off-sz" data-q="low"></span></span></label>' +
        '</div>' +
        '<div class="off-where"><button id="off-pick"></button><span id="off-where"></span></div>' +
        '</div>' +
        '<div id="off-bar" class="off-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100"><div id="off-fill"></div></div>' +
        '<div id="off-txt" class="off-txt" aria-live="polite"></div>' +
        '<div class="off-actions"><button id="off-go"></button><button id="off-stop"></button><button id="off-close"></button></div>' +
        '</div>';
    document.body.appendChild(box);
    var $ = function (s) { return box.querySelector(s); };
    $("#off-go").className = "off-btn off-primary"; $("#off-stop").className = "off-btn off-small"; $("#off-close").className = "off-btn off-small"; $("#off-pick").className = "off-btn off-small";
    $("#off-go").textContent = "Start"; $("#off-stop").textContent = "Pause"; $("#off-close").textContent = "Close";
    $("#off-stop").style.display = "none";
    var say = function (t) { $("#off-txt").textContent = t; };
    var chosen = function (n) { var e = box.querySelector('input[name="' + n + '"]:checked'); return e && e.value; };
    var setChoice = function (n, v) { var e = box.querySelector('input[name="' + n + '"][value="' + v + '"]'); if (e) e.checked = true; };
    var progress = function (f) {
        $("#off-fill").style.width = Math.round(f * 100) + "%";
        var bar = $("#off-bar"); if (bar && bar.setAttribute) bar.setAttribute("aria-valuenow", String(Math.round(f * 100)));
    };
    // classes on the window: Stream hides the quality choice, a running download makes the bar shimmer
    var syncState = function () { box.className = "off-root" + (chosen("off-mode") === "stream" ? " is-stream" : "") + (running ? " is-running" : ""); };
    box.addEventListener("change", syncState);
    box.addEventListener("keydown", function (e) { if (e && e.key === "Escape") closeDialog(); });
    var pickedPlace = null;   // the directory handle the player chose (its "Gwent" folder is made inside it)
    var needsPermission = false;  // the saved folder exists but the browser needs one tap to allow reading it again
    var mandatory = false;    // the choice has to be made before playing: the window cannot be closed yet

    function refresh() {
        return loadManifest().then(function () {
            if (!manifest) return;
            if (conf && conf.mode === "saved") say("Checking your saved files…");
            box.querySelectorAll(".off-sz").forEach(function (s) { s.textContent = mb(totals(s.dataset.q)); });
            return verifySaved().then(function (ok) {
                if (conf && conf.mode === "saved" && ok)
                    say("Saved on this device: " + NAME[conf.quality] + " quality, everything downloaded and checked.");
                else if (conf && conf.mode === "saved")
                    say("Your saved files are incomplete or outdated — download the missing ones below.");
                else if (conf && conf.mode === "stream")
                    say("Streaming: nothing is saved on this device.");
                else say("");
                updateButton();
            });
        });
    }
    function openDialog(mustChoose) {
        // mustChoose: the player has not decided yet (first visit, or their save is broken) —
        // the window stays until they pick Save once or Stream, so the choice is made before they play
        mandatory = !!mustChoose;
        $("#off-close").style.display = mandatory ? "none" : "";
        setChoice("off-mode", (conf && conf.mode === "stream") ? "stream" : "save");
        setChoice("off-q", (conf && conf.quality) || "med");
        $("#off-pick").textContent = canPickFolder ? "Choose folder…" : "Save on this device";
        $("#off-where").textContent = canPickFolder
            ? "The files will be saved in the folder you choose \u203A Gwent"
            : "The files will be saved in this browser\u2019s private storage \u203A Gwent";
        progress(conf && conf.done ? 1 : 0);
        syncState();
        try { if (document.fonts && document.fonts.load) { document.fonts.load('700 1em "Cinzel"'); document.fonts.load('500 1em "Cormorant Garamond"'); } } catch (e) { }
        box.style.display = "flex";
        try { $("#off-go").focus(); } catch (e) { }
        refresh();
    }
    function closeDialog() {
        if (mandatory) return;   // no way out without choosing, on a first visit
        // "decide later": stream for now, and ask again next visit (nothing is stored as a choice)
        box.style.display = "none";
    }
    $("#off-close").onclick = closeDialog;
    $("#off-stop").onclick = function () { cancelled = true; $("#off-stop").disabled = true; };

    $("#off-pick").onclick = function () {
        if (!canPickFolder) { say("Saving on this device. Press Start to download."); pickedPlace = "opfs"; return; }
        window.showDirectoryPicker({ id: "gwent", mode: "readwrite" }).then(function (h) {
            pickedPlace = h;
            $("#off-where").textContent = "The files will be saved in " + (h.name || "the chosen folder") + " \u203A Gwent";
        }).catch(function () { /* picker cancelled: keep the previous choice */ });
    };

    // Download every file for a quality into the chosen place, verifying each
    // write. Returns true only if every file was written and the marker was
    // written and read back.
    function downloadAll(backend, q) {
        return controller().then(function (w) {
            if (!w) { say("The saving helper is not active yet. Reload the page once and try again."); return false; }
            return loadManifest().then(function () {
                if (!manifest) { say("Could not read the file list. Check your connection and try again."); return false; }
                return gwentDirFor(backend).then(function (root) {
                    if (!root && backend !== "cache") { say("Could not open the place to save in. Try again."); return false; }
                    return runDownload(root, backend, q);
                });
            });
        });
    }
    function gwentDirFor(backend) {
        if (backend === "folder") {
            var base = pickedPlace || null;
            if (!base) return idbGet("dir").then(function (h) { return h; });
            return base.getDirectoryHandle("Gwent", { create: true }).then(function (g) {
                dirHandle = g;
                return idbPut("dir", base).then(function () { return g; });
            });
        }
        if (backend === "opfs") {
            if (!navigator.storage || !navigator.storage.getDirectory) return Promise.resolve(null);
            return navigator.storage.getDirectory().then(function (root) {
                return root.getDirectoryHandle("Gwent", { create: true });
            }).then(function (g) { dirHandle = g; return g; }).catch(function () { return null; });
        }
        return Promise.resolve(null);   // cache backend: the worker saves through the network fetch
    }
    function runDownload(root, backend, q) {
        try { if (navigator.storage && navigator.storage.persist) navigator.storage.persist(); } catch (e) { }
        running = true; cancelled = false; syncState();
        $("#off-go").disabled = true; $("#off-stop").style.display = ""; $("#off-stop").disabled = false;
        var list = GS.downloadList(manifest, q), total = GS.totalBytes(list), queue = list.slice();
        var got = 0, n = 0, failed = [];
        var upd = function () {
            progress(total ? got / total : 1);
            say(n + " / " + list.length + " files  ·  " + mb(got) + " / " + mb(total) + (failed.length ? "  ·  " + failed.length + " failed" : ""));
        };
        upd();
        function saveOne(f, buf) {
            if (backend === "cache") return Promise.resolve(true);   // the worker caches it on the way through
            return writeFile(root, f.path, buf).then(function () { return true; }).catch(function () { return false; });
        }
        function fetchOne(f) {
            // resume: a file already saved (e.g. after Pause) is not fetched again
            if (backend !== "cache" && root) {
                var existing = readFile(root, f.path).then(function (file) { return file.size; }).catch(function () { return 0; });
                return existing.then(function (size) {
                    if (size > 0) return size;
                    return fetchFresh(f);
                });
            }
            return fetchFresh(f);
        }
        function fetchFresh(f) {
            var tries = 0;
            function attempt(url) {
                return fetch(url).then(function (r) {
                    if (!r.ok) throw new Error("http " + r.status);
                    return r.arrayBuffer();
                }).then(function (buf) {
                    if (!buf.byteLength) throw new Error("empty");
                    return saveOne(f, buf).then(function (saved) {
                        if (!saved) throw new Error("write failed");
                        return buf.byteLength;
                    });
                }).catch(function () {
                    // the smaller copy is missing on the server: fall back to the original picture,
                    // saved under the smaller copy's path so later visits find it there
                    if (url !== f.orig) return attempt(f.orig);
                    if (++tries < 3) return sleep(400 * tries).then(function () { return attempt(f.path); });
                    throw new Error("failed");
                });
            }
            return attempt(f.path);
        }
        function worker() {
            function next() {
                if (cancelled) return Promise.resolve();
                var f = queue.shift();
                if (!f) return Promise.resolve();
                return fetchOne(f).then(function (bytes) { got += bytes; n++; }).catch(function () { failed.push(f.path); }).then(function () { upd(); return next(); });
            }
            return next();
        }
        return Promise.all(Array.from({ length: 6 }, worker)).then(function () {
            running = false; syncState();
            $("#off-go").disabled = false; $("#off-stop").style.display = "none";
            if (cancelled) { say("Paused at " + n + " / " + list.length + " files. Press Start to continue; saved files are kept."); return false; }
            if (failed.length) { say(failed.length + " files could not be downloaded. Press Start to try those again."); return false; }
            // verify: the marker must be written and read back, and match the manifest
            return writeMarker(q, list).then(function (wrote) {
                if (!wrote && backend !== "cache") { say("Downloaded, but the check file could not be written. Press Start to try again."); return false; }
                return verifySaved().then(function (ok) {
                    if (!ok && backend !== "cache") { say("Downloaded, but the check did not pass. Press Start to try again."); return false; }
                    progress(1);
                    say("Done. Everything is saved (" + NAME[q] + " quality) and checked. It will now load from this device.");
                    return true;
                });
            });
        });
    }

    $("#off-go").onclick = function () {
        if (running) return;
        var mode = chosen("off-mode") || "save";
        var q = chosen("off-q") || "med";
        if (mode === "stream") {
            conf = { mode: "stream", backend: null, quality: q, done: false };
            return saveConf().then(tellWorker).then(function () {
                say("Streaming: nothing is saved on this device.");
                updateButton(); mandatory = false; closeDialog();
            });
        }
        var backend = canPickFolder ? "folder" : "opfs";
        if (backend === "folder" && !pickedPlace) {
            return idbGet("dir").then(function (h) {
                if (!h) { say("Choose a folder first, with the button above."); return; }
                startSave(backend, q);
            });
        }
        startSave(backend, q);
    };
    // After a finished save, remove the pictures that belong to another quality, so switching quality does not
    // leave the old set behind (High alone is about 390 MB). Best effort: anything that cannot be removed stays.
    function pruneOtherQualities(root, q) {
        if (!root || !root.removeEntry) return Promise.resolve(0);
        var removed = 0;
        var jobs = ["img-med", "img-low"].filter(function (d) { return d !== "img-" + q; }).map(function (d) {
            return root.removeEntry(d, { recursive: true }).then(function () { removed++; }).catch(function () { });
        });
        if (q !== "high") jobs.push(pruneOriginals(root).then(function (n) { removed += n; }, function () { }));
        return Promise.all(jobs).then(function () { return removed; });
    }
    // the original pictures (img/**.jpg|png) are the High set; img/sm_old is never part of a download
    async function pruneOriginals(root) {
        var n = 0;
        async function walk(dir) {
            if (!dir.entries) return;
            var names = [];
            for await (var e of dir.entries()) names.push(e);
            for (var i = 0; i < names.length; i++) {
                var name = names[i][0], h = names[i][1];
                if (h.kind === "directory") { if (name !== "sm_old") await walk(h); }
                else if (IMG_RE.test(name)) { try { await dir.removeEntry(name); n++; } catch (e) { } }
            }
        }
        try { await walk(await root.getDirectoryHandle("img")); } catch (e) { }
        return n;
    }

    // the dialog's own fonts are not in the manifest (that would invalidate every existing save):
    // fetch them once now, in saved mode, so the worker keeps them for offline use
    function warmFonts() {
        var b = ["skellige", "nilfgaard", "realms", "scoiatael", "monsters"].map(function (n) { return "banners/" + n + ".webp"; });
        var f = ["cinzel-500", "cinzel-700", "cormorant-500", "cormorant-600", "cormorant-500-italic"];
        return Promise.all(f.map(function (n) { return "fonts/" + n + ".woff2"; }).concat(b).map(function (u) { return fetch(u).catch(function () { }); })).then(function () { return true; }, function () { return true; });
    }

    function startSave(backend, q) {
        // a different quality means a different set of files: the old save no longer counts
        var fresh = !(conf && conf.mode === "saved" && conf.backend === backend && conf.quality === q && conf.done);
        conf = { mode: "saved", backend: backend, quality: q, done: !fresh && !!conf.done };
        // the chosen folder is stored BEFORE the worker is told to read from it (it used to be the other way round,
        // so the worker's first look for the folder came up empty)
        var pre = (backend === "folder" && pickedPlace) ? idbPut("dir", pickedPlace) : Promise.resolve(true);
        pre.then(saveConf).then(tellWorker).then(function () {
            return downloadAll(backend, q).then(function (ok) {
                conf.done = ok;
                if (ok) return (dirHandle ? pruneOtherQualities(dirHandle, q) : Promise.resolve(0)).then(function () { return warmFonts(); }).then(function () { return ok; });
                return ok;
            }).then(function (ok) {
                return saveConf().then(tellWorker).then(function () {
                    updateButton();
                    if (ok) { mandatory = false; closeDialog(); }   // chosen and saved: on to the game
                    return ok;
                });
            });
        });
    }

    // ---- the small button in the deck builder ----
    var btn = document.createElement("button");
    btn.id = "off-open";
    btn.className = "off-open";
    btn.onclick = function () { openDialog(false); };
    function updateButton() {
        btn.textContent = "⬇ Pictures & sounds" +
            (needsPermission ? " · tap to allow folder access" :
             conf && conf.mode === "saved" ? " · " + NAME[conf.quality] + (conf.done ? " ✓" : "") :
             conf && conf.mode === "stream" ? " · streaming" : "");
    }
    updateButton();
    (typeof dm !== "undefined" && dm.elem ? dm.elem : document.body).appendChild(btn);

    // ---- first run: migrate the old flag, then decide whether to ask ----
    function init() {
        var old = null;
        try { old = JSON.parse(localStorage.getItem(KEY_OLD)); } catch (e) { }
        idbGet("config").then(function (c) {
            conf = c;
            if (!conf && old) { conf = GS.migrateLegacy(old); return saveConf().then(function () { return conf; }); }
            return conf;
        }).then(function () {
            if (!conf) { setTimeout(function () { openDialog(true); }, 500); return; }
            if (conf.mode !== "saved") { updateButton(); return; }
            // saved: check the real files (after loading the manifest, which
            // the check compares against) — but a picked folder may first need
            // its permission renewed, which browsers only allow on a tap.
            // In that case the button offers the tap instead of nagging with the full window.
            loadManifest().then(function () {
                if (conf.backend === "folder") {
                    idbGet("dir").then(function (h) {
                        if (!h) { openDialog(true); return; }
                        var p = h.queryPermission ? h.queryPermission({ mode: "readwrite" }) : Promise.resolve("granted");
                        Promise.resolve(p).then(function (st) {
                            if (st === "granted") {
                                verifySaved().then(function (ok) { updateButton(); if (!ok) openDialog(true); });
                            } else {
                                needsPermission = true; updateButton();
                            }
                        });
                    });
                    return;
                }
                verifySaved().then(function (ok) {
                    updateButton();
                    if (!ok) openDialog(true);
                });
            });
        });
        // one tap on the button renews the folder permission, then the save is checked for real
        btn.addEventListener("click", function () {
            if (!needsPermission) return;
            idbGet("dir").then(function (h) {
                if (!h || !h.requestPermission) return;
                h.requestPermission({ mode: "readwrite" }).then(function (st) {
                    if (st !== "granted") return;
                    needsPermission = false;
                    loadManifest().then(function () {
                        verifySaved().then(function (ok) { updateButton(); if (!ok) openDialog(true); });
                    });
                });
            });
        });
    }
    if (document.readyState === "complete") init(); else window.addEventListener("load", init);
    window.NETPICS = { open: openDialog };
})();
