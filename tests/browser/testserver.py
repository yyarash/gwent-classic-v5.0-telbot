"""Static server for audits: logs every request, supports Range, and can inject failures.
   python3 testserver.py <root> <port>
   /__log            -> JSON list of paths requested since the last reset ( ?reset=1 clears )
   /__rule?fail=<substring>&status=500   -> every request whose path contains the substring gets that status
   /__rule?clear=1   -> remove all rules
"""
import json, mimetypes, os, re, sys, threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

ROOT, PORT = os.path.abspath(sys.argv[1]), int(sys.argv[2])
LOG, RULES, LOCK = [], [], threading.Lock()
mimetypes.add_type("image/webp", ".webp"); mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("audio/mpeg", ".mp3"); mimetypes.add_type("application/javascript", ".js")


class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=ROOT, **k)

    def log_message(self, *a):
        pass

    def _send(self, code, body=b"", ctype="text/plain"):
        self.send_response(code); self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body))); self.end_headers()
        if self.command != "HEAD": self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path); q = parse_qs(u.query)
        if u.path == "/__log":
            with LOCK:
                out = list(LOG)
                if q.get("reset"): LOG.clear()
            return self._send(200, json.dumps(out).encode(), "application/json")
        if u.path == "/__rule":
            with LOCK:
                if q.get("clear"): RULES.clear()
                if q.get("fail"): RULES.append((q["fail"][0], int(q.get("status", ["500"])[0])))
            return self._send(200, b"ok")
        with LOCK:
            LOG.append(u.path)
            for sub, status in RULES:
                if sub in u.path: return self._send(status, b"injected failure")
        path = self.translate_path(u.path)
        if os.path.isdir(path):
            path = os.path.join(path, "index.html")
        if not os.path.isfile(path):
            return self._send(404, b"not found")
        size = os.path.getsize(path); ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        rng = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        with open(path, "rb") as fh:
            if rng and (rng.group(1) or rng.group(2)):
                s = int(rng.group(1) or 0); e = min(int(rng.group(2)) if rng.group(2) else size - 1, size - 1)
                fh.seek(s); body = fh.read(e - s + 1)
                self.send_response(206); self.send_header("Content-Range", "bytes %d-%d/%d" % (s, e, size))
            else:
                body = fh.read(); self.send_response(200)
            self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
            self.send_header("Accept-Ranges", "bytes"); self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            try: self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError): pass

    do_HEAD = do_GET


ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
