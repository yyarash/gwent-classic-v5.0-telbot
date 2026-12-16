"""A tiny fake of the Telegram Bot API, for testing the bot without Telegram."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer


class FakeTelegram:
    def __init__(self, token="123:TEST", username="GwentTestBot"):
        self.token, self.username = token, username
        self.updates, self.sent, self.edits, self.answers = [], [], [], []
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
                p = json.loads(self.rfile.read(n) or b"{}")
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

        self.httpd = HTTPServer(("127.0.0.1", 0), H)
        self.url = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        self.httpd.shutdown()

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
            if method == "editMessageText":
                self.edits.append(p)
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
