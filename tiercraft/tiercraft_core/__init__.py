# SPDX-License-Identifier: GPL-2.0-or-later
"""TierCraft core: the parametric tier lattice behind the Inkscape commands.

The modules here are pure Python. Only ``svgdoc.py`` imports inkex, so the
lattice, rules and geometry can be tested without Inkscape.
"""

__version__ = "0.1.0"
STATE_VERSION = 1
