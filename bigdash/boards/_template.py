"""Copy this file to start a new board (e.g. plumbing.py). Not loaded by default.

Steps:
  1. cp _template.py plumbing.py and rename the class, slug and title.
  2. Register it in registry() in bigdash/boards/__init__.py.
  3. Add its slug to [server] boards = network, plumbing in config.ini.
  4. Optional settings go in a [plumbing] section; read them from
     self.config.sections.get("plumbing", {}).
  5. Keep it read-only and local: read sensors, never switch things.
"""

import threading

from bigdash.boards import Board
from bigdash.fmt import esc


class TemplateBoard(Board):
    slug = "template"
    title = "Template"

    def __init__(self, config, demo=False):
        Board.__init__(self, config, demo)
        self.settings = config.sections.get(self.slug, {})
        self.lock = threading.Lock()
        self.values = {"example": 42}

    def snapshot(self):
        with self.lock:
            return dict(self.values)

    def summary(self):
        return ("all normal", "ok")

    def render(self, options):
        v = self.snapshot()
        return ('<div class="cards"><div class="card c1"><div class="in">'
                '<div class="name">Example</div><div class="big">%s</div>'
                '</div></div></div>' % esc(v["example"]))
