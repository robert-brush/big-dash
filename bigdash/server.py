"""The web server: read-only, local network only, standard library only."""

import ipaddress
import json
import os
import re
import socket
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

from bigdash import NAME, TAGLINE, __version__
from bigdash.fmt import esc

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
STATIC_TYPES = {".css": "text/css; charset=utf-8", ".js": "application/javascript; charset=utf-8",
                ".png": "image/png", ".ico": "image/x-icon"}
# Query options a page URL may carry (passed through to the live fragment).
PAGE_OPTIONS = ("cols", "only", "scale")
_HOST_IP = re.compile(r"^\[?[0-9a-fA-F:.]+\]?(:\d+)?$")


def client_allowed(ip, networks):
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if getattr(addr, "ipv4_mapped", None):
        addr = addr.ipv4_mapped
    return any(addr in n for n in networks if n.version == addr.version)


def host_allowed(host_header, extra_hosts):
    """Defends against DNS rebinding: only accept Host values that name this
    machine on the LAN (an IP, localhost, a bare hostname, *.local, *.lan,
    *.home.arpa, or anything listed in allowed_hosts)."""
    if not host_header:
        return True  # very old HTTP/1.0 clients
    host = host_header.strip().lower()
    if _HOST_IP.match(host):
        return True
    name = host.rsplit(":", 1)[0] if ":" in host else host
    if name in extra_hosts or name == "localhost":
        return True
    if "." not in name:
        return True
    for suffix in (".local", ".lan", ".home", ".home.arpa", ".internal", ".localdomain"):
        if name.endswith(suffix):
            return True
    return False


class DashServer(object):
    def __init__(self, config, boards, demo=False, verbose=False):
        self.config = config
        self.boards = boards          # ordered dict slug -> Board
        self.demo = demo
        self.verbose = verbose
        self.started = time.time()

    # -- rendering -------------------------------------------------------
    def clock_text(self):
        t = time.localtime()
        if self.config.server.clock == "12h":
            return time.strftime("%I:%M", t).lstrip("0") + (" am" if t.tm_hour < 12 else " pm")
        return time.strftime("%H:%M", t)

    def render_live(self, board, options):
        text, level = board.summary()
        nav = ""
        if len(self.boards) > 1:
            links = []
            for slug, b in self.boards.items():
                cls = "on" if b is board else ""
                links.append('<a class="%s" href="/b/%s">%s</a>' % (cls, esc(slug), esc(b.title)))
            nav = '<span class="nav">%s</span>' % "".join(links)
        demo = '<span class="demo">DEMO</span>' if self.demo else ""
        return ('<div class="hdr"><span class="hl"><span class="clock">%s</span>'
                '<span class="brand">%s</span>%s<span class="board">%s</span>%s</span>'
                '<span class="hr"><span class="sum %s">%s</span></span></div>%s'
                % (self.clock_text(), NAME, demo, esc(board.title), nav, level, esc(text),
                   board.render(options)))

    def render_page(self, board, options):
        qs = urlencode([(k, options[k]) for k in PAGE_OPTIONS if options.get(k)])
        live_url = "/b/%s/live%s" % (board.slug, "?" + qs if qs else "")
        scale = options.get("scale", "")
        try:
            scale = max(0.3, min(3.0, float(scale))) if scale else 1.0
        except ValueError:
            scale = 1.0
        return (
            '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no">'
            '<meta name="apple-mobile-web-app-capable" content="yes">'
            '<meta name="mobile-web-app-capable" content="yes">'
            '<meta name="apple-mobile-web-app-status-bar-style" content="black">'
            '<meta name="theme-color" content="#000000">'
            '<meta name="description" content="%s">'
            '<title>%s - %s</title>'
            '<link rel="stylesheet" href="/static/dash.css?v=%s">'
            '<noscript><meta http-equiv="refresh" content="%d"></noscript>'
            '</head><body>'
            '<div id="wrap" data-live="%s" data-refresh="%d" data-scale="%s">'
            '<div id="lost">NO CONNECTION TO BIG DASH SERVER</div>'
            '<div id="live">%s</div></div>'
            '<script src="/static/dash.js?v=%s"></script>'
            '</body></html>'
            % (esc(TAGLINE), NAME, esc(board.title), __version__,
               max(10, self.config.server.refresh_seconds), esc(live_url),
               self.config.server.refresh_seconds, scale,
               self.render_live(board, options), __version__))

    def render_index(self):
        items = "".join('<li><a href="/b/%s">%s</a></li>' % (esc(s), esc(b.title))
                        for s, b in self.boards.items())
        return ('<!DOCTYPE html>\n<html><head><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width, initial-scale=1">'
                '<title>%s</title><link rel="stylesheet" href="/static/dash.css?v=%s"></head>'
                '<body><div class="index"><h1>%s</h1><p>%s</p><ul>%s</ul></div></body></html>'
                % (NAME, __version__, NAME, esc(TAGLINE), items))


