/* Zoom button for phones and tablets.
 * Browsers cannot pinch-zoom a page that is in fullscreen, and the game goes fullscreen when it starts.
 * The button switches "zoom mode" on: the game leaves fullscreen (and stops re-entering it) so pinch-zoom
 * works; pressing it again goes back to fullscreen. The choice is remembered on this device. */
(function () {
    "use strict";
    if (!(window.matchMedia && window.matchMedia("(pointer: coarse)").matches)) return;   // touch devices only

    const KEY = "gwent-zoommode";
    let zoomMode = false;
    try { zoomMode = localStorage.getItem(KEY) === "1"; } catch (e) { }

    // while zoom mode is on, the game's own "go fullscreen" calls do nothing
    const origFullscreen = window.openFullscreen;
    if (typeof origFullscreen === "function") {
        window.openFullscreen = function () { if (zoomMode) return; return origFullscreen.apply(this, arguments); };
    }
    const isFull = () => !!(document.fullscreenElement || document.webkitFullscreenElement);
    const leaveFull = () => {
        try { if (document.exitFullscreen) return document.exitFullscreen(); if (document.webkitExitFullscreen) return document.webkitExitFullscreen(); } catch (e) { }
    };

    const btn = document.createElement("button");
    btn.id = "zoom-toggle";
    btn.setAttribute("aria-label", "Zoom");
    btn.textContent = "🔍";
    btn.style.cssText = "position:fixed;top:max(6px,env(safe-area-inset-top));left:max(6px,env(safe-area-inset-left));z-index:99970;" +
        "width:40px;height:40px;border-radius:20px;font-size:20px;line-height:1;padding:0;cursor:pointer;" +
        "background:rgba(28,23,16,.7);color:#e8c26a;border:1px solid #8a6a22;opacity:.65";
    document.body.appendChild(btn);

    const toast = document.createElement("div");
    toast.style.cssText = "position:fixed;left:50%;top:10px;transform:translateX(-50%);z-index:99971;display:none;" +
        "background:rgba(28,23,16,.92);color:#e8c26a;border:1px solid #8a6a22;border-radius:8px;padding:8px 14px;" +
        "font:600 14px sans-serif;text-align:center;max-width:80vw";
    document.body.appendChild(toast);
    let timer = null;
    function say(t) { toast.textContent = t; toast.style.display = "block"; clearTimeout(timer); timer = setTimeout(() => { toast.style.display = "none"; }, 4000); }

    function paint() {
        btn.style.background = zoomMode ? "#e1b95a" : "rgba(28,23,16,.7)";
        btn.style.color = zoomMode ? "#1c1710" : "#e8c26a";
        btn.style.opacity = zoomMode ? "0.9" : "0.65";
    }
    function set(on) {
        zoomMode = on;
        try { localStorage.setItem(KEY, on ? "1" : "0"); } catch (e) { }
        paint();
        if (on) {
            if (isFull()) leaveFull();
            say("Zoom on: pinch the screen to zoom. Tap 🔍 again for fullscreen.");
        } else {
            if (typeof origFullscreen === "function") origFullscreen();
            say("Fullscreen on (zoom is off).");
        }
    }
    btn.addEventListener("click", e => { e.stopPropagation(); set(!zoomMode); });
    paint();
    if (zoomMode && isFull()) leaveFull();
    window.GWENT_ZOOM = { set, get on() { return zoomMode; } };
})();
