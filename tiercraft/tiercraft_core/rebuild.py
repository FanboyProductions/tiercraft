# SPDX-License-Identifier: GPL-2.0-or-later
"""The Rebuild pipeline's geometry (spec section 9, steps 4-11).

``compute`` turns the state of one page into panel shapes: every unmerged
segment becomes a W(theta) gutter ribbon, and each panel is its cells minus
the ribbons. ``rebuild`` adds collapse protection: if an edit would shrink a
panel below ``min_panel``, the moved handles are walked back to the furthest
position that still respects the minimum, and the artist is told.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from . import geometry as g
from . import lattice as L
from .lattice import TierCraftError

LINE_GUTTER_HALF = 1e-3  # half-width that keeps line-gutter panels apart (user units)


@dataclass
class PageResult:
    panels: Dict[str, g.Shape] = field(default_factory=dict)     # region id -> shape
    ribbons: Dict[str, g.Shape] = field(default_factory=dict)    # segment id -> ribbon
    centres: Dict[str, List[g.Point]] = field(default_factory=dict)
    line_gutters: List[str] = field(default_factory=list)
    collapsed: List[Tuple[str, str]] = field(default_factory=list)  # (region id, reason)


def _angle_between(a: List[g.Point], b: List[g.Point], at: g.Point) -> float:
    """Angle (radians, 0..pi/2) between two polylines near a point."""
    def direction(pts):
        best = min(range(len(pts) - 1),
                   key=lambda i: _dist_to_seg(at, pts[i], pts[i + 1]))
        (x0, y0), (x1, y1) = pts[best], pts[best + 1]
        d = math.hypot(x1 - x0, y1 - y0) or 1.0
        return ((x1 - x0) / d, (y1 - y0) / d)
    da, db = direction(a), direction(b)
    c = abs(da[0] * db[0] + da[1] * db[1])
    return math.acos(min(1.0, c))


def _dist_to_seg(p, a, b) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    d2 = dx * dx + dy * dy
    if d2 == 0:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / d2))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))


def _dist_to_polyline(p, pts) -> float:
    return min(_dist_to_seg(p, a, b) for a, b in zip(pts, pts[1:]))


def compute(state: dict, page_id: str, units) -> PageResult:
    topo = L.Topology(state, page_id, units.tolerance)
    bad = topo.bad_cells()
    res = PageResult()
    if bad:
        for key in bad:
            rid = L.region_of_cell(state, key) or key
            res.collapsed.append((rid, "no area left"))
        return res
    expected = {c for r in state["regions"].values() if r["page_id"] == page_id for c in r["cells"]}
    if expected != set(topo.cells):
        # a handle was dragged across another, so the panels' order changed
        for rid, reg in state["regions"].items():
            if reg["page_id"] == page_id and not set(reg["cells"]) <= set(topo.cells):
                res.collapsed.append((rid, "crossed by another handle"))
        if res.collapsed:
            return res
    segs = topo.segments()
    merged = L.merged_map(state)
    known = {s["id"] for s in state["segments"].values() if s["page_id"] == page_id}
    if {s["id"] for s in segs} != known:
        # handles moved enough to change which cells touch: carry state over
        L.sync_segments(state, page_id, segs, {k: k for k in topo.cells})
        merged = L.merged_map(state)
    x0, y0, x1, y1 = topo.block
    pad = max(units.w_v, units.w_h) * 2 + 10
    open_segs = [s for s in segs if not merged.get(s["id"])]
    for s in segs:
        res.centres[s["id"]] = s["centre"]
    def base_ribbon(seg, start=0.0, end=0.0):
        centre = seg["centre"]
        halves = g.segment_half_widths(centre, units.w_v, units.w_h)
        if max(halves) * 2 <= units.stroke:
            return g.ribbon(centre, 0, 0, LINE_GUTTER_HALF, start, end)
        return g.ribbon(centre, units.w_v, units.w_h, 0.0, start, end)

    def on_edge(p):
        return (p[0] <= x0 + 1e-6 or p[0] >= x1 - 1e-6 or p[1] <= y0 + 1e-6 or p[1] >= y1 - 1e-6)

    for s in open_segs:
        centre = s["centre"]
        if len(centre) < 2:
            continue
        halves = g.segment_half_widths(centre, units.w_v, units.w_h)
        if max(halves) * 2 <= units.stroke:
            res.line_gutters.append(s["id"])
        edge_ext = [pad if on_edge(centre[0]) else 0.0, pad if on_edge(centre[-1]) else 0.0]
        shape = g.as_shape(base_ribbon(s, *edge_ext))
        # Where this gutter ends on another cut, carry it across that cut's band
        # (its full W(theta) width, merged or not) so the corner is square, but
        # only while at least one gutter on that cut is still open there.
        for idx, end in ((0, centre[0]), (1, centre[-1])):
            if edge_ext[idx]:
                continue
            touching = [o for o in segs if o["cut_id"] != s["cut_id"] and len(o["centre"]) >= 2
                        and _dist_to_polyline(end, o["centre"]) <= units.tolerance * 4 + 1e-6]
            if not any(not merged.get(o["id"]) for o in touching):
                continue
            band = g.unite_all(g.as_shape(base_ribbon(o)) for o in touching)
            reach = max(max(g.segment_half_widths(o["centre"], units.w_v, units.w_h))
                        for o in touching) * 6 + 1.0
            longer = g.as_shape(base_ribbon(s, reach if idx == 0 else edge_ext[0],
                                            reach if idx == 1 else edge_ext[1]))
            shape = g.unite(shape, g.intersect(longer, band))
        res.ribbons[s["id"]] = shape
    ribbon_boxes = {sid: g.shape_bbox(r) for sid, r in res.ribbons.items()}
    for rid, reg in state["regions"].items():
        if reg["page_id"] != page_id:
            continue
        shape = g.unite_all(topo.cells[c] for c in reg["cells"])
        box = g.shape_bbox(shape)
        for sid, rib in res.ribbons.items():
            if g.bbox_overlap(box, ribbon_boxes[sid], 1e-6):
                shape = g.subtract(shape, rib)
        res.panels[rid] = shape
        reason = _too_small(shape, units)
        if reason:
            res.collapsed.append((rid, reason))
    return res


def _too_small(shape: g.Shape, units) -> Optional[str]:
    if not shape or g.shape_area(shape) <= 1e-9:
        return "no area left"
    if len(shape) > 1:
        return "split into pieces"
    outer = shape[0][0]
    x0, y0, x1, y1 = g.shape_bbox(shape)
    w = _span(outer, (y0 + y1) / 2, horizontal=True)
    h = _span(outer, (x0 + x1) / 2, horizontal=False)
    if w < units.min_w - 1e-6:
        return "narrower than the minimum panel width"
    if h < units.min_h - 1e-6:
        return "shorter than the minimum panel height"
    return None


def _span(ring, c, horizontal: bool) -> float:
    """Longest inside run of a scanline through the ring."""
    xs = []
    for (ax, ay), (bx, by) in zip(ring, ring[1:] + ring[:1]):
        if horizontal:
            if (ay <= c < by) or (by <= c < ay):
                xs.append(ax + (c - ay) * (bx - ax) / (by - ay))
        else:
            if (ax <= c < bx) or (bx <= c < ax):
                xs.append(ay + (c - ax) * (by - ay) / (bx - ax))
    xs.sort()
    return max((xs[i + 1] - xs[i] for i in range(0, len(xs) - 1, 2)), default=0.0)


# --------------------------------------------------------------------------
# Collapse protection (section 3.4)
# --------------------------------------------------------------------------


def _same_structure(a: List[list], b: List[list]) -> bool:
    return len(a) == len(b) and all(x[0] == y[0] and len(x) == len(y) for x, y in zip(a, b))


def _interpolate(a: List[list], b: List[list], t: float) -> List[list]:
    out = []
    for sa, sb in zip(a, b):
        seg = [sa[0]]
        for pa, pb in zip(sa[1:], sb[1:]):
            seg.append([pa[0] + (pb[0] - pa[0]) * t, pa[1] + (pb[1] - pa[1]) * t])
        out.append(seg)
    return out


def rebuild(state: dict, page_id: str, units) -> Tuple[dict, PageResult, List[str]]:
    """Run the geometry with collapse protection. Returns (state, result, report lines)."""
    state = copy.deepcopy(state)
    report: List[str] = []
    res = compute(state, page_id, units)
    if res.collapsed:
        cuts = [c for c in state["cuts"].values()
                if c["page_id"] == page_id and c.get("last_valid_path")
                and c["last_valid_path"] != c["path"]]
        if not cuts:
            names = ", ".join("%s (%s)" % r for r in res.collapsed)
            raise TierCraftError(
                "These panels are below the minimum size and no moved handle can be put back: "
                "%s. Nothing was changed. Check the gutter widths and min_panel in the "
                "project standards." % names)
        targets = {c["id"]: c["path"] for c in cuts}
        starts = {c["id"]: c["last_valid_path"] for c in cuts}
        interpolable = all(_same_structure(starts[k], targets[k]) for k in targets)

        def trial(t):
            st = copy.deepcopy(state)
            for k in targets:
                st["cuts"][k]["path"] = (_interpolate(starts[k], targets[k], t)
                                         if interpolable else (targets[k] if t >= 1 else starts[k]))
            r = compute(st, page_id, units)
            return st, r

        lo, hi = 0.0, 1.0
        best_state, best_res = trial(0.0)
        if best_res.collapsed:
            raise TierCraftError(
                "The layout was already below the minimum panel size before this edit "
                "(%s). Nothing was changed." % ", ".join(r for r, _ in best_res.collapsed))
        if interpolable:
            for _ in range(14):
                mid = (lo + hi) / 2
                st, r = trial(mid)
                if r.collapsed:
                    hi = mid
                else:
                    lo, best_state, best_res = mid, st, r
        names = ", ".join(sorted({r for r, _ in res.collapsed}))
        report.append(
            "Collapse protection: panel %s would have been %s. The moved handle was put back "
            "to the minimum size." % (names, res.collapsed[0][1]))
        state, res = best_state, best_res
    for c in state["cuts"].values():
        if c["page_id"] == page_id:
            c["last_valid_path"] = copy.deepcopy(c["path"])
            pts = L.cut_points(c, units.tolerance)
            c["curve_type"] = L.curve_type_of(c["path"])
            c["signed_angle_deg"] = g.signed_angle_deg(pts[0], pts[-1], c["kind"])
    state["composition"]["rebuild_hash"] = handles_hash(state)
    return state, res, report


def handles_hash(state: dict) -> str:
    data = json.dumps({cid: c["path"] for cid, c in sorted(state["cuts"].items())},
                      sort_keys=True)
    return hashlib.sha1(data.encode()).hexdigest()
