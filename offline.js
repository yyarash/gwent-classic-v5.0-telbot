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
    box.style.cssText = "display:none;position:fixed;inset:0;z-index:99991;background:rgba(0,0,0,.82);align-items:center;justify-content:center;font-family:sans-serif;color:#e8c26a";
    box.innerHTML =
        '<div style="background:#1c1710;border:2px solid #8a6a22;border-radius:12px;padding:20px 24px;width:480px;max-width:94vw;font-size:14px">' +
        '<h2 style="margin:0 0 6px;font-size:20px;text-align:center">Pictures &amp; sounds</h2>' +
        '<div style="color:#cdbb8a;margin-bottom:10px;text-align:center">Pictures and sounds are big. Save them once, or fetch them as you play.</div>' +
        '<label style="display:block;margin:8px 0"><input type="radio" name="off-mode" value="save"> <b>Save once on this device</b> — download everything now into a folder called <b>Gwent</b>. Later visits load from there, no downloading again.</label>' +
        '<label style="display:block;margin:8px 0"><input type="radio" name="off-mode" value="stream"> <b>Stream as you play</b> — fetch pictures and sounds as needed, and keep nothing. Uses data every time.</label>' +
        '<div id="off-save" style="margin:6px 0 2px 24px">' +
        '<div style="font-weight:700;margin:6px 0 2px">Picture quality</div>' +
        '<label style="display:block;margin:3px 0"><input type="radio" name="off-q" value="high"> <b>High</b> – sharpest <span class="off-sz" data-q="high"></span></label>' +
        '<label style="display:block;margin:3px 0"><input type="radio" name="off-q" value="med"> <b>Medium</b> – recommended <span class="off-sz" data-q="med"></span></label>' +
        '<label style="display:block;margin:3px 0"><input type="radio" name="off-q" value="low"> <b>Low</b> – smallest, blurrier <span class="off-sz" data-q="low"></span></label>' +
        '<div style="margin:8px 0"><button id="off-pick"></button> <span id="off-where" style="color:#cdbb8a"></span></div>' +
        '</div>' +
        '<div id="off-bar" style="height:12px;background:#3a3122;border-radius:6px;margin:14px 0 4px;overflow:hidden"><div id="off-fill" style="height:100%;width:0;background:#e1b95a"></div></div>' +
        '<div id="off-txt" style="min-height:2.6em;color:#cdbb8a"></div>' +
        '<div style="text-align:center;margin-top:8px"><button id="off-go"></button> <button id="off-stop"></button> <button id="off-close"></button></div>' +
        '</div>';
    document.body.appendChild(box);
    var $ = function (s) { return box.querySelector(s); };
    var primary = "background:#e1b95a;color:#1c1710;border:0;border-radius:8px;padding:8px 16px;font:700 14px sans-serif;margin:3px;cursor:pointer";
    var plain = "background:#3a3122;color:#e8c26a;border:1px solid #8a6a22;border-radius:8px;padding:7px 14px;font:600 13px sans-serif;margin:3px;cursor:pointer";
    $("#off-go").style.cssText = primary; $("#off-stop").style.cssText = plain; $("#off-close").style.cssText = plain; $("#off-pick").style.cssText = plain;
    $("#off-go").textContent = "Start"; $("#off-stop").textContent = "Pause"; $("#off-close").textContent = "Close";
    $("#off-stop").style.display = "none";
    var say = function (t) { $("#off-txt").textContent = t; };
    var chosen = function (n) { var e = box.querySelector('input[name="' + n + '"]:checked'); return e && e.value; };
    var setChoice = function (n, v) { var e = box.querySelector('input[name="' + n + '"][value="' + v + '"]'); if (e) e.checked = true; };
    var progress = function (f) { $("#off-fill").style.width = Math.round(f * 100) + "%"; };
    var pickedPlace = null;   // the directory handle the player chose (its "Gwent" folder is made inside it)
    var needsPermission = false;  // the saved folder exists but the browser needs one tap to allow reading it again
    var mandatory = false;    // the choice has to be made before playing: the window cannot be closed yet

    function refresh() {
        return loadManifest().then(function () {
            if (!manifest) return;
            box.querySelectorAll(".off-sz").forEach(function (s) { s.textContent = "(" + mb(totals(s.dataset.q)) + " in total)"; });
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
            ? "Pick a place (e.g. Downloads); a folder called Gwent is made inside it."
            : "This browser can't pick a folder, so the files are saved in its own on-device storage instead.";
        progress(conf && conf.done ? 1 : 0);
        box.style.display = "flex";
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
            $("#off-where").textContent = "Folder: " + (h.name || "chosen folder") + " / Gwent";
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
        running = true; cancelled = false;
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
            running = false;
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
    function startSave(backend, q) {
        // a different quality means a different set of files: the old save no longer counts
        var fresh = !(conf && conf.mode === "saved" && conf.backend === backend && conf.quality === q && conf.done);
        conf = { mode: "saved", backend: backend, quality: q, done: !fresh && !!conf.done };
        saveConf().then(tellWorker).then(function () {
            return downloadAll(backend, q).then(function (ok) {
                conf.done = ok;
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
    btn.style.cssText = "position:absolute;left:1%;bottom:1.2%;z-index:5;background:rgba(28,23,16,.85);color:#e8c26a;border:1px solid #8a6a22;border-radius:8px;padding:5px 10px;font:600 12px sans-serif;cursor:pointer";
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
