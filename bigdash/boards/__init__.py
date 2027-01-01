"""Boards are the pages BIG DASH can show.

Each board lives in its own module in this folder, subclasses Board, and is
listed in REGISTRY below. The web server handles the page shell (header,
clock, auto-refresh, local-network checks); a board only has to:

  * keep its own data fresh (start/stop a background poller if needed),
  * return a JSON-safe snapshot() for /api/<slug>.json,
  * render() an HTML fragment for the page body,
  * give a one-line summary() for the header.

Only "network" exists today. Plumbing, electricity and asset boards are
planned: see "Adding a board" in README.md and _template.py.
"""


class Board(object):
    slug = ""          # used in URLs and in config ([server] boards = ...)
    title = ""         # shown in the header

    def __init__(self, config, demo=False):
        self.config = config
        self.demo = demo

    def start(self):
        """Start background work. Called once when the server starts."""

    def stop(self):
        """Stop background work. Called once on shutdown."""

    def snapshot(self):
        """Current data as plain dicts/lists/numbers/strings."""
        return {}

    def summary(self):
        """(text, level) for the header. level: 'ok', 'warn' or 'bad'."""
        return ("", "ok")

    def render(self, options):
        """HTML fragment for the board body. options: dict of URL query values."""
        return ""


def registry():
    # Imported here so a broken future board cannot stop the others loading.
    from bigdash.boards.network import NetworkBoard
    boards = [NetworkBoard]
    # Add future boards here, e.g.:
    #   from bigdash.boards.plumbing import PlumbingBoard
    #   boards.append(PlumbingBoard)
    return dict((b.slug, b) for b in boards)
