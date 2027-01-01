"""Collectors fetch one raw sample from one device.

A sample is a plain dict. Every key except "ok" is optional:
    ok          bool   device answered
    error       str    short reason when ok is False
    uptime_s    float  seconds since the device booted
    sys_name    str    name the device reports about itself
    iface       str    interface used for traffic
    in_octets   int    traffic counter (bytes received, since boot)
    out_octets  int    traffic counter (bytes sent, since boot)
    counter_bits int   32 or 64, so counter wrap-around can be handled
    cpu_pct     float  0-100
    mem_used    int    bytes
    mem_total   int    bytes

Counters (not rates) are returned; the network board turns two samples into
bits per second. The demo collector returns the same shape, so demo mode
exercises the same maths as real devices.
"""

import math
import random
import re
import subprocess
import time

from bigdash.snmp import SnmpClient, SnmpError, SnmpTimeout

# Standard OIDs (public MIBs; all read-only)
SYS_UPTIME = ".1.3.6.1.2.1.1.3.0"          # SNMPv2-MIB sysUpTime (agent uptime, 1/100 s)
SYS_NAME = ".1.3.6.1.2.1.1.5.0"            # SNMPv2-MIB sysName
HR_UPTIME = ".1.3.6.1.2.1.25.1.1.0"        # HOST-RESOURCES-MIB hrSystemUptime (host uptime)
UCD_MEM_TOTAL = ".1.3.6.1.4.1.2021.4.5.0"  # UCD-SNMP-MIB memTotalReal (KiB)
UCD_MEM_AVAIL = ".1.3.6.1.4.1.2021.4.6.0"  # memAvailReal (KiB)
UCD_MEM_BUFFER = ".1.3.6.1.4.1.2021.4.14.0"  # memBuffer (KiB)
UCD_MEM_CACHED = ".1.3.6.1.4.1.2021.4.15.0"  # memCached (KiB)
UCD_CPU_IDLE = ".1.3.6.1.4.1.2021.11.11.0"   # ssCpuIdle (%)

IF_NAME = ".1.3.6.1.2.1.31.1.1.1.1"        # IF-MIB ifName
IF_DESCR = ".1.3.6.1.2.1.2.2.1.2"          # IF-MIB ifDescr
IF_HC_IN = ".1.3.6.1.2.1.31.1.1.1.6"       # ifHCInOctets (64-bit)
IF_HC_OUT = ".1.3.6.1.2.1.31.1.1.1.10"     # ifHCOutOctets (64-bit)
IF_IN = ".1.3.6.1.2.1.2.2.1.10"            # ifInOctets (32-bit)
IF_OUT = ".1.3.6.1.2.1.2.2.1.16"           # ifOutOctets (32-bit)
HR_CPU_LOAD = ".1.3.6.1.2.1.25.3.3.1.2"    # hrProcessorLoad (% per core)
HR_STORAGE_TYPE = ".1.3.6.1.2.1.25.2.3.1.2"
HR_STORAGE_UNITS = ".1.3.6.1.2.1.25.2.3.1.4"
HR_STORAGE_SIZE = ".1.3.6.1.2.1.25.2.3.1.5"
HR_STORAGE_USED = ".1.3.6.1.2.1.25.2.3.1.6"
HR_STORAGE_RAM = ".1.3.6.1.2.1.25.2.1.2"

_SKIP_IFACE = re.compile(r"^(lo|loopback|null|dummy|ifb|sit|tun|teql|ip6tnl|gre)", re.I)


def _num(value):
    try:
        return int(str(value).split()[0])
    except (ValueError, IndexError):
        try:
            return float(str(value).split()[0])
        except (ValueError, IndexError):
            return None


def pick_interface(names, counters, wanted=""):
    """Choose which interface to report traffic for.

    names:    {index: name}
    counters: {index: (in_octets, out_octets)}
    wanted:   name from config (exact, case-insensitive, then substring match)
    Default is the busiest non-loopback interface since boot, which on a
    router is usually the internet (WAN) or uplink port.
    """
    usable = [i for i in counters if i in names or not names]
    if wanted:
        w = wanted.lower()
        for i in usable:
            if names.get(i, "").lower() == w:
                return i
        for i in usable:
            if w in names.get(i, "").lower():
                return i
        return None
    best, best_total = None, -1
    for i in usable:
        if _SKIP_IFACE.match(names.get(i, "")):
            continue
        total = counters[i][0] + counters[i][1]
        if total > best_total:
            best, best_total = i, total
    return best


