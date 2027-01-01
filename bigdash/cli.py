"""Command line entry: python3 -m bigdash [--config FILE] [--demo] [--port N]."""

import argparse
import signal
import sys
from collections import OrderedDict

from bigdash import NAME, TAGLINE, __version__
from bigdash import config as config_mod
from bigdash.boards import registry
from bigdash.server import DashServer, make_server
from bigdash.snmp import tools_available


def build_boards(cfg, demo):
    known = registry()
    boards = OrderedDict()
    for slug in cfg.server.boards:
        if slug not in known:
            raise config_mod.ConfigError("[server] boards: unknown board %r (known: %s)"
                                         % (slug, ", ".join(sorted(known))))
        boards[slug] = known[slug](cfg, demo=demo)
    if not boards:
        raise config_mod.ConfigError("[server] boards is empty")
    return boards


def main(argv=None):
    ap = argparse.ArgumentParser(prog="big-dash", description="%s - %s" % (NAME, TAGLINE))
    ap.add_argument("--config", default="config.ini", help="settings file (default: config.ini)")
    ap.add_argument("--demo", action="store_true", help="show simulated devices; no network access")
    ap.add_argument("--host", help="address to listen on (overrides config)")
    ap.add_argument("--port", type=int, help="port to listen on (overrides config)")
    ap.add_argument("--verbose", action="store_true", help="log every request")
    ap.add_argument("--version", action="version", version="big-dash " + __version__)
    args = ap.parse_args(argv)

    try:
        if args.demo:
            try:
                cfg = config_mod.load(args.config)
            except config_mod.ConfigError:
                cfg = config_mod.load(text="")
            cfg.devices = []   # demo never touches real devices
        else:
            cfg = config_mod.load(args.config)
        if args.host:
            cfg.server.host = args.host
        if args.port:
            cfg.server.port = args.port
        boards = build_boards(cfg, args.demo)
    except config_mod.ConfigError as e:
        sys.stderr.write("big-dash: %s\n" % e)
        sys.exit(2)

    if not args.demo:
        if any(d.check == "snmp" for d in cfg.devices) and not tools_available():
            sys.stderr.write("big-dash: SNMP tools missing. Install with: sudo apt install snmp\n")
            sys.exit(2)
        if not cfg.devices:
            sys.stderr.write("big-dash: warning: no [device:...] sections in %s\n" % args.config)

    app = DashServer(cfg, boards, demo=args.demo, verbose=args.verbose)
    try:
        httpd = make_server(app)
    except OSError as e:
        sys.stderr.write("big-dash: cannot listen on %s:%d: %s\n" % (cfg.server.host, cfg.server.port, e))
        sys.exit(1)

    for b in boards.values():
        b.start()

    def _stop(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _stop)
    shown = "this-machine's-ip" if cfg.server.host in ("0.0.0.0", "::") else cfg.server.host
    sys.stderr.write("%s %s%s: open http://%s:%d/ on a phone on the same network. Ctrl+C stops.\n"
                     % (NAME, __version__, " (DEMO MODE)" if args.demo else "", shown, cfg.server.port))
    sys.stderr.flush()
    try:
        httpd.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        for b in boards.values():
            b.stop()
        sys.stderr.write("big-dash: stopped\n")
