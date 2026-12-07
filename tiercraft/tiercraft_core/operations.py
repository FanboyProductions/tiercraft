# SPDX-License-Identifier: GPL-2.0-or-later
"""Edits to the lattice: cuts, tiers, merges (spec sections 3.1-3.3).

Every operation works on a copy of the state and returns it, so a refusal
leaves the caller's state, and the document, untouched.
"""

from __future__ import annotations

import copy
from typing import Dict, List, Optional, Sequence, Tuple

from . import geometry as g
from . import lattice as L
from . import rules
from .lattice import TierCraftError


def _order(topo: L.Topology) -> Dict[str, tuple]:
    out = {}
    for key, shape in topo.cells.items():
        if shape:
            x, y = L.interior_point(shape)
            out[key] = (round(y, 3), round(x, 3), key)
    return out


def refresh(state: dict, page_id: str, tol: float, before: Optional[L.Topology] = None,
            cut_alias: Optional[Dict[str, str]] = None, keep_first: Optional[str] = None) -> L.Topology:
    """Recompute cells and segments after an edit and carry identities over."""
    topo = L.Topology(state, page_id, tol)
    bad = topo.bad_cells()
    if bad:
        raise TierCraftError(
            "That edit would leave a panel with no area (%s). Nothing was changed."
            % ", ".join(sorted(bad)[:3]))
    if before is None:
        ancestry = {k: k for k in topo.cells}
    else:
        ancestry = L.descend(before.cells, topo.cells)
    segs = topo.segments()
    L.sync_segments(state, page_id, segs, ancestry, cut_alias)
    comps = L.components(list(topo.cells), segs, L.merged_map(state))
    L.assign_regions(state, page_id, comps, ancestry, _order(topo), keep_first)
    return topo


# --------------------------------------------------------------------------
# Cuts
# --------------------------------------------------------------------------


def classify_kind(pts: Sequence[g.Point]) -> str:
    dx = abs(pts[-1][0] - pts[0][0])
    dy = abs(pts[-1][1] - pts[0][1])
    return "horizontal" if dx >= dy else "vertical"


def tier_at(topo: L.Topology, pt: g.Point) -> str:
    for tid in topo.page["tier_ids"]:
        if L.point_in_shape(pt, topo.tier_band(tid)):
            return tid
    # outside every band (on a gutter line): nearest band by its middle
    return min(topo.page["tier_ids"], key=lambda t: abs(topo.tier_mid_y(t, pt[0]) - pt[1]))


def column_at(topo: L.Topology, tid: str, x: float, y: float) -> int:
    bounds = topo.column_bounds(tid)
    for i in range(len(bounds) - 1):
        if topo.x_of_bound(bounds[i], y) <= x <= topo.x_of_bound(bounds[i + 1], y):
            return i
    return 0 if x < topo.x_of_bound(bounds[0], y) else len(bounds) - 2


def is_full_width(pts: Sequence[g.Point], block, tol: float) -> bool:
    xs = [p[0] for p in pts]
    return min(xs) <= block[0] + tol and max(xs) >= block[2] - tol


def add_cut(state: dict, page_id: str, path: List[list], units, kind: Optional[str] = None,
            tier_choice: Optional[str] = None, confirm1: bool = False,
            confirm2: bool = False, force_split: bool = False) -> Tuple[dict, str, str]:
    """Add a cut drawn by the artist. Returns (new state, cut id, message)."""
    state = copy.deepcopy(state)
    tol = units.tolerance
    before = L.Topology(state, page_id, tol)
    pts = g.sample_segments([tuple(L._tup(s)) for s in path], tol)
    if len(pts) < 2:
        raise TierCraftError("The drawn cut needs at least two points. Nothing was changed.")
    kind = kind or classify_kind(pts)
    page = state["pages"][page_id]
    block = tuple(page["block"])
    mid = g.point_at_length(pts, g.polyline_length(pts) / 2)
    tid = tier_at(before, mid)
    message = ""
    if kind == "vertical":
        cid = _new_cut(state, page_id, "vertical", "divider", path, tid)
    else:
        n = len(page["tier_ids"])
        full = is_full_width(pts, block, max(units.snap, (block[2] - block[0]) * 0.02))
        answered = page["tier_question_answered"]
        make_spine = False
        if force_split:
            pass
        elif not answered and n < units.tiers and full:
            make_spine = True
        elif not answered and n >= units.tiers:
            if tier_choice in (None, "", "none"):
                raise TierCraftError(rules.TIER_CHOICE_NEEDED)
            if tier_choice == "additional":
                rules.check_above_standard(n, units.tiers, confirm1, confirm2)
                make_spine = True
            elif tier_choice == "free":
                raise TierCraftError(
                    "The free full-width tier arrives in Phase 2 of TierCraft. Choose "
                    "\"Split inside a tier\" or \"Additional full tier\" for now. Nothing was changed.")
            page["tier_question_answered"] = True
            page["tier_answer"] = tier_choice
            message = "Tier question answered: %s. It will not be asked again on this page." % {
                "additional": "additional full tier", "split": "split inside a tier"}.get(tier_choice, tier_choice)
        if make_spine:
            cid = _insert_spine(state, page_id, path, pts, tid, before)
        else:
            cid = _add_split(state, page_id, path, pts, tid, before)
    state, _ = _finish(state, page_id, before, tol, state.pop("_alias", None))
    return state, cid, message


