"""The group every printed page hangs off.

The letters live in two modules - the ones a customer takes away and the ones the yard works
from - and both hang their verbs off this one group, so `tarekeep letters` stays one place no
matter how many pages are added.
"""

from __future__ import annotations

import click


@click.group()
def letters() -> None:
    """Printed pages for customers and for the yard."""
