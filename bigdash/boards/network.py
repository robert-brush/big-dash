"""Network board: up/down, uptime, traffic, CPU and memory per device."""

import shutil
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from bigdash.boards import Board
from bigdash.collectors import (DEMO_DEVICES, DemoCollector, PingCollector,
                                SnmpCollector)
from bigdash.fmt import bits_per_second, duration, esc

WARN_PCT = 85.0


def counter_delta(prev, cur, bits):
    """Difference between two counter readings, allowing one wrap-around.

    Returns None when the counter went backwards by more than a wrap would
    explain (device rebooted or counters were reset)."""
    if prev is None or cur is None:
        return None
    if cur >= prev:
        return cur - prev
    wrapped = cur + (2 ** bits) - prev
    # A real 32-bit wrap only happens near the top of the range.
    if bits == 32 and prev > 2 ** 31:
        return wrapped
    return None


class DeviceState(object):
    def __init__(self, dev_id, name, check):
        self.id = dev_id
        self.name = name
        self.check = check
        self.status = "waiting"     # waiting | up | down
        self.error = ""
        self.last_ok = None
        self.last_poll = None
        self.sample = {}
        self.in_bps = None
        self.out_bps = None
        self._prev = None           # (time, iface, in, out)

    def update(self, sample, now):
        self.last_poll = now
        if not sample.get("ok"):
            self.status = "down"
            self.error = sample.get("error", "no response")
            self.in_bps = self.out_bps = None
            self._prev = None
            return
        self.status = "up"
        self.error = ""
        self.last_ok = now
        self.sample = sample
        cur_in, cur_out = sample.get("in_octets"), sample.get("out_octets")
        iface = sample.get("iface")
        if cur_in is None or cur_out is None:
            self.in_bps = self.out_bps = None
            self._prev = None
            return
        prev = self._prev
        self._prev = (now, iface, cur_in, cur_out)
        if prev is None or prev[1] != iface or now <= prev[0]:
            return  # need two readings of the same interface for a rate
        bits = sample.get("counter_bits", 64)
        dt = now - prev[0]
        d_in = counter_delta(prev[2], cur_in, bits)
        d_out = counter_delta(prev[3], cur_out, bits)
        self.in_bps = d_in * 8.0 / dt if d_in is not None else None
        self.out_bps = d_out * 8.0 / dt if d_out is not None else None

    def to_dict(self):
        s = self.sample if self.status == "up" else {}
        mem_pct = None
        if s.get("mem_total"):
            mem_pct = 100.0 * s.get("mem_used", 0) / s["mem_total"]
        return {
            "id": self.id,
            "name": self.name,
            "check": self.check,
            "status": self.status,
            "error": self.error,
            "last_ok": self.last_ok,
            "last_poll": self.last_poll,
            "sys_name": s.get("sys_name"),
            "uptime_s": s.get("uptime_s"),
            "iface": s.get("iface"),
            "in_bps": self.in_bps,
            "out_bps": self.out_bps,
            "cpu_pct": s.get("cpu_pct"),
            "mem_pct": mem_pct,
            "mem_used": s.get("mem_used"),
            "mem_total": s.get("mem_total"),
            "note": s.get("note"),
        }


