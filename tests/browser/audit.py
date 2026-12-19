"""Browser audit of the loading / saving backend ("Pictures & sounds").
   python3 -I audit.py <base_url> <scenario> [...]      scenarios: s1 s2 s3 s4 s5 s6 s7 s8
Prints PASS / FAIL / NOTE lines. Needs testserver.py running on <base_url>."""
import json, re, sys, time, urllib.request
from playwright.sync_api import sync_playwright

BASE = sys.argv[1].rstrip("/")
WANT = sys.argv[2:]
MAN = json.load(open("/tmp/claude-0/-home-claude/39b3f1b9-560f-5be6-9564-f450a7f7a320/scratchpad/live/assets-manifest.json"))
NFILES = len(MAN["files"])
NFONTS = 10  # 5 dialog fonts + 5 faction banners stored next to the manifest files
ASSET_RE = re.compile(r"\.(png|jpe?g|webp|gif|svg|ico|mp3|ogg|wav|m4a|woff2?|ttf|otf)$", re.I)
results = []


def say(kind, msg):
    results.append((kind, msg)); print("%-5s %s" % (kind, msg), flush=True)


def check(cond, msg, note=None):
    say("PASS" if cond else "FAIL", msg + ("" if cond or not note else "  [" + str(note) + "]"))
    return cond


def http(path):
    return urllib.request.urlopen(BASE + path, timeout=10).read().decode()


def server_log(reset=False):
    return json.loads(http("/__log" + ("?reset=1" if reset else "")))


def rule(fail=None, status=500):
    http("/__rule?clear=1" if fail is None else "/__rule?fail=%s&status=%d" % (fail, status))


NO_PICKER = "Object.defineProperty(window,'showDirectoryPicker',{value:undefined,configurable:true});"
MOCK_PICKER = ("window.showDirectoryPicker=async function(){var r=await navigator.storage.getDirectory();"
               "return r.getDirectoryHandle('picked',{create:true});};")

OPFS_JS = """async (base)=>{
  let root=await navigator.storage.getDirectory();
  try{ for(const p of base) root=await root.getDirectoryHandle(p);}catch(e){return {n:0,byTop:{},marker:null,none:true};}
  let n=0, byTop={};
  async function walk(d,top){ for await (const [name,h] of d.entries()){
      if(h.kind==='file'){ n++; const t=top||'(root)'; byTop[t]=(byTop[t]||0)+1; } else await walk(h, top||name); } }
  await walk(root,'');
  let marker=null; try{ const fh=await root.getFileHandle('.gwent-complete.json'); marker=JSON.parse(await (await fh.getFile()).text()); }catch(e){}
  return {n,byTop,marker,none:false};}"""

CONF_JS = """()=>new Promise(res=>{const rq=indexedDB.open('gwent-storage',1);
  rq.onerror=()=>res(null);
  rq.onsuccess=()=>{try{const g=rq.result.transaction('meta').objectStore('meta').get('config');
    g.onsuccess=()=>res(g.result===undefined?null:g.result); g.onerror=()=>res(null);}catch(e){res(null);} };})"""


class Run:
    def __init__(self, pw, init=None, perm=None):
        self.browser = pw.chromium.launch()
        self.ctx = self.browser.new_context(viewport={"width": 1280, "height": 720})
        if init: self.ctx.add_init_script(init)
        self.page = self.ctx.new_page()
        self.errors, self.responses = [], []
        self.page.on("pageerror", lambda e: self.errors.append("pageerror: " + str(e)[:160]))
        self.page.on("console", lambda m: self.errors.append("console: " + m.text[:160]) if m.type == "error" else None)
        self.page.on("response", lambda r: self.responses.append((r.url, r.status, r.from_service_worker)))

    def goto(self, path="/index.html", wait="load"):
        self.page.goto(BASE + path, wait_until=wait)

    def dialog_open(self):
        return self.page.evaluate("(()=>{var d=document.getElementById('off-dlg');return !!d&&getComputedStyle(d).display!=='none'})()")

    def wait_dialog(self, timeout=25000):
        self.page.wait_for_function("(()=>{var d=document.getElementById('off-dlg');return !!d&&getComputedStyle(d).display!=='none'})()", timeout=timeout)

    def text(self):
        return self.page.evaluate("document.getElementById('off-txt').textContent")

    def wait_text(self, pattern, timeout=240000):
        self.page.wait_for_function("(p)=>new RegExp(p).test(document.getElementById('off-txt').textContent)", arg=pattern, timeout=timeout)

    def opfs(self, base):
        return self.page.evaluate(OPFS_JS, base)

    def conf(self):
        return self.page.evaluate(CONF_JS)

    def button(self):
        return self.page.evaluate("(document.getElementById('off-open')||{}).textContent")

    def close(self):
        self.ctx.close(); self.browser.close()


