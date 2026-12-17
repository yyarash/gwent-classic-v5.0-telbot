"""A tiny fake of the Telegram Bot API, for testing the bot without Telegram."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer


class FakeTelegram:
    def __init__(self, token="123:TEST", username="GwentTestBot", port=0, certfile=None, keyfile=None):
        self.token, self.username = token, username
        self.updates, self.sent, self.edits, self.answers = [], [], [], []
        self.photos = set()             # message ids sent as pictures (their text is a caption)
        self.blocked = set()            # chat ids the bot may not message (user never pressed Start)
        self.admins = set()             # user ids that are group admins (getChatMember)
        self._uid, self._mid = 1000, 5000
        self.lock = threading.Lock()
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, code, body):
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):                       # test control: what has the bot sent so far?
                with fake.lock:
                    self._json(200, {"sent": fake.sent, "edits": fake.edits, "answers": fake.answers})

            def do_POST(self):
                n = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(n) or b""
                ctype = self.headers.get("Content-Type", "")
                if ctype.startswith("multipart/form-data"):
                    p = fake._multipart(body, ctype)
                else:
                    p = json.loads(body or b"{}")
                if self.path == "/__push":          # test control: pretend Telegram delivered this update
                    fake.push(**p)
                    return self._json(200, {"ok": True})
                method = self.path.rsplit("/", 1)[-1]
                code, body = fake.handle(method, p)
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.httpd = HTTPServer(("127.0.0.1", port), H)
        self.url = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        if certfile:                                   # speak HTTPS, like the real Telegram
            import ssl
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(certfile, keyfile)
            self.httpd.socket = ctx.wrap_socket(self.httpd.socket, server_side=True)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        self.httpd.shutdown()

    def _multipart(self, body, ctype):
        """Parse a multipart/form-data body into fields; file parts keep their filename."""
        boundary = ctype.split("boundary=", 1)[1].strip().encode()
        p = {}
        for part in body.split(b"--" + boundary):
            if b"\r\n\r\n" not in part:
                continue
            head, value = part.split(b"\r\n\r\n", 1)
            if value.endswith(b"\r\n"):
                value = value[:-2]
            name = filename = None
            for line in head.decode("utf-8", "replace").split("\r\n"):
                if "Content-Disposition:" in line:
                    for bit in line.split(";"):
                        bit = bit.strip()
                        if bit.startswith('name="'):
                            name = bit[6:-1]
                        elif bit.startswith('filename="'):
                            filename = bit[10:-1]
            if name:
                p[name] = filename if filename is not None else value
        for k in list(p):
            if isinstance(p[k], bytes):
                try:
                    p[k] = p[k].decode("utf-8")
                except UnicodeDecodeError:
                    p[k] = "<%d bytes>" % len(p[k])
        if "reply_markup" in p:
            try:
                p["reply_markup"] = json.loads(p["reply_markup"])
            except Exception:
                pass
        if "chat_id" in p:
            try:
                p["chat_id"] = int(p["chat_id"])
            except Exception:
                pass
        return p

    # ---- the API
    def handle(self, method, p):
        with self.lock:
            if method == "getMe":
                return 200, {"ok": True, "result": {"id": 1, "is_bot": True, "username": self.username}}
            if method == "getUpdates":
                off = p.get("offset", 0)
                out = [u for u in self.updates if u["update_id"] >= off]
                if out:
                    return 200, {"ok": True, "result": out}
        if method == "getUpdates":
            time.sleep(0.15)
            return 200, {"ok": True, "result": []}
        with self.lock:
            if method == "getChatMember":
                st = "administrator" if p["user_id"] in self.admins else "member"
                return 200, {"ok": True, "result": {"status": st, "user": {"id": p["user_id"]}}}
            if method == "sendMessage":
                if p["chat_id"] in self.blocked:
                    return 403, {"ok": False, "error_code": 403, "description": "Forbidden: bot can't initiate conversation with a user"}
                self._mid += 1
                rec = dict(p, message_id=self._mid)
                self.sent.append(rec)
                return 200, {"ok": True, "result": {"message_id": self._mid, "chat": {"id": p["chat_id"]}}}
            if method == "sendPhoto":
                if p["chat_id"] in self.blocked:
                    return 403, {"ok": False, "error_code": 403, "description": "Forbidden: bot can't initiate conversation with a user"}
                self._mid += 1
                self.photos.add(self._mid)
                rec = dict(p, message_id=self._mid, text=p.get("caption", ""))
                self.sent.append(rec)
                return 200, {"ok": True, "result": {"message_id": self._mid, "chat": {"id": p["chat_id"]}}}
            if method == "editMessageText":
                if p.get("message_id") in self.photos:
                    return 400, {"ok": False, "error_code": 400,
                                 "description": "Bad Request: there is no text in the message to edit"}
                self.edits.append(p)
                return 200, {"ok": True, "result": True}
            if method == "editMessageCaption":
                self.edits.append(dict(p, text=p.get("caption", ""), caption_edit=True))
                return 200, {"ok": True, "result": True}
            if method == "answerCallbackQuery":
                self.answers.append(p)
                return 200, {"ok": True, "result": True}
        return 404, {"ok": False, "error_code": 404, "description": "unknown method " + method}

    # ---- helpers for tests
    def push(self, **kw):
        with self.lock:
            self._uid += 1
            self.updates.append(dict(update_id=self._uid, **kw))

    def user(self, uid, first, username=None):
        return {"id": uid, "is_bot": False, "first_name": first, "username": username or first.lower()}

    def say(self, user, chat, text, group=True, reply_to=None):
        m = {"message_id": self._uid + 1, "from": user, "text": text,
             "chat": {"id": chat, "type": "supergroup" if group else "private"}}
        if reply_to:
            m["reply_to_message"] = reply_to
        self.push(message=m)

    def tap(self, user, data, chat=-100, msg_id=1):
        self.push(callback_query={"id": "cb%d" % self._uid, "from": user, "data": data,
                                  "message": {"message_id": msg_id, "chat": {"id": chat, "type": "supergroup"}}})
