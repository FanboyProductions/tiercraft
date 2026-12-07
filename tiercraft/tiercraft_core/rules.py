# SPDX-License-Identifier: GPL-2.0-or-later
"""The few rules that keep the tier structure sound (spec sections 3.1-3.3, 3.6).

TierCraft refuses only two things - a third horizontal cut in a tier, and a
partial merge - and warns on two: merging up the middle, and a tier above the
project's standard count. Everything else is the artist's call.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from .lattice import TierCraftError

MAX_HORIZONTAL_CUTS_PER_TIER = 2

THIRD_CUT_MESSAGE = (
    "Refused: a tier takes at most two horizontal cuts, making three stacked panels "
    "(\"two per tier\"). This tier already has two. Nothing was changed.\n"
    "To go further, either use Add Tier to start a new tier, or concatenate panels "
    "vertically across tiers with Merge.")

PARTIAL_MERGE_MESSAGE = (
    "Refused: this is a partial merge. A panel in this tier is split horizontally, and "
    "only one of its stacked panels would be merged into the neighbouring tier, which "
    "breaks the tier structure. Nothing was changed.\n"
    "To get the same look, either concatenate the whole column (merge the stacked "
    "panels first, then merge across the tier gutter), or use an overlapping pop panel "
    "with its halo off.")

MERGE_UP_MIDDLE_WARNING = (
    "Warning: this merges up the middle. Middle panels would be concatenated across "
    "tiers while the panels on both their left and right stay in separate tiers, which "
    "readers often misread. Nothing was changed.\n"
    "To go ahead anyway, tick \"Merge up the middle anyway\" and run Merge again.")

MERGE_UP_MIDDLE_HARD = (
    "Refused: this merges up the middle (middle panels concatenated across tiers while "
    "the panels on both sides stay in separate tiers), and this project sets "
    "rules.merge_up_the_middle to \"hard\". Nothing was changed.")


def above_standard_message(n: int) -> str:
    return (
        "This page already has the project's standard number of tiers. Adding tier %d "
        "breaks the tier rhythm that keeps a book readable: readers learn the page grid "
        "from the first pages and stumble when it changes. Nothing was changed.\n"
        "If you really mean it, tick both \"Add a tier above the project standard\" and "
        "\"I am really sure I want an Nth tier on this page\", then run again." % n)


TIER_CHOICE_NEEDED = (
    "This page has reached the project's standard tier count, so TierCraft needs to "
    "know once what this horizontal cut is for. Choose a Tier choice in the dialog "
    "(Additional full tier, Free full-width tier, or Split inside a tier) and run again. "
    "Nothing was changed.")


def check_third_cut(count: int) -> None:
    if count >= MAX_HORIZONTAL_CUTS_PER_TIER:
        raise TierCraftError(THIRD_CUT_MESSAGE)


def check_above_standard(current_tiers: int, standard: int, confirm1: bool, confirm2: bool) -> None:
    if current_tiers >= standard and not (confirm1 and confirm2):
        raise TierCraftError(above_standard_message(current_tiers + 1))


def classify_spine_merge(topo, state: dict, segment: dict, after_merged: Dict[str, bool],
                         comps: List[List[str]]) -> str:
    """Classify a merge across a tier gutter.

    Returns "concatenation", "partial" or "up_the_middle".
    """
    a, b = segment["cells"]
    comp = next(c for c in comps if a in c)
    cs = set(comp)
    # Partial merge: in every tier the merged panel touches, it must hold whole
    # columns of that tier (every stacked cell of each column it enters).
    tiers = {topo.cell_tier[c] for c in comp}
    if len(tiers) > 1:
        for (tid, col), keys in topo.column_cells.items():
            if tid in tiers:
                inside = [k in cs for k in keys]
                if any(inside) and not all(inside):
                    return "partial"
    # Merge up the middle: along this tier gutter, the merged run has unmerged
    # gutter segments immediately on both its left and its right.
    spine = segment["cut_id"]
    along = [s for s in state["segments"].values()
             if s["cut_id"] == spine and s.get("page_id") == segment.get("page_id")]
    along.sort(key=lambda s: _seg_x(topo, s))
    run = [i for i, s in enumerate(along)
           if after_merged.get(s["id"]) and s["cells"][0] in cs]
    if run:
        lo, hi = min(run), max(run)
        left_open = lo > 0 and not after_merged.get(along[lo - 1]["id"])
        right_open = hi < len(along) - 1 and not after_merged.get(along[hi + 1]["id"])
        if left_open and right_open:
            return "up_the_middle"
    return "concatenation"


def _seg_x(topo, seg) -> float:
    """Middle of the overlap of the segment's two cells, along x."""
    spans = []
    for key in seg["cells"]:
        shape = topo.cells.get(key)
        if not shape:
            return 0.0
        xs = [p[0] for p in shape[0][0]]
        spans.append((min(xs), max(xs)))
    lo = max(spans[0][0], spans[1][0])
    hi = min(spans[0][1], spans[1][1])
    return (lo + hi) / 2
