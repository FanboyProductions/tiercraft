#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""TierCraft > Unmerge Segment (spec section 3.3)."""

import tiercraft_core.vendor_path  # noqa: F401
from tiercraft_core import operations as O
from tiercraft_core import svgdoc as D
from tiercraft_core.command import TierCraftCommand
from tiercraft_core.lattice import TierCraftError


class Unmerge(TierCraftCommand):
    def apply(self, state):
        sids = D.selected_segments(self.svg, self.svg.selection)
        if not sids:
            raise TierCraftError("Select one or more merged segment markers (the white dots on "
                                 "Scaffold_Handles), then run Unmerge. Nothing was changed.")
        return O.unmerge(state, sids, self.units)


if __name__ == "__main__":
    Unmerge().run()