class NetworkBoard(Board):
    slug = "network"
    title = "Network"

    def __init__(self, config, demo=False):
        Board.__init__(self, config, demo)
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.thread = None
        self.runtime_dir = None
        self.poll_seconds = config.server.poll_seconds
        self.devices = []   # list of (collector, state)
        self.last_cycle = None
        if demo:
            self._setup_demo()
        else:
            self._setup_real()

    def _setup_demo(self):
        now = time.time()
        for n, (dev_id, name, profile) in enumerate(DEMO_DEVICES):
            check = "ping" if profile.get("ping_only") else "snmp"
            st = DeviceState(dev_id, name, check)
            if profile.get("down"):
                st.last_ok = now - profile.get("last_seen_ago", 3600)
            self.devices.append((DemoCollector(profile, seed=n), st))

    def _setup_real(self):
        self.runtime_dir = tempfile.mkdtemp(prefix="big-dash-")
        for dev in self.config.devices:
            if dev.check == "ping":
                col = PingCollector(dev)
            else:
                col = SnmpCollector(dev, self.runtime_dir)
            self.devices.append((col, DeviceState(dev.id, dev.name, dev.check)))

    # -- polling ---------------------------------------------------------
    def poll_once(self):
        if not self.devices:
            return

        def one(pair):
            col, st = pair
            try:
                sample = col.collect()
            except Exception as e:  # never let one device stop the loop
                sample = {"ok": False, "error": "error: %s" % e.__class__.__name__}
            with self.lock:
                st.update(sample, time.time())

        with ThreadPoolExecutor(max_workers=min(8, len(self.devices))) as pool:
            list(pool.map(one, self.devices))
        with self.lock:
            self.last_cycle = time.time()

    def _loop(self):
        while not self.stop_event.is_set():
            started = time.time()
            self.poll_once()
            wait = self.poll_seconds - (time.time() - started)
            self.stop_event.wait(max(1.0, wait))

    def start(self):
        self.thread = threading.Thread(target=self._loop, name="big-dash-network")
        self.thread.daemon = True
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=5)
        if self.runtime_dir:
            shutil.rmtree(self.runtime_dir, ignore_errors=True)  # removes SNMP credential files

    # -- output ----------------------------------------------------------
    def snapshot(self):
        with self.lock:
            return {"board": self.slug, "demo": self.demo, "last_cycle": self.last_cycle,
                    "devices": [st.to_dict() for _, st in self.devices]}

    def summary(self):
        devs = self.snapshot()["devices"]
        if not devs:
            return ("no devices configured", "warn")
        up = len([d for d in devs if d["status"] == "up"])
        down = len([d for d in devs if d["status"] == "down"])
        if down:
            return ("%d DOWN" % down, "bad")
        if up < len(devs):
            return ("checking...", "warn")
        return ("ALL %d UP" % up, "ok")

    def render(self, options):
        devs = self.snapshot()["devices"]
        only = options.get("only")
        if only:
            wanted = [x.strip() for x in only.split(",") if x.strip()]
            devs = [d for d in devs if d["id"] in wanted]
        if not devs:
            return ('<div class="empty">No devices to show.<br><small>Add [device:...] '
                    'sections to config.ini, or run with --demo.</small></div>')
        cols = options.get("cols", "")
        col_class = "c%s" % cols if cols in ("1", "2", "3", "4") else "cauto"
        now = time.time()
        parts = ['<div class="cards %s">' % col_class]
        for d in devs:
            parts.append(self._card(d, now))
        parts.append("</div>")
        return "".join(parts)

    def _bar(self, label, pct):
        if pct is None:
            return ""
        pct = max(0.0, min(100.0, pct))
        level = "warn" if pct >= WARN_PCT else "ok"
        return ('<div class="metric"><span class="lbl">%s</span>'
                '<span class="bar"><span class="track"><span class="fill %s" style="width:%d%%">'
                '</span></span></span><span class="val nw %s">%d%%</span></div>'
                % (label, level, int(round(pct)), level, int(round(pct))))

    def _card(self, d, now):
        status = d["status"]
        badge = {"up": "UP", "down": "DOWN"}.get(status, "...")
        out = ['<div class="card %s"><div class="in">' % status,
               '<div class="top"><span class="badge %s">%s</span>'
               '<span class="name nw">%s</span></div>' % (status, badge, esc(d["name"]))]
        if status == "down":
            if d["last_ok"]:
                out.append('<div class="line nw">last seen %s ago</div>' % duration(now - d["last_ok"]))
            else:
                out.append('<div class="line">not seen since start</div>')
            out.append('<div class="line dim">%s</div>' % esc(d["error"] or "no response"))
        elif status == "up":
            if d["uptime_s"] is not None:
                out.append('<div class="line nw">up <b>%s</b></div>' % duration(d["uptime_s"]))
            elif d["check"] == "ping":
                out.append('<div class="line dim">ping only</div>')
            if d["iface"]:
                out.append('<div class="traffic"><span class="t nw"><span class="lbl">IN</span> %s</span>'
                           '<span class="t nw"><span class="lbl">OUT</span> %s</span></div>'
                           % (bits_per_second(d["in_bps"]), bits_per_second(d["out_bps"])))
            out.append(self._bar("CPU", d["cpu_pct"]))
            out.append(self._bar("MEM", d["mem_pct"]))
            if d["note"]:
                out.append('<div class="line dim">%s</div>' % esc(d["note"]))
        else:
            out.append('<div class="line dim">checking...</div>')
        out.append("</div></div>")
        return "".join(out)