def settle(r, ms=2500):
    r.page.wait_for_timeout(ms)


def asset_hits(log):
    return [p for p in log if ASSET_RE.search(p) and not p.startswith("/__")]


# ---------------------------------------------------------------------------------------------
def s1(pw):
    print("\n== S1  first visit, then 'Stream as you play'")
    r = Run(pw)
    r.goto(); r.wait_dialog()
    check(True, "the choice window opens by itself on the first visit")
    check(r.page.evaluate("getComputedStyle(document.getElementById('off-close')).display") == "none", "first-visit window has no Close button (must choose)")
    check(r.page.evaluate("document.querySelector('input[name=off-mode]:checked').value") == "save", "'Save once' is preselected")
    check(r.page.evaluate("document.querySelector('input[name=off-q]:checked').value") == "med", "'Medium' is preselected")
    sizes = r.page.evaluate("Array.from(document.querySelectorAll('.off-sz')).map(e=>e.textContent)")
    check(all("MB" in s for s in sizes) and len(sizes) == 3, "sizes are shown for all three qualities", sizes)
    r.page.keyboard.press("Escape"); settle(r, 500)
    check(r.dialog_open(), "Escape does not dismiss the mandatory window")
    r.page.click("label:has(input[name=off-mode][value=stream])")
    r.page.click("#off-go"); settle(r, 800)
    check(not r.dialog_open(), "choosing Stream closes the window")
    c = r.conf()
    check(c and c.get("mode") == "stream", "Stream choice is stored", c)
    check("streaming" in (r.button() or ""), "deck-builder button says streaming", r.button())
    server_log(True)
    r.goto(); settle(r, 3500)
    check(not r.dialog_open(), "second visit does not ask again")
    hits = asset_hits(server_log())
    check(len(hits) > 0, "stream mode fetches pictures from the network (%d asset requests)" % len(hits))
    ctrl = r.page.evaluate("!!navigator.serviceWorker.controller")
    check(ctrl, "the service worker controls the page")
    check(not [e for e in r.errors if "favicon" not in e], "no script errors", [e for e in r.errors][:4])
    r.close()


def save_flow(r, q, pick=False, timeout=300000):
    r.wait_dialog()
    r.page.click("label:has(input[name=off-q][value=%s])" % q)
    if pick: r.page.click("#off-pick"); settle(r, 500)
    t0 = time.time()
    r.page.evaluate("document.getElementById('off-txt').textContent=''")
    r.page.click("#off-go")
    r.wait_text(r"Done\.|could not|did not pass|Choose a folder|not active", timeout)
    return time.time() - t0


