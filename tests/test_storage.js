// Tests the shared storage helpers (storage.js) in Node. Run: node tests/test_storage.js
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

const ctx = { globalThis: {} };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(__dirname + "/../storage.js", "utf8"), ctx);
const GS = ctx.globalThis.GwentStorage;
assert(GS, "GwentStorage is exported");

// effective paths: high keeps the original, med/low use the WebP copy
assert.strictEqual(GS.effectiveRel("img/Cards/nr_philippa.jpg", "high"), "img/Cards/nr_philippa.jpg");
assert.strictEqual(GS.effectiveRel("img/Cards/nr_philippa.jpg", "med"), "img-med/Cards/nr_philippa.webp");
assert.strictEqual(GS.effectiveRel("img/Cards/nr_philippa.png", "low"), "img-low/Cards/nr_philippa.webp");
assert.strictEqual(GS.effectiveRel("img/sm_old/old.jpg", "med"), "img/sm_old/old.jpg", "sm_old is never rewritten");
assert.strictEqual(GS.effectiveRel("audio/track1.mp3", "low"), "audio/track1.mp3", "sounds are the same at every quality");
assert.strictEqual(GS.effectiveRel("sfx/spy.mp3", "med"), "sfx/spy.mp3");
assert.strictEqual(GS.effectiveRel("fonts/x.ttf", "med"), "fonts/x.ttf");

// download list: one entry per manifest file, with the tier's size, and the original kept for fallback
const manifest = JSON.parse(fs.readFileSync(__dirname + "/../assets-manifest.json", "utf8"));
const med = GS.downloadList(manifest, "med");
assert.strictEqual(med.length, manifest.files.length, "one download per manifest file");
assert.strictEqual(med.length, 1992);
const first = med.find(e => e.orig === "img/Boards/board-beta.jpg");
assert(first && first.path === "img-med/Boards/board-beta.webp" && first.bytes === 45854, "med size comes from the manifest");
const hi = GS.downloadList(manifest, "high");
assert.strictEqual(hi.find(e => e.orig === "img/Boards/board-beta.jpg").bytes, 439380);
assert.strictEqual(GS.totalBytes(med), manifest.files.reduce((a, f) => a + f[2], 0), "med total matches the manifest");

// the completion marker only matches the manifest + quality it was made for
const marker = GS.markerFor(manifest, "med", med);
assert(GS.markerMatches(marker, manifest, "med", med), "marker matches its own download");
assert(!GS.markerMatches(marker, manifest, "low", GS.downloadList(manifest, "low")), "marker does not match another quality");
assert(!GS.markerMatches(marker, { version: 2, files: manifest.files }, "med", med), "marker does not match a newer manifest");
assert(!GS.markerMatches({ ...marker, files: marker.files - 1 }, manifest, "med", med), "marker does not match a partial download");
assert(!GS.markerMatches(null, manifest, "med", med), "a missing marker never matches");

// legacy migration: an old download keeps its files in the browser cache
assert.deepEqual(GS.migrateLegacy(null), null);
assert.deepEqual(GS.migrateLegacy({ quality: "high", mode: "all", done: true }),
    { mode: "saved", backend: "cache", quality: "high", done: true });
assert.deepEqual(GS.migrateLegacy({ quality: "med", mode: "go", done: false }),
    { mode: "saved", backend: "cache", quality: "med", done: false });

console.log("ALL STORAGE CHECKS PASSED (" + med.length + " manifest files)");
