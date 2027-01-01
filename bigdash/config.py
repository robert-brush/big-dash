"""Reads config.ini (INI format, Python standard library only).

Layout:
    [server]            web server and polling settings
    [device:<id>]       one section per network device (network board)
    [<board slug>]      optional settings for a future board, e.g. [plumbing]
"""

import configparser
import ipaddress
import os
import re

DEFAULT_ALLOWED_NETWORKS = [
    "127.0.0.0/8",      # this machine
    "10.0.0.0/8",       # private (RFC 1918)
    "172.16.0.0/12",    # private (RFC 1918)
    "192.168.0.0/16",   # private (RFC 1918)
    "169.254.0.0/16",   # link-local
    "::1/128",          # this machine, IPv6
    "fc00::/7",         # private IPv6 (unique local)
    "fe80::/10",        # link-local IPv6
]


class ConfigError(Exception):
    pass


class ServerConfig(object):
    def __init__(self):
        self.host = "0.0.0.0"
        self.port = 8088
        self.poll_seconds = 10
        self.refresh_seconds = 5
        self.clock = "24h"
        self.boards = ["network"]
        self.allowed_networks = [ipaddress.ip_network(n) for n in DEFAULT_ALLOWED_NETWORKS]
        self.allowed_hosts = []


class DeviceConfig(object):
    def __init__(self, dev_id):
        self.id = dev_id
        self.name = dev_id
        self.address = ""
        self.port = 161
        self.check = "snmp"          # snmp | ping
        self.version = "2c"          # 2c | 3
        self.community = ""
        self.username = ""
        self.security_level = ""     # noAuthNoPriv | authNoPriv | authPriv (default: from passwords)
        self.auth_protocol = "SHA"
        self.auth_password = ""
        self.priv_protocol = "AES"
        self.priv_password = ""
        self.interface = ""          # interface name for traffic; empty = busiest
        self.timeout = 2
        self.retries = 1

    def __repr__(self):
        # Never print passwords.
        return "DeviceConfig(%r, %r, check=%r)" % (self.id, self.name, self.check)


class Config(object):
    def __init__(self):
        self.server = ServerConfig()
        self.devices = []
        self.sections = {}   # raw dicts for boards that want their own settings
        self.path = None


def _split_list(value):
    return [v.strip() for v in re.split(r"[,\s]+", value or "") if v.strip()]


def _int(section, key, default, lo=None, hi=None):
    raw = section.get(key, None)
    if raw is None or raw.strip() == "":
        return default
    try:
        val = int(raw)
    except ValueError:
        raise ConfigError("[%s] %s must be a whole number, got %r" % (section.name, key, raw))
    if (lo is not None and val < lo) or (hi is not None and val > hi):
        raise ConfigError("[%s] %s must be between %s and %s" % (section.name, key, lo, hi))
    return val


def load(path=None, text=None):
    """Load config from a file path or a string. Missing file -> defaults."""
    cp = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=(";", "#"))
    cp.optionxform = str.lower
    cfg = Config()
    if text is not None:
        cp.read_string(text)
    elif path is not None:
        if not os.path.exists(path):
            raise ConfigError("config file not found: %s" % path)
        cfg.path = path
        with open(path, "r") as f:
            cp.read_file(f)

    if cp.has_section("server"):
        s = cp["server"]
        srv = cfg.server
        srv.host = s.get("host", srv.host).strip()
        srv.port = _int(s, "port", srv.port, 1, 65535)
        srv.poll_seconds = _int(s, "poll_seconds", srv.poll_seconds, 2, 3600)
        srv.refresh_seconds = _int(s, "refresh_seconds", srv.refresh_seconds, 1, 3600)
        srv.clock = s.get("clock", srv.clock).strip().lower()
        if srv.clock not in ("24h", "12h"):
            raise ConfigError("[server] clock must be 24h or 12h")
        if s.get("boards"):
            srv.boards = _split_list(s.get("boards"))
        if s.get("allowed_networks"):
            try:
                srv.allowed_networks = [ipaddress.ip_network(n, strict=False)
                                        for n in _split_list(s.get("allowed_networks"))]
            except ValueError as e:
                raise ConfigError("[server] allowed_networks: %s" % e)
        srv.allowed_hosts = [h.lower() for h in _split_list(s.get("allowed_hosts", ""))]

    seen = set()
    for name in cp.sections():
        if name == "server":
            continue
        if not name.startswith("device:"):
            cfg.sections[name] = dict(cp[name])
            continue
        dev_id = name.split(":", 1)[1].strip()
        if not re.match(r"^[A-Za-z0-9_-]+$", dev_id):
            raise ConfigError("[%s]: device id may only use letters, digits, - and _" % name)
        if dev_id in seen:
            raise ConfigError("duplicate device [%s]" % name)
        seen.add(dev_id)
        s = cp[name]
        d = DeviceConfig(dev_id)
        d.name = s.get("name", dev_id).strip() or dev_id
        d.address = s.get("address", "").strip()
        if not d.address:
            raise ConfigError("[%s] needs an address" % name)
        if not re.match(r"^[A-Za-z0-9.:_-]+$", d.address):
            raise ConfigError("[%s] address has unexpected characters" % name)
        d.check = s.get("check", d.check).strip().lower()
        if d.check not in ("snmp", "ping"):
            raise ConfigError("[%s] check must be snmp or ping" % name)
        d.port = _int(s, "port", d.port, 1, 65535)
        d.version = s.get("version", d.version).strip().lower().lstrip("v")
        if d.version not in ("2c", "3"):
            raise ConfigError("[%s] version must be 2c or 3" % name)
        d.community = s.get("community", "").strip()
        d.username = s.get("username", "").strip()
        d.security_level = s.get("security_level", "").strip()
        d.auth_protocol = s.get("auth_protocol", d.auth_protocol).strip().upper()
        d.auth_password = s.get("auth_password", "").strip()
        d.priv_protocol = s.get("priv_protocol", d.priv_protocol).strip().upper()
        d.priv_password = s.get("priv_password", "").strip()
        d.interface = s.get("interface", "").strip()
        d.timeout = _int(s, "timeout", d.timeout, 1, 30)
        d.retries = _int(s, "retries", d.retries, 0, 5)
        if d.check == "snmp":
            if d.version == "2c" and not d.community:
                raise ConfigError("[%s] SNMP v2c needs a community" % name)
            if d.version == "3" and not d.username:
                raise ConfigError("[%s] SNMP v3 needs a username" % name)
            for key in ("community", "username", "auth_password", "priv_password"):
                if re.search(r"[\r\n]", getattr(d, key)):
                    raise ConfigError("[%s] %s may not contain line breaks" % (name, key))
            if d.auth_password and len(d.auth_password) < 8:
                raise ConfigError("[%s] auth_password must be at least 8 characters (SNMP rule)" % name)
            if d.priv_password and len(d.priv_password) < 8:
                raise ConfigError("[%s] priv_password must be at least 8 characters (SNMP rule)" % name)
        cfg.devices.append(d)
    return cfg
