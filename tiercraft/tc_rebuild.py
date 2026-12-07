#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""TierCraft > Rebuild Panels (spec section 9)."""

import tiercraft_core.vendor_path  # noqa: F401
from tiercraft_core.command import TierCraftCommand


class Rebuild(TierCraftCommand):
    def apply(self, state):
        return state


if __name__ == "__main__":
    Rebuild().run()
