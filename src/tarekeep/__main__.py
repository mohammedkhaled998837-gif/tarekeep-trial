"""Run the command line as a module: ``python -m tarekeep``.

The installed console script and the module path are two doors into the same
command line, and a repository can pass every test through one of them while the
other is broken. This is the module door, and ``tests/test_entrypoint.py`` drives
both so a difference between them is a failing build.
"""

from __future__ import annotations

import sys

from tarekeep.cli.main import entrypoint

if __name__ == "__main__":
    sys.exit(entrypoint())
