"""Talks to a real Net-SNMP agent started just for the test.

Skipped unless `snmpd`, `snmpget` and `snmpbulkwalk` are installed
(sudo apt install snmp snmpd). The agent listens on 127.0.0.1 only.
"""
import os
import shutil
import signal
import socket
import subprocess
import tempfile
import time
import unittest

from bigdash import config
from bigdash.boards.network import NetworkBoard

SNMPD = shutil.which("snmpd") or ("/usr/sbin/snmpd" if os.path.exists("/usr/sbin/snmpd") else None)


def free_udp_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@unittest.skipUnless(SNMPD and shutil.which("snmpget") and shutil.which("snmpbulkwalk"),
                     "Net-SNMP agent/tools not installed")
class LiveSnmpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="big-dash-test-")
        cls.port = free_udp_port()
        conf = os.path.join(cls.tmp, "snmpd.conf")
        with open(conf, "w") as f:
            f.write("agentAddress udp:127.0.0.1:%d\n"
                    "rocommunity test-community 127.0.0.1\n"
                    'createUser test-user SHA "test-auth-pass" AES "test-priv-pass"\n'
                    "rouser test-user priv\n" % cls.port)
        cls.proc = subprocess.Popen([SNMPD, "-f", "-C", "-c", conf, "-Lf", os.path.join(cls.tmp, "log"),
                                     "--persistentDir=" + cls.tmp],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1.5)

    @classmethod
    def tearDownClass(cls):
        cls.proc.send_signal(signal.SIGTERM)
        cls.proc.wait(timeout=5)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def board(self):
        text = ("[device:v2]\naddress=127.0.0.1\nport=%(p)d\ncommunity=test-community\n"
                "[device:v3]\naddress=127.0.0.1\nport=%(p)d\nversion=3\nusername=test-user\n"
                "auth_password=test-auth-pass\npriv_password=test-priv-pass\n"
                "[device:wrong]\naddress=127.0.0.1\nport=%(p)d\ncommunity=wrong\ntimeout=1\nretries=0\n"
                "[device:v3wrong]\naddress=127.0.0.1\nport=%(p)d\nversion=3\nusername=test-user\n"
                "auth_password=not-the-password\npriv_password=test-priv-pass\ntimeout=1\nretries=0\n"
                % {"p": self.port})
        return NetworkBoard(config.load(text=text))

    def test_poll(self):
        b = self.board()
        try:
            b.poll_once()
            time.sleep(1.2)
            b.poll_once()
            devs = dict((d["id"], d) for d in b.snapshot()["devices"])
        finally:
            b.stop()
        for key in ("v2", "v3"):
            d = devs[key]
            self.assertEqual(d["status"], "up", d)
            self.assertGreater(d["uptime_s"], 0)
            # CPU load appears only once snmpd has run for about a minute.
            if d["cpu_pct"] is not None:
                self.assertTrue(0 <= d["cpu_pct"] <= 100)
            self.assertGreater(d["mem_total"], 0)
            self.assertTrue(0 <= d["mem_pct"] <= 100)
            self.assertTrue(d["iface"])
            self.assertIsNotNone(d["in_bps"])
        self.assertEqual(devs["wrong"]["status"], "down")
        self.assertEqual(devs["v3wrong"]["status"], "down")

    def test_credential_files_removed(self):
        b = self.board()
        rd = b.runtime_dir
        mode = os.stat(os.path.join(rd, "snmp-v2", "snmp.conf")).st_mode & 0o777
        self.assertEqual(mode, 0o600)
        self.assertEqual(os.stat(rd).st_mode & 0o777, 0o700)
        b.stop()
        self.assertFalse(os.path.exists(rd))


if __name__ == "__main__":
    unittest.main()
