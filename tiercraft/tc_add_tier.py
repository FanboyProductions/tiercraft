#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""TierCraft > Add Tier (spec sections 3.1 and 3.6)."""

import tiercraft_core.vendor_path  # noqa: F401
from tiercraft_core import operations as O
from tiercraft_core import svgdoc as D
from tiercraft_core.command import TierCraftCommand
from tiercraft_core.lattice import TierCraftError


def _bool(value):
    return str(value).lower() in ("true", "1", "yes")


class AddTier(TierCraftCommand):
    def add_arguments(self, pars):
        pars.add_argument("--position", type=float, default=0.0)
        pars.add_argument("--confirm_above", type=_bool, default=False)
        pars.add_argument("--confirm_sure", type=_bool, default=False)

    def apply(self, state):
        pid = self.page_id(state)
        drawn = [e for e in self.svg.selection.values() if e.get("data-tc-cut-id") is None
                 and e.get("data-tc-segment-id") is None and e.get("data-tc-region-id") is None]
        if drawn:
            cmds = D.path_commands(drawn[0])
            ys = [p[1] for c in cmds for p in c[1:]]
            y = sum(ys) / len(ys)
            drawn[0].getparent().remove(drawn[0])
        elif self.options.position > 0:
            y = self.units.length(self.options.position)
        else:
            raise TierCraftError(
                "Add Tier needs a position: select a horizontal line you drew, or enter the Tier "
                "gutter position. TierCraft never picks the position itself. Nothing was changed.")
        state, _ = O.add_tier_at(state, pid, y, self.units, self.options.confirm_above,
                                 self.options.confirm_sure)
        return state


if __name__ == "__main__":
    AddTier().run()