class SnmpCollector(object):
    NAME_CACHE_SECONDS = 300

    def __init__(self, dev, runtime_dir):
        self.dev = dev
        self.client = SnmpClient(dev, runtime_dir)
        self._names = None
        self._names_at = 0
        self._use_hc = None
        self._use_ucd = None

    def _iface_names(self):
        now = time.time()
        if self._names is None or now - self._names_at > self.NAME_CACHE_SECONDS:
            names = self.client.walk(IF_NAME) or self.client.walk(IF_DESCR)
            self._names, self._names_at = names, now
        return self._names

    def _traffic(self, s):
        counters, bits = {}, 64
        if self._use_hc is not False:
            hin, hout = self.client.walk(IF_HC_IN), self.client.walk(IF_HC_OUT)
            counters = {i: (_num(hin[i]), _num(hout[i])) for i in hin if i in hout}
            self._use_hc = bool(counters)
        if not counters:
            lin, lout = self.client.walk(IF_IN), self.client.walk(IF_OUT)
            counters = {i: (_num(lin[i]), _num(lout[i])) for i in lin if i in lout}
            bits = 32
        counters = {i: c for i, c in counters.items() if c[0] is not None and c[1] is not None}
        if not counters:
            return
        names = self._iface_names()
        idx = pick_interface(names, counters, self.dev.interface)
        if idx is None:
            s["note"] = "interface %s not found" % self.dev.interface
            return
        s["iface"] = names.get(idx, "if%s" % idx)
        s["in_octets"], s["out_octets"] = counters[idx]
        s["counter_bits"] = bits

    def _cpu(self, s, basic):
        loads = [_num(v) for v in self.client.walk(HR_CPU_LOAD).values()]
        loads = [v for v in loads if v is not None]
        if loads:
            s["cpu_pct"] = float(sum(loads)) / len(loads)
        elif UCD_CPU_IDLE in basic and _num(basic[UCD_CPU_IDLE]) is not None:
            s["cpu_pct"] = 100.0 - _num(basic[UCD_CPU_IDLE])

    def _mem(self, s, basic):
        total, avail = _num(basic.get(UCD_MEM_TOTAL)), _num(basic.get(UCD_MEM_AVAIL))
        if total and avail is not None:
            # memAvailReal excludes buffers/cache; count those as free like `free` does.
            extra = (_num(basic.get(UCD_MEM_BUFFER)) or 0) + (_num(basic.get(UCD_MEM_CACHED)) or 0)
            free = min(total, avail + extra)
            s["mem_total"] = total * 1024
            s["mem_used"] = (total - free) * 1024
            return
        types = self.client.walk(HR_STORAGE_TYPE)
        for idx, t in types.items():
            if t.strip() == HR_STORAGE_RAM:
                got = self.client.get([HR_STORAGE_UNITS + "." + idx,
                                       HR_STORAGE_SIZE + "." + idx,
                                       HR_STORAGE_USED + "." + idx])
                units = _num(got.get(HR_STORAGE_UNITS + "." + idx))
                size = _num(got.get(HR_STORAGE_SIZE + "." + idx))
                used = _num(got.get(HR_STORAGE_USED + "." + idx))
                if units and size:
                    s["mem_total"] = size * units
                    s["mem_used"] = (used or 0) * units
                return

    def collect(self):
        try:
            basic = self.client.get([SYS_UPTIME, SYS_NAME, HR_UPTIME, UCD_MEM_TOTAL,
                                     UCD_MEM_AVAIL, UCD_MEM_BUFFER, UCD_MEM_CACHED,
                                     UCD_CPU_IDLE])
        except SnmpTimeout:
            return {"ok": False, "error": "no response"}
        except SnmpError as e:
            return {"ok": False, "error": str(e)}
        if not basic:
            return {"ok": False, "error": "empty response"}
        s = {"ok": True}
        ticks = _num(basic.get(HR_UPTIME)) or _num(basic.get(SYS_UPTIME))
        if ticks is not None:
            s["uptime_s"] = ticks / 100.0
        if basic.get(SYS_NAME):
            s["sys_name"] = basic[SYS_NAME]
        # Optional parts: a device that lacks one still shows as UP.
        for part in (self._traffic, lambda x: self._cpu(x, basic), lambda x: self._mem(x, basic)):
            try:
                part(s)
            except SnmpError:
                pass
        return s


