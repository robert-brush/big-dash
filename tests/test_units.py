import os
import re
import unittest

from bigdash import config, fmt
from bigdash.boards.network import DeviceState, counter_delta
from bigdash.collectors import pick_interface
from bigdash.snmp import _conf_text, parse_output

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ConfigTests(unittest.TestCase):
    def test_example_file_loads(self):
        cfg = config.load(os.path.join(ROOT, "config.example.ini"))
        self.assertEqual([d.id for d in cfg.devices], ["router", "nas", "server", "printer"])
        self.assertEqual(cfg.devices[1].version, "3")
        self.assertEqual(cfg.devices[3].check, "ping")

    def test_example_uses_documentation_addresses_only(self):
        cfg = config.load(os.path.join(ROOT, "config.example.ini"))
        for d in cfg.devices:
            self.assertTrue(d.address.startswith("192.0.2."), d.address)

    def test_defaults_without_file(self):
        cfg = config.load(text="")
        self.assertEqual(cfg.server.port, 8088)
        self.assertEqual(cfg.server.boards, ["network"])

    def test_errors(self):
        bad = [
            "[device:a]\naddress=1.2.3.4\n",                          # v2c without community
            "[device:a]\naddress=1.2.3.4\nversion=1\ncommunity=x\n",  # unsupported version
            "[device:a]\naddress=1.2.3.4\nversion=3\n",               # v3 without user
            "[device:a b]\naddress=1.2.3.4\ncheck=ping\n",             # bad id
            "[device:a]\ncheck=ping\n",                                # no address
            "[device:a]\naddress=1.2.3.4;rm\ncheck=ping\n",            # odd address chars
            "[device:a]\naddress=x\nversion=3\nusername=u\nauth_password=short\n",
            "[server]\nport=abc\n",
            "[server]\nclock=25h\n",
        ]
        for text in bad:
            with self.assertRaises(config.ConfigError, msg=text):
                config.load(text=text)

    def test_repr_hides_secrets(self):
        cfg = config.load(text="[device:a]\naddress=1.2.3.4\ncommunity=supersecret\n")
        self.assertNotIn("supersecret", repr(cfg.devices[0]))

    def test_gitignore_covers_config(self):
        with open(os.path.join(ROOT, ".gitignore")) as f:
            self.assertIn("config.ini", f.read().split())


class SnmpParsingTests(unittest.TestCase):
    def test_parse(self):
        text = ('.1.3.6.1.2.1.1.5.0 "my box"\n'
                '.1.3.6.1.2.1.1.3.0 12345\n'
                '.1.3.6.1.2.1.1.99.0 No Such Object available on this agent at this OID\n'
                '.1.3.6.1.2.1.1.98.0 No Such Instance currently exists at this OID\n'
                'garbage line\n')
        self.assertEqual(parse_output(text), [(".1.3.6.1.2.1.1.5.0", "my box"),
                                              (".1.3.6.1.2.1.1.3.0", "12345")])

    def test_conf_v3_levels(self):
        cfg = config.load(text="[device:a]\naddress=x\nversion=3\nusername=u\n"
                               "auth_password=aaaaaaaa\npriv_password=bbbbbbbb\n")
        self.assertIn("defSecurityLevel authPriv", _conf_text(cfg.devices[0]))
        cfg = config.load(text="[device:a]\naddress=x\nversion=3\nusername=u\nauth_password=aaaaaaaa\n")
        self.assertIn("defSecurityLevel authNoPriv", _conf_text(cfg.devices[0]))


class MathTests(unittest.TestCase):
    def test_counter_delta(self):
        self.assertEqual(counter_delta(100, 150, 64), 50)
        self.assertEqual(counter_delta(2 ** 32 - 10, 5, 32), 15)   # 32-bit wrap
        self.assertIsNone(counter_delta(1000, 5, 32))             # reset, not wrap
        self.assertIsNone(counter_delta(1000, 5, 64))             # reboot
        self.assertIsNone(counter_delta(None, 5, 64))

    def test_rates(self):
        st = DeviceState("a", "A", "snmp")
        st.update({"ok": True, "iface": "eth0", "in_octets": 0, "out_octets": 0, "counter_bits": 64}, 100.0)
        self.assertIsNone(st.in_bps)
        st.update({"ok": True, "iface": "eth0", "in_octets": 1250000, "out_octets": 125000,
                   "counter_bits": 64}, 110.0)
        self.assertAlmostEqual(st.in_bps, 1e6)
        self.assertAlmostEqual(st.out_bps, 1e5)
        st.update({"ok": False, "error": "no response"}, 120.0)
        self.assertEqual(st.status, "down")
        self.assertEqual(st.last_ok, 110.0)
        self.assertIsNone(st.to_dict()["uptime_s"])

    def test_pick_interface(self):
        names = {"1": "lo", "2": "eth0", "3": "wan", "4": "ifb0"}
        counters = {"1": (10 ** 12, 10 ** 12), "2": (500, 500), "3": (9000, 100), "4": (10 ** 13, 0)}
        self.assertEqual(pick_interface(names, counters), "3")      # busiest, skipping lo/ifb
        self.assertEqual(pick_interface(names, counters, "ETH0"), "2")
        self.assertEqual(pick_interface(names, counters, "wa"), "3")
        self.assertIsNone(pick_interface(names, counters, "nope"))


class FormatTests(unittest.TestCase):
    def test_duration(self):
        self.assertEqual(fmt.duration(50), "50s")
        self.assertEqual(fmt.duration(3725), "1h 2m")
        self.assertEqual(fmt.duration(90000), "1d 1h")

    def test_bps(self):
        self.assertEqual(fmt.bits_per_second(850), "850 b/s")
        self.assertEqual(fmt.bits_per_second(12345), "12.3 Kb/s")
        self.assertEqual(fmt.bits_per_second(105e6), "105 Mb/s")
        self.assertEqual(fmt.bits_per_second(1.05e9), "1.05 Gb/s")
        self.assertEqual(fmt.bits_per_second(None), "-")

    def test_escape(self):
        self.assertEqual(fmt.esc('<b>"x"</b>'), "&lt;b&gt;&quot;x&quot;&lt;/b&gt;")


class OldBrowserTests(unittest.TestCase):
    """Crude guard against modern syntax sneaking into the phone-side files."""

    def test_js_is_es3_style(self):
        with open(os.path.join(ROOT, "bigdash", "static", "dash.js")) as f:
            js = re.sub(r"/\*.*?\*/", "", f.read(), flags=re.S)
        for pattern in (r"=>", r"\blet\s", r"\bconst\s", r"\bfetch\(", r"classList", r"`",
                        r"\.forEach\(", r"\bPromise\b", r"\bclass\s"):
            self.assertIsNone(re.search(pattern, js), pattern)

    def test_css_avoids_modern_layout(self):
        with open(os.path.join(ROOT, "bigdash", "static", "dash.css")) as f:
            css = re.sub(r"/\*.*?\*/", "", f.read(), flags=re.S)
        for word in ("display: flex", "display: grid", "var(--", "calc("):
            self.assertNotIn(word, css)


if __name__ == "__main__":
    unittest.main()
