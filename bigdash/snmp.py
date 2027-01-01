"""SNMP reads using the Net-SNMP command line tools (Ubuntu package "snmp").

Why the command line tools and not a Python library: they ship with Ubuntu,
are stable, support SNMP v2c and v3, and keep BIG DASH free of pip packages.

Credentials never go on the command line (where other users could see them
with `ps`). Each device gets its own snmp.conf in a private temporary folder
(mode 0700, file mode 0600) and the tools find it via SNMPCONFPATH.
Only GET and WALK requests are ever sent: BIG DASH is read-only.
"""

import os
import re
import shutil
import subprocess

_LINE = re.compile(r"^(\.?[0-9][0-9.]*)\s*(.*)$")
_MISSING = (
    "No Such Object",
    "No Such Instance",
    "No more variables",
)


class SnmpError(Exception):
    pass


class SnmpTimeout(SnmpError):
    pass


def tools_available():
    return bool(shutil.which("snmpget") and shutil.which("snmpbulkwalk"))


def parse_output(text):
    """Parse `-On -Oq -Ot -Oe` output into an ordered list of (oid, value)."""
    out = []
    for line in text.splitlines():
        line = line.rstrip("\r")
        m = _LINE.match(line.strip())
        if not m:
            continue
        oid, value = m.group(1), m.group(2).strip()
        if not oid.startswith("."):
            oid = "." + oid
        if any(value.startswith(p) for p in _MISSING):
            continue
        if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
            value = value[1:-1].replace('\\"', '"')
        out.append((oid, value))
    return out


def _conf_text(dev):
    lines = []
    if dev.version == "2c":
        lines.append("defVersion 2c")
        lines.append("defCommunity %s" % dev.community)
    else:
        level = dev.security_level
        if not level:
            if dev.auth_password and dev.priv_password:
                level = "authPriv"
            elif dev.auth_password:
                level = "authNoPriv"
            else:
                level = "noAuthNoPriv"
        lines.append("defVersion 3")
        lines.append("defSecurityName %s" % dev.username)
        lines.append("defSecurityLevel %s" % level)
        if dev.auth_password:
            lines.append("defAuthType %s" % dev.auth_protocol)
            lines.append("defAuthPassphrase %s" % dev.auth_password)
        if dev.priv_password:
            lines.append("defPrivType %s" % dev.priv_protocol)
            lines.append("defPrivPassphrase %s" % dev.priv_password)
    return "\n".join(lines) + "\n"


class SnmpClient(object):
    def __init__(self, dev, runtime_dir):
        self.dev = dev
        self.confdir = os.path.join(runtime_dir, "snmp-" + dev.id)
        os.mkdir(self.confdir, 0o700)
        path = os.path.join(self.confdir, "snmp.conf")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(_conf_text(dev))
        addr = dev.address
        if ":" in addr:
            self.target = "udp6:[%s]:%d" % (addr, dev.port)
        else:
            self.target = "udp:%s:%d" % (addr, dev.port)
        self.env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "SNMPCONFPATH": self.confdir,
            "HOME": self.confdir,
            "MIBS": "",
        }

    def _run(self, tool, oids):
        cmd = [tool, "-m", "", "-On", "-Oq", "-Ot", "-Oe",
               "-t", str(self.dev.timeout), "-r", str(self.dev.retries),
               self.target] + list(oids)
        limit = (self.dev.timeout * (self.dev.retries + 1)) * 4 + 10
        try:
            p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               env=self.env, timeout=limit)
        except subprocess.TimeoutExpired:
            raise SnmpTimeout("no response")
        out = p.stdout.decode("utf-8", "replace")
        err = p.stderr.decode("utf-8", "replace").strip()
        if p.returncode != 0:
            if "Timeout" in err:
                raise SnmpTimeout("no response")
            first = err.splitlines()[-1] if err else "snmp error %d" % p.returncode
            # Avoid echoing anything that could contain a secret.
            raise SnmpError(first[:120])
        return parse_output(out)

    def get(self, oids):
        """GET a list of OIDs. Returns {oid: value} for the ones that exist."""
        return dict(self._run("snmpget", oids))

    def walk(self, base):
        """Walk a table column. Returns {index_suffix: value}."""
        base = base if base.startswith(".") else "." + base
        res = {}
        for oid, value in self._run("snmpbulkwalk", [base]):
            if oid.startswith(base + "."):
                res[oid[len(base) + 1:]] = value
        return res
