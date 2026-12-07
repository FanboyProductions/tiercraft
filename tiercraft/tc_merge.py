#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""TierCraft > Merge Segment (spec section 3.3)."""

import tiercraft_core.vendor_path  # noqa: F401
from tiercraft_core import operations as O
from tiercraft_core import svgdoc as D
from tiercraft_core.command import TierCraftCommand
from tiercraft_core.lattice import TierCraftError


def _bool(value):
    return str(value).lower() in ("true", "1", "yes")


class Merge(TierCraftCommand):
    def add_arguments(self, pars):
        pars.add_argument("--up_middle_ok", type=_bool, default=False)

    def apply(self, state):
        sids = D.selected_segments(self.svg, self.svg.selection)
        if not sids:
            raise TierCraftError("Select one or more gutter segment markers (the green dots on "
                                 "Scaffold_Handles), then run Merge. Nothing was changed.")
        state, self.notes = O.merge(state, sids, self.units, self.options.up_middle_ok)
        return state


if __name__ == "__main__":
    Merge().run()
