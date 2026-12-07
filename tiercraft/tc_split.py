#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""TierCraft > Cut / Split Panel / Grid (spec sections 3.1 and 3.2)."""

import tiercraft_core.vendor_path  # noqa: F401
from tiercraft_core import operations as O
from tiercraft_core import svgdoc as D
from tiercraft_core.command import TierCraftCommand
from tiercraft_core.lattice import TierCraftError


def _bool(value):
    return str(value).lower() in ("true", "1", "yes")


class Split(TierCraftCommand):
    def add_arguments(self, pars):
        pars.add_argument("--mode", default="cut")
        pars.add_argument("--kind", default="auto")
        pars.add_argument("--tier_choice", default="none")
        pars.add_argument("--confirm_above", type=_bool, default=False)
        pars.add_argument("--confirm_sure", type=_bool, default=False)
        pars.add_argument("--direction", default="vertical")
        pars.add_argument("--parts", type=int, default=2)
        pars.add_argument("--rows", type=int, default=3)
        pars.add_argument("--cols", type=int, default=3)

    def apply(self, state):
        pid = self.page_id(state)
        mode = self.options.mode
        if mode == "cut":
            drawn = [e for e in self.svg.selection.values()
                     if e.get("data-tc-cut-id") is None and e.get("data-tc-segment-id") is None
                     and e.get("data-tc-region-id") is None and e.TAG in ("path", "line", "polyline")]
            if not drawn:
                raise TierCraftError("Select a line or path you drew across the panels, then run Cut. "
                                     "Nothing was changed.")
            notes = []
            for elem in drawn:
                kind = None if self.options.kind == "auto" else self.options.kind
                state, cid, msg = O.add_cut(state, pid, D.path_commands(elem), self.units, kind,
                                            self.options.tier_choice, self.options.confirm_above,
                                            self.options.confirm_sure)
                elem.getparent().remove(elem)
                if msg:
                    notes.append(msg)
            self.notes = notes
            return state
        if mode == "split":
            rid = D.selected_region(self.svg.selection)
            if rid is None:
                raise TierCraftError("Select one panel (its border), then run Split Panel. Nothing was changed.")
            return O.split_panel(state, pid, rid, self.options.direction, self.options.parts, self.units)
        if mode == "grid":
            return O.grid(state, pid, self.options.rows, self.options.cols, self.units,
                          self.options.confirm_above, self.options.confirm_sure)
        raise TierCraftError("Unknown mode %r." % mode)


if __name__ == "__main__":
    Split().run()
