import http.client
import ipaddress
import json
import threading
import unittest

from bigdash import config
from bigdash.cli import build_boards
from bigdash.server import DashServer, client_allowed, host_allowed, make_server


class AccessTests(unittest.TestCase):
    def test_client_allowed(self):
        nets = config.load(text="").server.allowed_networks
        for ip in ("127.0.0.1", "192.168.1.50", "10.1.2.3", "172.20.0.9", "::1", "fd00::5",
                   "::ffff:192.168.1.9"):
            self.assertTrue(client_allowed(ip, nets), ip)
        for ip in ("8.8.8.8", "2001:4860::8888", "172.32.0.1", "not-an-ip"):
            self.assertFalse(client_allowed(ip, nets), ip)

    def test_custom_networks(self):
        nets = [ipaddress.ip_network("192.168.5.0/24")]
        self.assertTrue(client_allowed("192.168.5.7", nets))
        self.assertFalse(client_allowed("192.168.6.7", nets))

    def test_host_header(self):
        for h in ("192.168.1.2:8088", "[fd00::1]:8088", "localhost:8088", "mybox", "mybox.local",
                  "mybox.home.arpa:8088", ""):
            self.assertTrue(host_allowed(h, []), h)
        self.assertFalse(host_allowed("evil.example.com", []))
        self.assertTrue(host_allowed("dash.example.org:8088", ["dash.example.org"]))


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cfg = config.load(text="[server]\nhost=127.0.0.1\n")
        cfg.server.port = 0   # any free port
        cls.boards = build_boards(cfg, demo=True)
        for b in cls.boards.values():
            b.poll_once()
            b.poll_once()
        app = DashServer(cfg, cls.boards, demo=True)
        cls.httpd = make_server(app)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever)
        cls.thread.daemon = True
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def req(self, path, method="GET", headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request(method, path, headers=headers or {})
        r = c.getresponse()
        body = r.read().decode("utf-8")
        c.close()
        return r, body

    def test_page(self):
        r, body = self.req("/")
        self.assertEqual(r.status, 200)
        self.assertIn("BIG DASH", body)
        self.assertIn("/static/dash.js", body)
        self.assertIn('http-equiv="refresh"', body)   # no-JS fallback
        self.assertIn("Router", body)

    def test_live_fragment(self):
        r, body = self.req("/b/network/live")
        self.assertEqual(r.status, 200)
        self.assertEqual(r.getheader("Cache-Control").split(",")[0], "no-store")
        self.assertIn("DOWN", body)          # demo Garage Pi
        self.assertIn("Mb/s", body)
        self.assertIn("DEMO", body)

    def test_filters(self):
        _, body = self.req("/b/network/live?only=router,nas&cols=2")
        self.assertIn("Router", body)
        self.assertIn("NAS", body)
        self.assertNotIn("Printer", body)
        self.assertIn("cards c2", body)
        _, body = self.req("/b/network?only=nas&cols=3&scale=0.8")
        self.assertIn("only=nas", body)
        self.assertIn('data-scale="0.8"', body)

    def test_api(self):
        r, body = self.req("/api/network.json")
        data = json.loads(body)
        self.assertTrue(data["demo"])
        by_id = dict((d["id"], d) for d in data["devices"])
        self.assertEqual(by_id["garage"]["status"], "down")
        self.assertEqual(by_id["router"]["status"], "up")
        self.assertGreater(by_id["router"]["in_bps"], 0)
        self.assertIsNotNone(by_id["nas"]["cpu_pct"])

    def test_static(self):
        r, body = self.req("/static/dash.css")
        self.assertEqual(r.status, 200)
        self.assertIn("text/css", r.getheader("Content-Type"))
        for bad in ("/static/../server.py", "/static/..%2fserver.py", "/static/nope.css", "/etc/passwd"):
            r, _ = self.req(bad)
            self.assertEqual(r.status, 404, bad)

    def test_read_only(self):
        for m in ("POST", "PUT", "DELETE"):
            r, _ = self.req("/", method=m)
            self.assertEqual(r.status, 405)

    def test_foreign_host_refused(self):
        r, _ = self.req("/", headers={"Host": "attacker.example.com"})
        self.assertEqual(r.status, 403)

    def test_head(self):
        r, body = self.req("/", method="HEAD")
        self.assertEqual(r.status, 200)
        self.assertEqual(body, "")


if __name__ == "__main__":
    unittest.main()
