/* Shared helpers for the game's saved files ("Pictures & sounds").
 *
 * Loaded by the page (offline.js, via a <script> tag) and by the service
 * worker (sw.js, via importScripts), so both sides agree on exactly which
 * file lives where. Also loadable in Node for tests.
 *
 * One idea runs through all of it: a file is stored under the path the game
 * will ask for. For High quality that is the original path (img/...jpg);
 * for Medium/Low it is the smaller WebP copy (img-med/...webp or
 * img-low/...webp). Sounds, fonts and anything that is not a picture under
 * img/ are the same file at every quality.
 */
(function (root) {
    "use strict";
    var IMG_RE = /\.(png|jpe?g)$/i;
    var IDX = { high: 1, med: 2, low: 3 };

    // Path a file is stored (and fetched) under, for a quality.
    function effectiveRel(rel, q) {
        if (q === "high") return rel;
        if (!rel || rel.indexOf("img/") !== 0 || rel.indexOf("img/sm_old/") === 0 || !IMG_RE.test(rel)) return rel;
        return "img-" + q + "/" + rel.slice(4).replace(IMG_RE, ".webp");
    }

    // The files a download has to fetch, for a quality: [{ path, orig, bytes }]
    // path is both the server path and the storage path; orig is the
    // manifest's original path (used if the smaller copy is missing on the
    // server). bytes is the size of that quality's file, from the manifest,
    // so a download can be verified instead of just trusted.
    function downloadList(manifest, q) {
        var ix = IDX[q] || 2;
        return manifest.files.map(function (f) {
            return { path: effectiveRel(f[0], q), orig: f[0], bytes: f[ix] };
        });
    }

    function totalBytes(list) {
        var n = 0;
        for (var i = 0; i < list.length; i++) n += list[i].bytes || 0;
        return n;
    }

    // Written into the saved files when a download finishes, so a later
    // visit can tell in one read whether the save is complete and current.
    function markerFor(manifest, q, list) {
        return { version: manifest.version, quality: q, files: list.length, bytes: totalBytes(list) };
    }

    function markerMatches(marker, manifest, q, list) {
        return !!marker && marker.version === manifest.version && marker.quality === q &&
            marker.files === list.length && marker.bytes === totalBytes(list);
    }

    // The old localStorage flag ("gwent-pics": { quality, mode, done }) had
    // no backend and no version. A player who already downloaded under it
    // keeps their files: they become a saved set in the browser cache.
    function migrateLegacy(old) {
        if (!old) return null;
        return { mode: "saved", backend: "cache", quality: old.quality || "med", done: !!old.done };
    }

    root.GwentStorage = {
        effectiveRel: effectiveRel,
        downloadList: downloadList,
        totalBytes: totalBytes,
        markerFor: markerFor,
        markerMatches: markerMatches,
        migrateLegacy: migrateLegacy
    };
})(typeof globalThis !== "undefined" ? globalThis : this);