def _new_cut(state, page_id, kind, role, path, tier_id=None, span=None) -> str:
    cid = L.next_id(state, "cut")
    pts = g.sample_segments([tuple(L._tup(s)) for s in path], 1.0)
    state["cuts"][cid] = {
        "id": cid, "page_id": page_id, "kind": kind, "role": role, "tier_id": tier_id,
        "span": span, "path": [list(map(_listify, s)) for s in path],
        "last_valid_path": None, "curve_type": L.curve_type_of(path),
        "signed_angle_deg": g.signed_angle_deg(pts[0], pts[-1], kind),
    }
    return cid


def _listify(v):
    return list(v) if isinstance(v, tuple) else v


def _add_split(state, page_id, path, pts, tid, before) -> str:
    tier = state["tiers"][tid]
    rules.check_third_cut(tier["horizontal_cut_count"])
    xs = [p[0] for p in pts]
    y = sum(p[1] for p in pts) / len(pts)
    block = state["pages"][page_id]["block"]
    x_start = max(min(xs), block[0] + 1e-6)
    x_end = min(max(xs), block[2] - 1e-6)
    bounds = before.column_bounds(tid)
    c0 = column_at(before, tid, x_start, y)
    c1 = column_at(before, tid, x_end, y)
    span = [bounds[c0], bounds[c1 + 1]]
    cid = _new_cut(state, page_id, "horizontal", "divider", path, tid, span)
    tier["horizontal_cut_count"] += 1
    return cid


def _insert_spine(state, page_id, path, pts, tid, before) -> str:
    """A new tier gutter dividing tier ``tid``: the upper part keeps the tier's
    ID, the lower part becomes a new tier. Vertical dividers crossing the new
    gutter are split into one divider per tier."""
    page = state["pages"][page_id]
    tier = state["tiers"][tid]
    cid = _new_cut(state, page_id, "horizontal", "spine", path)
    new_tid = L.next_id(state, "tier")
    state["tiers"][new_tid] = {"id": new_tid, "page_id": page_id, "top": cid,
                              "bottom": tier["bottom"], "is_free": False,
                              "horizontal_cut_count": 0}
    tier["bottom"] = cid
    idx = page["tier_ids"].index(tid)
    page["tier_ids"].insert(idx + 1, new_tid)
    spine_pts = g.sample_segments([tuple(L._tup(s)) for s in path], 1e9)
    alias = {}
    # vertical dividers: copy into the lower tier, both trimmed at the new gutter
    for vid in list(before.dividers(tid, "vertical")):
        vpts = before.pts[vid]
        hit = L._crossing(vpts, spine_pts)
        if hit is None:
            continue
        upper = [p for p in vpts if p[1] < hit[1]] + [hit]
        lower = [hit] + [p for p in vpts if p[1] > hit[1]]
        if len(upper) < 2:
            upper = [(hit[0], hit[1] - 1), hit]
        if len(lower) < 2:
            lower = [hit, (hit[0], hit[1] + 1)]
        state["cuts"][vid]["path"] = L.path_from_points(upper)
        nid = _new_cut(state, page_id, "vertical", "divider", L.path_from_points(lower), new_tid)
        alias[nid] = vid
    # horizontal splits: move those below the new gutter into the lower tier
    for hid in list(before.dividers(tid, "horizontal")):
        hpts = before.pts[hid]
        mx = (hpts[0][0] + hpts[-1][0]) / 2
        my = g.y_at_x(hpts, mx)
        if my > g.y_at_x(spine_pts, mx):
            cut = state["cuts"][hid]
            cut["tier_id"] = new_tid
            cut["span"] = [_alias_back(b, alias) for b in cut["span"]]
            tier["horizontal_cut_count"] -= 1
            state["tiers"][new_tid]["horizontal_cut_count"] += 1
    state["_alias"] = alias
    return cid


def _alias_back(bound: str, alias: Dict[str, str]) -> str:
    for new, old in alias.items():
        if old == bound:
            return new
    return bound


def _finish(state, page_id, before, tol, alias=None, keep_first=None):
    topo = refresh(state, page_id, tol, before, alias, keep_first)
    return state, topo


def add_tier_at(state: dict, page_id: str, y: float, units, confirm1: bool, confirm2: bool):
    """Add Tier with a position: a straight full-width tier gutter at height y."""
    page = state["pages"][page_id]
    block = page["block"]
    if not block[1] < y < block[3]:
        raise TierCraftError("The tier gutter position must lie inside the panel block. Nothing was changed.")
    rules.check_above_standard(len(page["tier_ids"]), units.tiers, confirm1, confirm2)
    path = [["M", [block[0] - 1, y]], ["L", [block[2] + 1, y]]]
    state = copy.deepcopy(state)
    before = L.Topology(state, page_id, units.tolerance)
    tid = tier_at(before, (block[0] + (block[2] - block[0]) / 2, y))
    cid = _insert_spine(state, page_id, path, [(block[0] - 1, y), (block[2] + 1, y)], tid, before)
    state, _ = _finish(state, page_id, before, units.tolerance, state.pop("_alias", None))
    return state, cid