def make_handler(app):
    allowed_nets = app.config.server.allowed_networks
    allowed_hosts = app.config.server.allowed_hosts

    class Handler(BaseHTTPRequestHandler):
        server_version = "big-dash/" + __version__
        sys_version = ""
        protocol_version = "HTTP/1.0"

        def log_message(self, fmt, *args):
            if app.verbose:
                sys.stderr.write("%s %s\n" % (self.client_address[0], fmt % args))

        def _send(self, code, body, ctype="text/html; charset=utf-8", cache=False, extra=None):
            if isinstance(body, str):
                body = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "public, max-age=86400" if cache else "no-store, no-cache, must-revalidate")
            if not cache:
                self.send_header("Pragma", "no-cache")
                self.send_header("Expires", "0")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                             "img-src 'self'; connect-src 'self'; frame-ancestors 'none'")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _refuse_other_methods(self):
            self._send(405, "read-only\n", "text/plain; charset=utf-8", extra={"Allow": "GET, HEAD"})

        do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _refuse_other_methods

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            if not client_allowed(self.client_address[0], allowed_nets):
                return self._send(403, "BIG DASH is for the local network only.\n", "text/plain; charset=utf-8")
            if not host_allowed(self.headers.get("Host", ""), allowed_hosts):
                return self._send(403, "Unknown host name. Add it to allowed_hosts in config.ini.\n",
                                  "text/plain; charset=utf-8")
            url = urlsplit(self.path)
            path = url.path
            q = parse_qs(url.query)
            options = dict((k, v[0][:200]) for k, v in q.items() if v)
            try:
                return self._route(path, options)
            except Exception as e:  # keep serving; report without internals
                sys.stderr.write("big-dash: error serving %s: %r\n" % (path, e))
                return self._send(500, "internal error\n", "text/plain; charset=utf-8")

        def _route(self, path, options):
            boards = app.boards
            if path == "/":
                if len(boards) == 1:
                    board = list(boards.values())[0]
                    return self._send(200, app.render_page(board, options))
                return self._send(200, app.render_index())
            if path == "/healthz":
                return self._send(200, "ok\n", "text/plain; charset=utf-8")
            if path.startswith("/static/"):
                name = path[len("/static/"):]
                if not re.match(r"^[a-z0-9_-]+\.[a-z]+$", name):
                    return self._send(404, "not found\n", "text/plain; charset=utf-8")
                full = os.path.join(STATIC_DIR, name)
                ext = os.path.splitext(name)[1]
                if ext not in STATIC_TYPES or not os.path.isfile(full):
                    return self._send(404, "not found\n", "text/plain; charset=utf-8")
                with open(full, "rb") as f:
                    return self._send(200, f.read(), STATIC_TYPES[ext], cache=True)
            m = re.match(r"^/api/([a-z0-9_-]+)\.json$", path)
            if m and m.group(1) in boards:
                data = boards[m.group(1)].snapshot()
                return self._send(200, json.dumps(data, indent=1, sort_keys=True),
                                  "application/json; charset=utf-8")
            m = re.match(r"^/b/([a-z0-9_-]+)(/live)?/?$", path)
            if m and m.group(1) in boards:
                board = boards[m.group(1)]
                if m.group(2):
                    return self._send(200, app.render_live(board, options))
                return self._send(200, app.render_page(board, options))
            return self._send(404, "not found\n", "text/plain; charset=utf-8")

    return Handler


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class _Server6(_Server):
    address_family = socket.AF_INET6


def make_server(app):
    host, port = app.config.server.host, app.config.server.port
    cls = _Server6 if ":" in host else _Server
    return cls((host, port), make_handler(app))