def s2(pw):
    print("\n== S2  save at Low into the browser's own storage (OPFS), then reload and go offline")
    r = Run(pw, NO_PICKER)
    r.goto(); server_log(True)
    dt = save_flow(r, "low")
    check("Done." in r.text(), "download finishes ('%s')" % r.text()[:70], r.text())
    print("      (%.0f s for %d files)" % (dt, NFILES))
    info = r.opfs(["Gwent"])
    check(info["n"] - NFONTS == NFILES + 1, "every file is stored + the check file (%d stored, %d expected)" % (info["n"], NFILES + 1), info["byTop"])
    mk = info["marker"] or {}
    check(mk.get("quality") == "low" and mk.get("files") == NFILES, "check file records quality and count", mk)
    time.sleep(1.5)
    check(not r.dialog_open(), "window closes after a successful save")
    check(r.conf().get("done") is True, "config says done")
    # reload: should come from the device
    server_log(True); r.responses.clear()
    r.goto(); settle(r, 5000)
    check(not r.dialog_open(), "reload does not ask again")
    hits = asset_hits(server_log())
    check(len(hits) == 0, "reload fetches no pictures/sounds from the network (%d)" % len(hits), hits[:4])
    sw = [x for x in r.responses if ASSET_RE.search(x[0].split("?")[0]) and x[2]]
    check(len(sw) > 0, "pictures are answered by the service worker (%d)" % len(sw))
    bad = [x for x in r.responses if ASSET_RE.search(x[0].split("?")[0]) and x[1] >= 400]
    check(not bad, "no broken pictures after reload", bad[:3])
    # offline
    r.ctx.set_offline(True)
    try:
        r.goto(); settle(r, 4000)
        ok = r.page.title() != "" and r.page.evaluate("typeof NET") == "object"
        check(ok, "page loads with no network at all (title: %r)" % r.page.title())
        check(not r.dialog_open(), "no window offline")
        imgs = r.page.evaluate("""async()=>{const u=Array.from(document.querySelectorAll('img')).map(i=>i.src).filter(Boolean).slice(0,6);
            let ok=0; for(const x of u){try{const rs=await fetch(x); if(rs.ok) ok++;}catch(e){}} return [ok,u.length];}""")
        check(imgs[1] == 0 or imgs[0] == imgs[1], "pictures load offline from the saved set (%s ok / %s)" % tuple(imgs))
    finally:
        r.ctx.set_offline(False)
    check(not [e for e in r.errors if "favicon" not in e and "net::ERR" not in e], "no script errors", r.errors[:4])
    r.close()


def s3(pw):
    print("\n== S3  save at Low into a picked folder (picker mocked with an OPFS folder)")
    r = Run(pw, MOCK_PICKER)
    r.goto()
    r.wait_dialog()
    r.page.click("#off-go"); settle(r, 800)
    check("Choose a folder first" in r.text(), "Start without a folder asks to choose one", r.text())
    save_flow(r, "low", pick=True)
    check("Done." in r.text(), "download finishes ('%s')" % r.text()[:70], r.text())
    info = r.opfs(["picked", "Gwent"])
    check(info["n"] - NFONTS == NFILES + 1, "files are inside <picked>/Gwent (%d)" % info["n"], info["byTop"])
    server_log(True); r.responses.clear()
    r.goto(); settle(r, 5000)
    check(not r.dialog_open(), "reload does not ask again (permission is still granted)")
    hits = asset_hits(server_log())
    check(len(hits) == 0, "reload fetches nothing from the network (%d)" % len(hits), hits[:4])
    sw = [x for x in r.responses if ASSET_RE.search(x[0].split("?")[0]) and x[2]]
    check(len(sw) > 0, "the worker reads the picked folder (%d answers)" % len(sw))
    r.close()


