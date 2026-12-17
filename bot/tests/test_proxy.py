"""Checks the connection code: SOCKS5 proxy (names resolved by the proxy), direct mode, HTTPS through a proxy, and a bot
that starts while Telegram is unreachable and recovers. Run:  python tests/test_proxy.py"""
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwentbot  # noqa: E402
from fake_telegram import FakeTelegram  # noqa: E402

ok_count = 0


def check(cond, msg):
    global ok_count
    if not cond:
        print("FAIL:", msg)
        raise SystemExit(1)
    ok_count += 1
    print("ok  -", msg)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class FakeSocks:
    """A minimal SOCKS5 proxy (no password). It knows one made-up name, 'telegram.test', which the computer itself cannot
    resolve: exactly like a blocked site, where only the proxy knows the way."""
    def __init__(self, names):
        self.names, self.seen = names, []
        self.srv = socket.socket()
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(5)
        self.port = self.srv.getsockname()[1]
        threading.Thread(target=self.loop, daemon=True).start()

    def loop(self):
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self.serve, args=(c,), daemon=True).start()

    def recv(self, c, n):
        d = b""
        while len(d) < n:
            x = c.recv(n - len(d))
            if not x:
                raise OSError
            d += x
        return d

    def serve(self, c):
        try:
            self.recv(c, 2 + self.recv(c, 2)[1] - 0) if False else None
            hdr = self.recv(c, 2)
            self.recv(c, hdr[1])
            c.sendall(b"\x05\x00")
            req = self.recv(c, 4)
            if req[3] == 3:
                name = self.recv(c, self.recv(c, 1)[0]).decode()
            else:
                name = socket.inet_ntoa(self.recv(c, 4))
            port = struct.unpack(">H", self.recv(c, 2))[0]
            self.seen.append((name, port))
            target = socket.create_connection((self.names.get(name, name), port), 5)
            c.sendall(b"\x05\x00\x00\x01" + socket.inet_aton("127.0.0.1") + struct.pack(">H", 0))
            def pipe(a, b):
                try:
                    while True:
                        d = a.recv(65536)
                        if not d:
                            break
                        b.sendall(d)
                except OSError:
                    pass
                finally:
                    try:
                        b.shutdown(socket.SHUT_WR)
                    except OSError:
                        pass
            threading.Thread(target=pipe, args=(c, target), daemon=True).start()
            pipe(target, c)
        except Exception:
            try:
                c.close()
            except OSError:
                pass


def main():
    # --- 1. SOCKS5: the proxy resolves a name this computer cannot
    fake = FakeTelegram()
    port = fake.httpd.server_address[1]
    socks = FakeSocks({"telegram.test": "127.0.0.1"})
    tg = gwentbot.Tg(fake.token, "http://telegram.test:%d" % port, "socks5://127.0.0.1:%d" % socks.port)
    check(tg.call("getMe")["username"] == "GwentTestBot", "a call through a SOCKS5 proxy works")
    check(("telegram.test", port) in socks.seen, "the proxy was asked to look the name up itself (%s)" % (socks.seen[-1],))
    direct_fail = False
    try:
        gwentbot.Tg(fake.token, "http://telegram.test:%d" % port, "none").call("getMe", timeout=5)
    except Exception:
        direct_fail = True
    check(direct_fail, "without the proxy that name cannot be reached (so the test is meaningful)")

    # --- 2. direct mode ignores system proxy settings
    os.environ["HTTP_PROXY"] = "http://127.0.0.1:1"          # a proxy that is not running: the situation that refuses connections
    os.environ["http_proxy"] = "http://127.0.0.1:1"
    broken = False
    try:
        gwentbot.Tg(fake.token, fake.url, "").call("getMe", timeout=5)
    except Exception:
        broken = True
    check(broken, "a system proxy that is not running breaks the default mode (what the error looked like)")
    check(gwentbot.Tg(fake.token, fake.url, "none").call("getMe")["username"] == "GwentTestBot", 'proxy "none" ignores it and works')
    check("system proxy" in gwentbot.describe_proxy(""), "the log says which proxy is in use")
    del os.environ["HTTP_PROXY"], os.environ["http_proxy"]

    # --- 3. HTTPS through SOCKS5 (needs the openssl program to make a test certificate)
    if shutil.which("openssl"):
        tmp = tempfile.mkdtemp()
        key, crt = os.path.join(tmp, "k.pem"), os.path.join(tmp, "c.pem")
        subprocess.check_call(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", crt, "-days", "2",
                               "-subj", "/CN=telegram.test", "-addext", "subjectAltName=DNS:telegram.test"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.environ["SSL_CERT_FILE"] = crt
        sfake = FakeTelegram(certfile=crt, keyfile=key)
        sport = sfake.httpd.server_address[1]
        tg2 = gwentbot.Tg(sfake.token, "https://telegram.test:%d" % sport, "socks5://127.0.0.1:%d" % socks.port)
        check(tg2.call("getMe")["username"] == "GwentTestBot", "an HTTPS call through a SOCKS5 proxy works (the real Telegram is HTTPS)")
        sfake.stop()
    else:
        print("skip - openssl not installed, HTTPS test skipped")

    # --- 4. the bot starts while Telegram cannot be reached (like your error), keeps trying, and recovers
    p = free_port()
    cfg = {"token": "123:TEST", "pages_url": "https://x.example/", "api_base": "http://127.0.0.1:%d" % p, "proxy": "none",
           "db_path": os.path.join(tempfile.mkdtemp(), "t.db")}
    bot = gwentbot.Bot(cfg)
    th = threading.Thread(target=bot.run, daemon=True)
    th.start()
    time.sleep(1.5)
    check(th.is_alive() and bot.username == "", "the bot does not crash when Telegram is refusing connections")
    late = FakeTelegram(port=p)
    end = time.time() + 12
    while time.time() < end and bot.username != "GwentTestBot":
        time.sleep(0.2)
    check(bot.username == "GwentTestBot", "and connects by itself once Telegram can be reached")

    # --- 5. a wrong token stops with a clear message instead of retrying forever
    bad = FakeTelegram(port=0)
    bad.handle_orig = bad.handle
    def refuse(method, pr, _h=bad.handle_orig):
        return (401, {"ok": False, "error_code": 401, "description": "Unauthorized"}) if method == "getMe" else _h(method, pr)
    bad.handle = refuse
    bot2 = gwentbot.Bot({"token": "999:WRONG", "pages_url": "https://x.example/", "api_base": bad.url, "proxy": "none",
                         "db_path": os.path.join(tempfile.mkdtemp(), "t2.db")})
    msg = None
    try:
        bot2.run()
    except SystemExit as e:
        msg = str(e)
    check(msg and "token" in msg and "wrong" in msg, "a wrong token is reported clearly")

    print("\nALL %d PROXY CHECKS PASSED" % ok_count)


if __name__ == "__main__":
    main()