class PingCollector(object):
    """Up/down only, for devices without SNMP (printers, TVs, cameras)."""

    def __init__(self, dev):
        self.dev = dev

    def collect(self):
        cmd = ["ping", "-n", "-q", "-c", "1", "-W", str(self.dev.timeout), self.dev.address]
        try:
            p = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=self.dev.timeout + 5)
        except (OSError, subprocess.TimeoutExpired):
            return {"ok": False, "error": "ping failed"}
        if p.returncode == 0:
            return {"ok": True}
        return {"ok": False, "error": "no reply to ping"}


class DemoCollector(object):
    """Simulated device for demo mode. Made-up names, no network access."""

    def __init__(self, profile, seed=0):
        self.p = profile
        self.rng = random.Random(seed)
        self.t0 = time.time()
        self.in_oct = self.rng.randint(10 ** 9, 10 ** 11)
        self.out_oct = self.in_oct // 7
        self.last = self.t0

    def _wave(self, lo, hi, period, phase=0.0):
        now = time.time()
        x = (math.sin((now - self.t0) * 2 * math.pi / period + phase) + 1) / 2
        return lo + (hi - lo) * x + self.rng.uniform(-0.05, 0.05) * (hi - lo)

    def collect(self):
        p = self.p
        now = time.time()
        if p.get("down"):
            return {"ok": False, "error": "no response"}
        if p.get("ping_only"):
            return {"ok": True}
        s = {"ok": True, "uptime_s": p["uptime_s"] + (now - self.t0)}
        dt = max(0.001, now - self.last)
        self.last = now
        in_bps = max(0.0, self._wave(p["in_mbps"][0], p["in_mbps"][1], p.get("period", 90)) * 1e6)
        out_bps = max(0.0, self._wave(p["out_mbps"][0], p["out_mbps"][1], p.get("period", 90), 1.3) * 1e6)
        self.in_oct = (self.in_oct + int(in_bps * dt / 8)) % (2 ** 64)
        self.out_oct = (self.out_oct + int(out_bps * dt / 8)) % (2 ** 64)
        s.update({
            "iface": p.get("iface", "eth0"),
            "in_octets": self.in_oct,
            "out_octets": self.out_oct,
            "counter_bits": 64,
        })
        if "cpu" in p:
            s["cpu_pct"] = min(100.0, max(0.0, self._wave(p["cpu"][0], p["cpu"][1], p.get("period", 90) * 0.7, 0.5)))
        if "mem_total" in p:
            frac = min(0.99, max(0.01, self._wave(p["mem"][0], p["mem"][1], 600)))
            s["mem_total"] = p["mem_total"]
            s["mem_used"] = int(p["mem_total"] * frac)
        return s


DAY = 86400
# Fake devices shown in demo mode. Names and numbers are invented.
DEMO_DEVICES = [
    ("router", "Router", {"uptime_s": 41 * DAY + 3 * 3600, "iface": "wan",
                          "in_mbps": (20, 85), "out_mbps": (2, 12), "cpu": (8, 30),
                          "mem": (0.40, 0.48), "mem_total": 512 * 2 ** 20, "period": 80}),
    ("nas", "NAS", {"uptime_s": 12 * DAY + 7 * 3600, "iface": "eth0",
                    "in_mbps": (1, 40), "out_mbps": (5, 120), "cpu": (30, 96),
                    "mem": (0.70, 0.78), "mem_total": 8 * 2 ** 30, "period": 60}),
    ("server", "Home Server", {"uptime_s": 6 * DAY + 50 * 60, "iface": "enp3s0",
                               "in_mbps": (0.5, 8), "out_mbps": (0.2, 3), "cpu": (10, 45),
                               "mem": (0.55, 0.63), "mem_total": 16 * 2 ** 30, "period": 120}),
    ("wifi", "Wi-Fi Upstairs", {"uptime_s": 3 * DAY + 2 * 3600, "iface": "br-lan",
                                "in_mbps": (3, 25), "out_mbps": (1, 6), "cpu": (2, 15),
                                "mem": (0.33, 0.37), "mem_total": 256 * 2 ** 20, "period": 70}),
    ("printer", "Printer", {"ping_only": True}),
    ("garage", "Garage Pi", {"down": True, "last_seen_ago": 2 * 3600 + 17 * 60}),
]