def s4(pw):
    print("\n== S4  pause, then resume (OPFS, Low)")
    r = Run(pw, NO_PICKER)
    r.goto(); r.wait_dialog()
    r.page.click("label:has(input[name=off-q][value=low])")
    r.page.click("#off-go")
    r.page.wait_for_function("(()=>{var m=/^(\\d+) \\/ /.exec(document.getElementById('off-txt').textContent);return m&&+m[1]>300})()", timeout=120000)
    r.page.click("#off-stop")
    r.wait_text(r"Paused at", 60000)
    check(True, "Pause stops the download ('%s')" % r.text()[:60])
    before = r.opfs(["Gwent"])["n"]
    check(0 < before < NFILES, "some, not all, files are kept (%d)" % before)
    first = set(json.loads(r.page.evaluate("""async()=>{let root=await navigator.storage.getDirectory();root=await root.getDirectoryHandle('Gwent');
        const out=[];async function walk(d,p){for await(const [n,h] of d.entries()){ if(h.kind==='file') out.push(p+n); else await walk(h,p+n+'/');}} await walk(root,'');return JSON.stringify(out);}""")))
    server_log(True)
    r.page.click("#off-go")
    r.wait_text(r"Done\.", 300000)
    check("Done." in r.text(), "resume finishes")
    again = [p.lstrip("/") for p in server_log()]
    refetched = [p for p in again if p in first]
    check(len(refetched) == 0, "files saved before the pause are not downloaded again (%d refetched)" % len(refetched), refetched[:3])
    time.sleep(2)
    check(r.opfs(["Gwent"])["n"] - NFONTS == NFILES + 1, "all files present after resume")
    r.close()


def s5(pw):
    print("\n== S5  failures: small copy missing on the server, and a file that always fails")
    r = Run(pw, NO_PICKER)
    r.goto(); r.wait_dialog()
    rule("img-low/sm/", 404)
    r.page.click("label:has(input[name=off-q][value=low])")
    r.page.click("#off-go")
    r.wait_text(r"Done\.|could not", 300000)
    check("Done." in r.text(), "missing small copies fall back to the original pictures ('%s')" % r.text()[:60], r.text())
    rule()
    # a file that always fails (both the small copy and the original)
    r2 = Run(pw, NO_PICKER)
    r2.goto(); r2.wait_dialog()
    rule("audio/track3.mp3", 500)
    r2.page.click("label:has(input[name=off-q][value=low])")
    r2.page.click("#off-go")
    r2.wait_text(r"could not|Done\.", 300000)
    check(re.search(r"1 files could not be downloaded", r2.text()) is not None, "one failing file is reported ('%s')" % r2.text()[:60], r2.text())
    c = r2.conf()
    check(c and c.get("done") is False, "the save is NOT marked complete", c)
    check(r2.opfs(["Gwent"])["marker"] is None, "no check file is written for an incomplete save")
    check(r2.dialog_open(), "window stays open to let the player retry")
    rule()
    server_log(True)
    r2.page.evaluate("document.getElementById('off-txt').textContent=''")
    r2.page.click("#off-go")
    r2.wait_text(r"Done\.|could not", 120000)
    check("Done." in r2.text(), "retry downloads only what is missing and completes ('%s')" % r2.text()[:60], r2.text())
    left = [x for x in asset_hits(server_log()) if not x.startswith(("/fonts/", "/banners/"))]
    check(len(left) <= 6, "retry fetched only the missing file(s) (%d requests)" % len(left), left[:4])
    # repair mode on the next visit if the save is damaged
    r2.page.evaluate("""async()=>{let root=await navigator.storage.getDirectory();root=await root.getDirectoryHandle('Gwent');try{await root.removeEntry('.gwent-complete.json');}catch(e){}}""")
    r2.goto(); settle(r2, 5000)
    check(r2.dialog_open(), "a save whose check file is missing re-opens the window (repair mode)")
    check("incomplete or outdated" in r2.text(), "...and says why ('%s')" % r2.text()[:60], r2.text())
    r2.close(); r.close()


