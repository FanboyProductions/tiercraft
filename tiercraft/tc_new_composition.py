#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""TierCraft > New Composition: one page, its margins, guides and panel block."""

import tiercraft_core.vendor_path  # noqa: F401
from tiercraft_core import lattice as L
from tiercraft_core import operations as O
from tiercraft_core import pages as P
from tiercraft_core import standards as S
from tiercraft_core.command import TierCraftCommand
from tiercraft_core.lattice import TierCraftError


class NewComposition(TierCraftCommand):
    needs_state = False

    def add_arguments(self, pars):
        pars.add_argument("--tab")
        pars.add_argument("--pages", type=int, default=1)
        pars.add_argument("--side", default="recto")
        pars.add_argument("--gutter_preset", default="western_modern")
        pars.add_argument("--reading_direction", default="LTR")
        pars.add_argument("--working_scale", type=float, default=1.5)
        pars.add_argument("--lay_tiers", type=inkex_bool, default=False)

    def load_standards(self, state):
        std = super().load_standards(state)
        self.from_file = self._standards_file_exists()
        if not self.from_file:
            std = S.apply_gutter_preset(std, self.options.gutter_preset)
            std["reading_direction"] = self.options.reading_direction
            std["working_scale"] = self.options.working_scale
            S.validate(std)
        return std

    def _standards_file_exists(self):
        import os
        path = self.document_path()
        return bool(path) and os.path.isfile(os.path.join(os.path.dirname(path), S.FILENAME))

    def apply(self, state):
        if state is not None:
            raise TierCraftError("This document already holds a TierCraft composition. "
                                 "Start a new document for a new composition. Nothing was changed.")
        if self.options.pages != 1:
            raise TierCraftError("Spreads and gatefolds arrive in Phase 3; Phase 1 builds one page. "
                                 "Nothing was changed.")
        std, u = self.std, self.units
        to_in = S.PX_PER[std["units"]] / 96.0
        page, m = std["page"], std["margins"]
        scale = float(std["working_scale"])
        w_in = (page["trim_width"] + 2 * page["bleed_margin"]) * to_in * scale
        h_in = (page["trim_height"] + 2 * page["bleed_margin"]) * to_in * scale
        box = P.set_single_page(self.svg, w_in, h_in)
        bleed = u.length(page["bleed_margin"])
        outer, inner = u.length(m["outer_edge"]), u.length(m["inner_binding"])
        left, right = (inner, outer) if self.options.side == "recto" else (outer, inner)
        block = (box[0] + bleed + left, box[1] + bleed + u.length(m["top"]),
                 box[2] - bleed - right, box[3] - bleed - u.length(m["bottom"]))
        state = L.new_state(std["reading_direction"])
        state["standards"] = std
        pid = L.add_page(state, block, side=self.options.side)
        if self.options.lay_tiers:
            for k in range(1, u.tiers):
                y = block[1] + (block[3] - block[1]) * k / u.tiers
                state, _ = O.add_tier_at(state, pid, y, u, False, False)
        self.notes = ["New composition: one %s page, %s." % (
            self.options.side, "standards from project_standards.json" if self.from_file
            else "gutter preset %s" % self.options.gutter_preset)]
        return state


def inkex_bool(value):
    return str(value).lower() in ("true", "1", "yes")


if __name__ == "__main__":
    NewComposition().run()