def split_panel(state: dict, page_id: str, region_id: str, direction: str, parts: int, units):
    """Split Panel: divide one panel into K equal parts (section 3.2)."""
    if parts < 2:
        raise TierCraftError("Parts must be 2 or more. Nothing was changed.")
    topo = L.Topology(state, page_id, units.tolerance)
    reg = state["regions"][region_id]
    shape = g.unite_all(topo.cells[c] for c in reg["cells"])
    x0, y0, x1, y1 = g.shape_bbox(shape)
    if direction == "horizontal":
        tiers = {topo.cell_tier[c] for c in reg["cells"]}
        if len(tiers) != 1:
            raise TierCraftError("Split Panel works on a panel inside one tier. Nothing was changed.")
        tid = tiers.pop()
        room = rules.MAX_HORIZONTAL_CUTS_PER_TIER - state["tiers"][tid]["horizontal_cut_count"]
        if parts - 1 > room:
            raise TierCraftError(rules.THIRD_CUT_MESSAGE)
    for k in range(1, parts):
        if direction == "vertical":
            x = x0 + (x1 - x0) * k / parts
            path = [["M", [x, y0 + 1e-3]], ["L", [x, y1 - 1e-3]]]
        else:
            y = y0 + (y1 - y0) * k / parts
            path = [["M", [x0 + 1e-3, y]], ["L", [x1 - 1e-3, y]]]
        state, _, _ = add_cut(state, page_id, path, units, kind=direction, force_split=True)
    return state


def grid(state: dict, page_id: str, rows: int, cols: int, units, confirm1=False, confirm2=False):
    """R x C grid on a fresh page: R tiers of C panels."""
    page = state["pages"][page_id]
    if len(page["tier_ids"]) != 1 or any(c["page_id"] == page_id for c in state["cuts"].values()):
        raise TierCraftError("Grid works on a fresh page block with no cuts yet. Nothing was changed.")
    x0, y0, x1, y1 = page["block"]
    for r in range(1, rows):
        y = y0 + (y1 - y0) * r / rows
        state, _ = add_tier_at(state, page_id, y, units, confirm1, confirm2)
    if cols > 1:
        topo = L.Topology(state, page_id, units.tolerance)
        for tid in list(state["pages"][page_id]["tier_ids"]):
            rid = L.region_of_cell(state, topo.column_cells[(tid, 0)][0])
            state = split_panel(state, page_id, rid, "vertical", cols, units)
            topo = L.Topology(state, page_id, units.tolerance)
    return state


# --------------------------------------------------------------------------
# Merge and Unmerge (section 3.3)
# --------------------------------------------------------------------------


def merge(state: dict, segment_ids: Sequence[str], units, up_middle_ok: bool = False) -> Tuple[dict, List[str]]:
    """Merge Segment. Idempotent: merging a merged segment changes nothing."""
    state = copy.deepcopy(state)
    notes = []
    for sid in segment_ids:
        seg = state["segments"].get(sid)
        if seg is None:
            raise TierCraftError("Segment %s is not in the lattice; run Rebuild Panels. Nothing was changed." % sid)
        if seg["merged"]:
            notes.append("%s was already merged." % sid)
            continue
        page_id = seg["page_id"]
        topo = L.Topology(state, page_id, units.tolerance)
        cut = state["cuts"][seg["cut_id"]]
        after = L.merged_map(state)
        after[sid] = True
        if cut["role"] == "spine":
            segs = [dict(s) for s in state["segments"].values() if s["page_id"] == page_id]
            comps = L.components(list(topo.cells), segs, after)
            kind = rules.classify_spine_merge(topo, state, seg, after, comps)
            if kind == "partial":
                raise TierCraftError(rules.PARTIAL_MERGE_MESSAGE)
            if kind == "up_the_middle":
                if units.merge_rule == "hard":
                    raise TierCraftError(rules.MERGE_UP_MIDDLE_HARD)
                if not up_middle_ok:
                    raise TierCraftError(rules.MERGE_UP_MIDDLE_WARNING)
                notes.append("Merged up the middle, as confirmed.")
        first = L.region_of_cell(state, seg["cells"][0])
        seg["merged"] = True
        refresh(state, page_id, units.tolerance, None, None, keep_first=first)
    return state, notes


def unmerge(state: dict, segment_ids: Sequence[str], units) -> dict:
    """Unmerge Segment: restores the exact gutter and both region IDs."""
    state = copy.deepcopy(state)
    for sid in segment_ids:
        seg = state["segments"].get(sid)
        if seg is None:
            raise TierCraftError("Segment %s is not in the lattice; run Rebuild Panels. Nothing was changed." % sid)
        if not seg["merged"]:
            continue
        seg["merged"] = False
        refresh(state, seg["page_id"], units.tolerance)
    return state