def s6(pw):
    print("\n== S6  switch quality Low -> Medium (OPFS)")
    r = Run(pw, NO_PICKER)
    r.goto()
    save_flow(r, "low")
    check("Done." in r.text(), "Low saved")
    time.sleep(2)
    n_low = r.opfs(["Gwent"])
    r.page.evaluate("NETPICS.open(false)"); r.wait_dialog()
    r.page.click("label:has(input[name=off-q][value=med])")
    r.page.evaluate("document.getElementById('off-txt').textContent=''")
    r.page.click("#off-go")
    r.wait_text(r"Done\.|could not", 300000)
    check("Done." in r.text(), "Medium saved")
    r.page.wait_for_function("getComputedStyle(document.getElementById('off-root')||document.querySelector('.off-root')).display==='none'", timeout=60000)
    info = r.opfs(["Gwent"])
    leftover = info["byTop"].get("img-low", 0)
    check(leftover == 0, "the old Low pictures are removed after switching (%d left behind = %.0f MB wasted)" % (leftover, 44.3 - 5),
          "Low copies left in storage: %d; stored files in total: %d" % (leftover, info["n"]))
    check((info["marker"] or {}).get("quality") == "med", "check file now says medium", info["marker"])
    r.close()


def s7(pw):
    print("\n== S7  players who saved with the older version (browser cache), and a first-run-with-old-flag")
    init = NO_PICKER + "try{localStorage.setItem('gwent-pics',JSON.stringify({quality:'low',done:true}))}catch(e){}"
    r = Run(pw, init)
    r.goto()
    t0 = time.time()
    r.wait_dialog(30000)
    check(True, "old flag but empty cache: window opens after %.1f s" % (time.time() - t0))
    t1 = r.text()
    check(t1 != "", "...and it already says why when it opens (text right at open: %r)" % t1[:50], "blank for ~5 s while the old cache is counted")
    r.page.wait_for_function("document.getElementById('off-txt').textContent.indexOf('incomplete')>=0", timeout=30000)
    check("incomplete or outdated" in r.text(), "...saying the save is incomplete (after %.1f s)" % (time.time() - t0), r.text())
    check(r.page.evaluate("getComputedStyle(document.getElementById('off-close')).display") == "none", "...and it must be answered (no Close)")
    r.close()
    # complete legacy cache: fill the cache with the right number of entries, then visit
    r = Run(pw, NO_PICKER + "try{localStorage.setItem('gwent-pics',JSON.stringify({quality:'low',done:true}))}catch(e){}")
    r.goto(); settle(r, 1500)
    r.page.evaluate("""async(n)=>{const c=await caches.open('gwent-assets-v2');for(let i=0;i<n;i++){await c.put(location.origin+'/__fake/'+i,new Response('x'));}}""", NFILES)
    # forget the dialog state by reloading with config already migrated
    r.page.evaluate("""()=>new Promise(res=>{const q=indexedDB.open('gwent-storage',1);q.onsuccess=()=>{q.result.transaction('meta','readwrite').objectStore('meta').delete('config').onsuccess=()=>res();};})""")
    r.goto(); settle(r, 4000)
    check(not r.dialog_open(), "a complete legacy cache is accepted silently (no window)")
    check("Low" in (r.button() or ""), "button shows the migrated quality", r.button())
    r.close()


def s8(pw):
    print("\n== S8  code files offline after one visit (stream mode)")
    r = Run(pw)
    r.goto(); r.wait_dialog()
    r.page.click("label:has(input[name=off-mode][value=stream])"); r.page.click("#off-go"); settle(r, 1500)
    r.goto(); settle(r, 2500)
    r.ctx.set_offline(True)
    try:
        r.goto(); settle(r, 3000)
        ok = r.page.evaluate("typeof NET==='object' && typeof GwentDeckLink==='object' && typeof dm==='object'")
        check(ok, "html + scripts (incl. decklink.js) come from the code cache offline")
    except Exception as e:
        check(False, "offline reload works", str(e)[:120])
    finally:
        r.ctx.set_offline(False)
    r.close()


SCEN = {"s1": s1, "s2": s2, "s3": s3, "s4": s4, "s5": s5, "s6": s6, "s7": s7, "s8": s8}
with sync_playwright() as pw:
    for name in WANT:
        try:
            SCEN[name](pw)
        except Exception as e:
            say("FAIL", "%s crashed: %s" % (name, str(e)[:300]))
print("\nSUMMARY: %d pass, %d fail" % (sum(1 for k, _ in results if k == "PASS"), sum(1 for k, _ in results if k == "FAIL")))
