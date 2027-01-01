"""Small formatting helpers shared by all boards."""

try:
    from html import escape as _escape
except ImportError:  # pragma: no cover
    from cgi import escape as _escape


def esc(value):
    return _escape(u"%s" % value, quote=True)


def duration(seconds):
    """3725 -> '1h 2m'; 90000 -> '1d 1h'; 50 -> '50s'."""
    if seconds is None:
        return ""
    s = int(max(0, seconds))
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    if d:
        return "%dd %dh" % (d, h)
    if h:
        return "%dh %dm" % (h, m)
    if m:
        return "%dm" % m
    return "%ds" % s


def bits_per_second(bps):
    """Human readable network rate: '850 b/s', '12.3 Kb/s', '45.2 Mb/s', '1.05 Gb/s'."""
    if bps is None:
        return "-"
    for unit, scale in (("Gb/s", 1e9), ("Mb/s", 1e6), ("Kb/s", 1e3)):
        if bps >= scale:
            v = bps / scale
            return ("%.2f %s" if v < 10 and unit == "Gb/s" else "%.1f %s" if v < 100 else "%.0f %s") % (v, unit)
    return "%.0f b/s" % bps


def bytes_size(n):
    if n is None:
        return ""
    for unit, scale in (("TB", 2 ** 40), ("GB", 2 ** 30), ("MB", 2 ** 20), ("KB", 2 ** 10)):
        if n >= scale:
            v = float(n) / scale
            return ("%.1f %s" if v < 10 else "%.0f %s") % (v, unit)
    return "%d B" % n
