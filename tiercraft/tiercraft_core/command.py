# SPDX-License-Identifier: GPL-2.0-or-later
"""Shared base for every TierCraft command: load, rebuild, write (spec section 9).

A refusal raises ``TierCraftError``; the base turns it into
``inkex.AbortExtension`` so Inkscape keeps the document unchanged.
"""

from __future__ import annotations

import os
from typing import List, Optional

import inkex

from . import lattice as L
from . import rebuild as RB
from . import standards as S
from . import svgdoc as D
from .lattice import TierCraftError


class TierCraftCommand(inkex.EffectExtension):
    """Subclasses implement ``apply(state)`` and return the new state."""

    needs_state = True

    def effect(self):
        try:
            state = D.read_state(self.svg)
            D.check_not_stripped(self.svg, state)
            if state is None and self.needs_state:
                raise TierCraftError(
                    "This document has no TierCraft composition yet. Run TierCraft > New "
                    "Composition first. Nothing was changed.")
            self.std = self.load_standards(state)
            self.units = S.Units(self.std)
            if state is not None:
                D.read_handles(self.svg, state)
            state = self.apply(state)
            if state is not None:
                self.rebuild_and_write(state)
        except (TierCraftError, S.StandardsError) as exc:
            raise inkex.AbortExtension(str(exc))

    def load_standards(self, state: Optional[dict]) -> dict:
        path = self.document_path()
        directory = os.path.dirname(path) if path else None
        return S.load(directory, (state or {}).get("standards") or None)

    def page_id(self, state: dict) -> str:
        return state["composition"]["page_ids"][0]

    def rebuild_and_write(self, state: dict) -> None:
        layers = D.ensure_layers(self.svg)
        report: List[str] = []
        centres = {}
        for pid in state["composition"]["page_ids"]:
            state, res, rep = RB.rebuild(state, pid, self.units)
            report.extend(rep)
            D.write_panels(self.svg, state, layers, res.panels, self.units.stroke, self.std)
            centres.update(res.centres)
            D.write_guides(self.svg, tuple(state["pages"][pid]["block"]))
        D.draw_handles(self.svg, state, layers, centres)
        D.write_state(self.svg, state)
        for line in report + getattr(self, "notes", []):
            self.msg(line)

    def apply(self, state):  # pragma: no cover - implemented by each command
        raise NotImplementedError
