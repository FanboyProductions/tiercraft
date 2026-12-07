# SPDX-License-Identifier: GPL-2.0-or-later
"""Put TierCraft's vendored pure-Python libraries first on ``sys.path``.

Each extension run is its own Python process, so this affects only TierCraft
and never the artist's own Python installation (spec section 7.2).
"""

import os
import sys

VENDOR_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor")
if VENDOR_DIR not in sys.path:
    sys.path.insert(0, VENDOR_DIR)
