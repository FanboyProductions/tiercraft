# SPDX-License-Identifier: GPL-2.0-or-later
"""The tier lattice: the TierCraft state and its topology (spec sections 3 and 8.2).

The state is a plain dict that round-trips through JSON in the SVG metadata.
It holds pages, tiers, cuts (tier spines and dividers), segments and regions.

Geometry is derived, never stored as truth: every Rebuild recomputes

* **cells** - the faces cut out of a page's panel block by every cut,
  ignoring merges. A cell is keyed by its tier and its four bounding cuts, so
  its key survives handle edits;
* **segments** - the piece of one cut between two neighbouring cells. Merge
  state lives on segments;
* **regions** (panels) - cells joined through merged segments.

Region identity is kept across edits by mapping old cells to new ones
(``descend``) and through the ``merged`` record each region carries, so
Unmerge restores the exact IDs (section 3.3).
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
from typing import Dict, List, Optional, Sequence, Tuple

from . import STATE_VERSION
from . import geometry as g

EDGE_LEFT = "edge:left"
EDGE_RIGHT = "edge:right"
EDGE_TOP = "edge:top"
EDGE_BOTTOM = "edge:bottom"


class TierCraftError(Exception):
    """A refusal or an invalid state. The command stops and changes nothing."""


# --------------------------------------------------------------------------
# State construction and serialisation
# --------------------------------------------------------------------------


def new_state(reading_direction: str = "LTR") -> dict:
    return {
        "version": STATE_VERSION,
        "composition": {"page_ids": [], "reading_direction": reading_direction,
                        "rebuild_hash": ""},
        "standards": {},
        "pages": {},
        "tiers": {},
        "cuts": {},
        "segments": {},
        "regions": {},
        "counters": {"page": 0, "tier": 0, "cut": 0, "region": 0},
    }


def next_id(state: dict, kind: str) -> str:
    state["counters"][kind] = state["counters"].get(kind, 0) + 1
    prefix = {"page": "P", "tier": "T", "cut": "C", "region": "R"}[kind]
    return "%s%d" % (prefix, state["counters"][kind])


def dumps(state: dict) -> str:
    return json.dumps(state, sort_keys=True, separators=(",", ":"))


def loads(text: str) -> dict:
    state = json.loads(text)
    version = state.get("version", 0)
    if version > STATE_VERSION:
        raise TierCraftError(
            "This file was made by a newer TierCraft (state version %d; this TierCraft "
            "reads up to %d). Nothing was changed. Please update TierCraft." % (version, STATE_VERSION))
    return state


def add_page(state: dict, block: Tuple[float, float, float, float], side: str = "recto",
             inkscape_page_id: str = "") -> str:
    pid = next_id(state, "page")
    tid = next_id(state, "tier")
    rid = next_id(state, "region")
    state["pages"][pid] = {
        "id": pid, "inkscape_page_id": inkscape_page_id, "side": side,
        "block": list(block), "tier_ids": [tid],
        "tier_question_answered": False, "tier_answer": None, "free_tier_id": None,
    }
    state["tiers"][tid] = {"id": tid, "page_id": pid, "top": None, "bottom": None,
                           "is_free": False, "horizontal_cut_count": 0}
    state["composition"]["page_ids"].append(pid)
    key = cell_key(tid, EDGE_LEFT, EDGE_RIGHT, EDGE_TOP, EDGE_BOTTOM)
    state["regions"][rid] = new_region(rid, pid, [key])
    return pid


def new_region(rid: str, pid: str, cells: List[str]) -> dict:
    return {"id": rid, "page_id": pid, "cells": sorted(cells), "merged": [],
            "border_mode": "full", "open_sides": [], "line_weight": None}


def cell_key(tier_id: str, left: str, right: str, top: str, bottom: str) -> str:
    return "|".join((tier_id, left, right, top, bottom))


def segment_id(cut_id: str, cell_a: str, cell_b: str) -> str:
    h = hashlib.sha1(("%s#%s#%s" % (cut_id, cell_a, cell_b)).encode()).hexdigest()[:10]
    return "S%s" % h


# --------------------------------------------------------------------------
# Cut geometry
# --------------------------------------------------------------------------


def cut_points(cut: dict, tolerance: float) -> List[g.Point]:
    """Sampled centreline of a cut, oriented left-to-right (horizontal) or
    top-to-bottom (vertical)."""
    pts = g.sample_segments([tuple(_tup(s)) for s in cut["path"]], tolerance)
    if len(pts) < 2:
        raise TierCraftError("Cut %s has fewer than two points." % cut["id"])
    if cut["kind"] == "horizontal" and pts[0][0] > pts[-1][0]:
        pts.reverse()
    if cut["kind"] == "vertical" and pts[0][1] > pts[-1][1]:
        pts.reverse()
    return pts


def _tup(seg):
    """JSON stores tuples as lists; turn ["L", [x, y]] back into ("L", (x, y))."""
    return [seg[0]] + [tuple(p) for p in seg[1:]]


def path_from_points(pts: Sequence[g.Point]) -> List[list]:
    return [["M", list(pts[0])]] + [["L", list(p)] for p in pts[1:]]


def curve_type_of(path: List[list]) -> str:
    ops = [s[0] for s in path]
    if "C" in ops:
        return "bezier"
    if len(ops) > 2:
        return "polyline"
    return "line"


# --------------------------------------------------------------------------
# Topology: tiers, columns and cells
# --------------------------------------------------------------------------


class Topology:
    """Cells, segments and regions of one page, computed from the state."""

    def __init__(self, state: dict, page_id: str, tolerance: float):
        self.state = state
        self.page_id = page_id
        self.page = state["pages"][page_id]
        self.tol = tolerance
        self.block = tuple(self.page["block"])
        self.pts: Dict[str, List[g.Point]] = {}
        for cid, cut in state["cuts"].items():
            if cut["page_id"] == page_id:
                self.pts[cid] = cut_points(cut, tolerance)
        self.cells: Dict[str, g.Shape] = {}
        self.cell_tier: Dict[str, str] = {}
        self.columns: Dict[str, List[str]] = {}       # tier -> boundary ids
        self.column_cells: Dict[Tuple[str, int], List[str]] = {}
        self._build_cells()

    # -- boundaries -------------------------------------------------------

    def tier_bounds(self, tid: str) -> Tuple[str, str]:
        t = self.state["tiers"][tid]
        return (t["top"] or EDGE_TOP, t["bottom"] or EDGE_BOTTOM)

    def boundary_points(self, bid: str) -> Optional[List[g.Point]]:
        if bid.startswith("edge:"):
            return None
        return self.pts[bid]

    def _half(self, bid: str, side: str) -> Optional[g.Shape]:
        pts = self.boundary_points(bid)
        if pts is None:
            return None
        return g.as_shape(g.side_polygon(pts, side, self.block))

    def tier_band(self, tid: str) -> g.Shape:
        x0, y0, x1, y1 = self.block
        band = g.as_shape(g.rect(x0, y0, x1, y1))
        top, bottom = self.tier_bounds(tid)
        for bid, side in ((top, "below"), (bottom, "above")):
            half = self._half(bid, side)
            if half is not None:
                band = g.intersect(band, half)
        return band

    def tier_mid_y(self, tid: str, x: float) -> float:
        x0, y0, x1, y1 = self.block
        top, bottom = self.tier_bounds(tid)
        ty = y0 if top == EDGE_TOP else g.y_at_x(self.pts[top], x)
        by = y1 if bottom == EDGE_BOTTOM else g.y_at_x(self.pts[bottom], x)
        return (ty + by) / 2

    def dividers(self, tid: str, kind: str) -> List[str]:
        return [cid for cid, c in self.state["cuts"].items()
                if c["page_id"] == self.page_id and c["role"] == "divider"
                and c["tier_id"] == tid and c["kind"] == kind]

    def column_bounds(self, tid: str) -> List[str]:
        x0, y0, x1, y1 = self.block
        mid_x = (x0 + x1) / 2
        my = self.tier_mid_y(tid, mid_x)
        verticals = sorted(self.dividers(tid, "vertical"),
                           key=lambda c: (g.x_at_y(self.pts[c], my), c))
        return [EDGE_LEFT] + verticals + [EDGE_RIGHT]

    def x_of_bound(self, bid: str, y: float) -> float:
        x0, y0, x1, y1 = self.block
        if bid == EDGE_LEFT:
            return x0
        if bid == EDGE_RIGHT:
            return x1
        return g.x_at_y(self.pts[bid], y)

    def splits_covering(self, tid: str, bounds: List[str], col: int) -> List[str]:
        out = []
        for cid in self.dividers(tid, "horizontal"):
            span = self.state["cuts"][cid]["span"]
            try:
                li, ri = bounds.index(span[0]), bounds.index(span[1])
            except ValueError:
                raise TierCraftError("Split %s refers to a boundary that no longer exists." % cid)
            if li <= col and col + 1 <= ri:
                out.append(cid)
        return out

    def _build_cells(self):
        for tid in self.page["tier_ids"]:
            band = self.tier_band(tid)
            bounds = self.column_bounds(tid)
            self.columns[tid] = bounds
            top, bottom = self.tier_bounds(tid)
            for col in range(len(bounds) - 1):
                left, right = bounds[col], bounds[col + 1]
                strip = band
                for bid, side in ((left, "right"), (right, "left")):
                    half = self._half(bid, side)
                    if half is not None:
                        strip = g.intersect(strip, half)
                my = self.tier_mid_y(tid, (self.x_of_bound(left, 0) + self.x_of_bound(right, 0)) / 2)
                cx = (self.x_of_bound(left, my) + self.x_of_bound(right, my)) / 2
                splits = sorted(self.splits_covering(tid, bounds, col),
                                key=lambda c: (g.y_at_x(self.pts[c], cx), c))
                rows = [top] + splits + [bottom]
                keys = []
                for r in range(len(rows) - 1):
                    upper, lower = rows[r], rows[r + 1]
                    cell = strip
                    if upper in splits:
                        cell = g.intersect(cell, self._half(upper, "below"))
                    if lower in splits:
                        cell = g.intersect(cell, self._half(lower, "above"))
                    key = cell_key(tid, left, right, upper, lower)
                    self.cells[key] = cell
                    self.cell_tier[key] = tid
                    keys.append(key)
                self.column_cells[(tid, col)] = keys

    # -- validation ---------------------------------------------------------

    def bad_cells(self) -> List[str]:
        """Cells that are empty or fall apart: crossed or collapsed handles."""
        return [k for k, s in self.cells.items()
                if len(s) != 1 or g.shape_area(s) <= 1e-9]

    # -- segments -----------------------------------------------------------

    def segments(self) -> List[dict]:
        """Every piece of a cut that separates two cells, with its centreline."""
        out: List[dict] = []
        tiers = self.page["tier_ids"]
        x0, y0, x1, y1 = self.block
        # tier spines: bottom-row cells above against top-row cells below
        for i in range(len(tiers) - 1):
            upper, lower = tiers[i], tiers[i + 1]
            spine = self.state["tiers"][upper]["bottom"]
            spts = self.pts[spine]
            above = [self.column_cells[(upper, c)][-1] for c in range(len(self.columns[upper]) - 1)]
            below = [self.column_cells[(lower, c)][0] for c in range(len(self.columns[lower]) - 1)]
            a_iv = [self._x_interval_on(spts, k) for k in above]
            b_iv = [self._x_interval_on(spts, k) for k in below]
            for ka, (a0, a1) in zip(above, a_iv):
                for kb, (b0, b1) in zip(below, b_iv):
                    lo, hi = max(a0, b0), min(a1, b1)
                    if hi - lo > 1e-6:
                        out.append(self._segment(spine, ka, kb, _clip_x(spts, lo, hi)))
        for tid in tiers:
            bounds = self.columns[tid]
            # vertical dividers
            for col in range(1, len(bounds) - 1):
                vid = bounds[col]
                vpts = self.pts[vid]
                left = self.column_cells[(tid, col - 1)]
                right = self.column_cells[(tid, col)]
                l_iv = [self._y_interval_on(vpts, k) for k in left]
                r_iv = [self._y_interval_on(vpts, k) for k in right]
                for ka, (a0, a1) in zip(left, l_iv):
                    for kb, (b0, b1) in zip(right, r_iv):
                        lo, hi = max(a0, b0), min(a1, b1)
                        if hi - lo > 1e-6:
                            out.append(self._segment(vid, ka, kb, _clip_y(vpts, lo, hi)))
            # horizontal splits: one segment per covered column
            for col in range(len(bounds) - 1):
                keys = self.column_cells[(tid, col)]
                for r in range(len(keys) - 1):
                    ka, kb = keys[r], keys[r + 1]
                    hid = ka.split("|")[4]
                    hpts = self.pts[hid]
                    lx0, lx1 = self._x_interval_on(hpts, ka)
                    out.append(self._segment(hid, ka, kb, _clip_x(hpts, lx0, lx1)))
        return out

    def _segment(self, cut_id: str, ka: str, kb: str, centre: List[g.Point]) -> dict:
        sid = segment_id(cut_id, ka, kb)
        return {"id": sid, "cut_id": cut_id, "cells": [ka, kb], "centre": centre}

    def _x_interval_on(self, pts, key) -> Tuple[float, float]:
        """x extent of a cell's column where it meets a mostly horizontal curve."""
        tid, left, right = key.split("|")[:3]
        xs = []
        for bid in (left, right):
            if bid.startswith("edge:"):
                xs.append(self.block[0] if bid == EDGE_LEFT else self.block[2])
            else:
                hit = _crossing(self.pts[bid], pts)
                xs.append(hit[0] if hit else g.x_at_y(self.pts[bid], g.y_at_x(pts, self.x_of_bound(bid, 0))))
        return (min(xs), max(xs))

    def _y_interval_on(self, pts, key) -> Tuple[float, float]:
        """y extent of a cell where it meets a mostly vertical curve."""
        tid, left, right, top, bottom = key.split("|")
        ys = []
        for bid, edge_y in ((top, self.block[1]), (bottom, self.block[3])):
            if bid.startswith("edge:"):
                ys.append(edge_y)
            else:
                hit = _crossing(pts, self.pts[bid])
                ys.append(hit[1] if hit else g.y_at_x(self.pts[bid], g.x_at_y(pts, edge_y)))
        return (min(ys), max(ys))


def _crossing(a: Sequence[g.Point], b: Sequence[g.Point]) -> Optional[g.Point]:
    """Where polyline a meets polyline b, extending both ends generously."""
    ea = g.extend_polyline(a, 1e5, 1e5)
    eb = g.extend_polyline(b, 1e5, 1e5)
    hits = g.polyline_intersections(ea, eb)
    if not hits:
        return None
    return hits[len(hits) // 2][1]


def _clip_x(pts: Sequence[g.Point], lo: float, hi: float) -> List[g.Point]:
    line = g.extend_polyline(pts, 1e5, 1e5)
    out = [(lo, g.y_at_x(line, lo))]
    out += [p for p in line if lo < p[0] < hi]
    out.append((hi, g.y_at_x(line, hi)))
    return g.dedupe(out)


def _clip_y(pts: Sequence[g.Point], lo: float, hi: float) -> List[g.Point]:
    line = g.extend_polyline(pts, 1e5, 1e5)
    out = [(g.x_at_y(line, lo), lo)]
    out += [p for p in line if lo < p[1] < hi]
    out.append((g.x_at_y(line, hi), hi))
    return g.dedupe(out)


# --------------------------------------------------------------------------
# Regions
# --------------------------------------------------------------------------


def interior_point(shape: g.Shape) -> g.Point:
    """A point safely inside the (largest part of the) shape."""
    outer, holes = max(shape, key=lambda p: abs(g.ring_area(p[0])))
    ys = sorted(p[1] for p in outer)
    y = (ys[0] + ys[-1]) / 2
    xs = []
    ring = outer
    for (ax, ay), (bx, by) in zip(ring, ring[1:] + ring[:1]):
        if (ay <= y < by) or (by <= y < ay):
            xs.append(ax + (y - ay) * (bx - ax) / (by - ay))
    xs.sort()
    if len(xs) >= 2:
        best = max(range(0, len(xs) - 1, 2), key=lambda i: xs[i + 1] - xs[i])
        return ((xs[best] + xs[best + 1]) / 2, y)
    return outer[0]


def point_in_shape(pt: g.Point, shape: g.Shape) -> bool:
    def inside(ring):
        x, y = pt
        c = False
        for (ax, ay), (bx, by) in zip(ring, ring[1:] + ring[:1]):
            if (ay > y) != (by > y):
                if x < ax + (y - ay) * (bx - ax) / (by - ay):
                    c = not c
        return c
    for outer, holes in shape:
        if inside(outer) and not any(inside(h) for h in holes):
            return True
    return False


def descend(old_cells: Dict[str, g.Shape], new_cells: Dict[str, g.Shape]) -> Dict[str, str]:
    """Map each new cell key to the old cell that contains it."""
    mapping = {}
    for key, shape in new_cells.items():
        if key in old_cells:
            mapping[key] = key
            continue
        if not shape:
            continue
        p = interior_point(shape)
        for okey, oshape in old_cells.items():
            if point_in_shape(p, oshape):
                mapping[key] = okey
                break
    return mapping


def components(cells: Sequence[str], segments: Sequence[dict], merged: Dict[str, bool]) -> List[List[str]]:
    parent = {c: c for c in cells}

    def find(c):
        while parent[c] != c:
            parent[c] = parent[parent[c]]
            c = parent[c]
        return c

    for seg in segments:
        if merged.get(seg["id"]):
            a, b = seg["cells"]
            if a in parent and b in parent:
                parent[find(a)] = find(b)
    groups: Dict[str, List[str]] = {}
    for c in cells:
        groups.setdefault(find(c), []).append(c)
    return [sorted(v) for v in groups.values()]


def _region_number(rid: str) -> int:
    try:
        return int(rid[1:])
    except ValueError:
        return 10 ** 9


def assign_regions(state: dict, page_id: str, comps: List[List[str]],
                   ancestry: Dict[str, str], order: Optional[Dict[str, tuple]] = None,
                   keep_first: Optional[str] = None) -> None:
    """Re-key the page's regions to the new components, keeping IDs stable.

    * ``ancestry`` maps each current cell to the cell it came from (identity
      for unchanged cells);
    * ``order`` gives each current cell a reading-order sort key, so when a
      cut splits a panel the first part (top, then left) keeps the ID;
    * ``keep_first`` names the region that keeps its ID when several fuse
      (the panel a merge started from); otherwise the oldest ID is kept.

    A part split off by Unmerge gets back the ID it had before the merge,
    with its own border settings (section 3.3).
    """
    order = order or {}
    old = {rid: r for rid, r in state["regions"].items() if r["page_id"] == page_id}

    def owned(cells):
        s = set(cells)
        return frozenset(c for c, a in ancestry.items() if a in s)

    claims = {rid: owned(r["cells"]) for rid, r in old.items()}
    records = {}  # id -> merged record, from every old region
    for r in old.values():
        for rec in r["merged"]:
            records[rec["id"]] = rec
    rec_claims = {rid: owned(rec["cells"]) for rid, rec in records.items()}
    home = {rid: claims[rid] - frozenset().union(*[rec_claims[x["id"]] for x in old[rid]["merged"]])
            for rid in old}

    def comp_key(comp):
        return min(order.get(c, (0, 0, c)) for c in comp)

    used = set()
    result: Dict[str, dict] = {}
    for comp in sorted(comps, key=comp_key):
        cs = frozenset(comp)
        candidates = [rid for rid in old if claims[rid] & cs]
        rid = None
        attrs = None
        # 1. an Unmerge gives a part back the ID it had before its merge
        for xid, xc in rec_claims.items():
            if xc == cs and xid not in used:
                rid, attrs = xid, records[xid]
                break
        # 2. otherwise the panel the merge started from, else the oldest ID
        #    whose own (home) cells are in this part
        if rid is None:
            ranked = sorted(candidates, key=lambda r: (r != keep_first, not (home[r] & cs),
                                                       _region_number(r)))
            for cand in ranked:
                if cand not in used and (home[cand] & cs or keep_first == cand):
                    rid, attrs = cand, old[cand]
                    break
        if rid is None:
            rid = next_id(state, "region")
            attrs = None
        reg = new_region(rid, page_id, comp)
        if attrs is not None:
            for k in ("border_mode", "open_sides", "line_weight"):
                if k in attrs:
                    reg[k] = copy.deepcopy(attrs[k])
        # merged records: every other old ID now wholly inside this part
        merged = []
        for other in sorted(set(candidates) | {x for x in records if rec_claims[x] <= cs},
                            key=_region_number):
            if other == rid:
                continue
            oc = claims.get(other, rec_claims.get(other))
            if oc and oc <= cs:
                src = old.get(other) or records[other]
                merged.append({"id": other, "cells": sorted(src["cells"]),
                               "border_mode": src.get("border_mode", "full"),
                               "open_sides": src.get("open_sides", []),
                               "line_weight": src.get("line_weight")})
        # store record cells in current keys so later edits map them again
        for rec in merged:
            rec["cells"] = sorted(rec_claims.get(rec["id"]) or claims.get(rec["id"]) or [])
        reg["merged"] = merged
        used.add(rid)
        result[rid] = reg
    for r in list(state["regions"]):
        if state["regions"][r]["page_id"] == page_id:
            del state["regions"][r]
    state["regions"].update(result)


def region_of_cell(state: dict, cell: str) -> Optional[str]:
    for rid, r in state["regions"].items():
        if cell in r["cells"]:
            return rid
    return None


def merged_map(state: dict) -> Dict[str, bool]:
    return {sid: bool(s.get("merged")) for sid, s in state["segments"].items()}


def sync_segments(state: dict, page_id: str, segs: List[dict], ancestry: Dict[str, str],
                  cut_alias: Optional[Dict[str, str]] = None) -> None:
    """Store the page's current segments, inheriting merge state and edge
    offsets from the segments they came from (section 3.2)."""
    cut_alias = cut_alias or {}
    old = {sid: s for sid, s in state["segments"].items() if s.get("page_id") == page_id}
    by_parent: Dict[Tuple[str, str, str], dict] = {}
    for s in old.values():
        by_parent[(s["cut_id"], s["cells"][0], s["cells"][1])] = s
    new: Dict[str, dict] = {}
    for seg in segs:
        rec = old.get(seg["id"])
        if rec is None:
            ca, cb = seg["cells"]
            parent = by_parent.get((cut_alias.get(seg["cut_id"], seg["cut_id"]),
                                    ancestry.get(ca, ca), ancestry.get(cb, cb)))
            rec = {"merged": parent["merged"] if parent else False,
                   "edge_offset_a": parent["edge_offset_a"] if parent else 0.0,
                   "edge_offset_b": parent["edge_offset_b"] if parent else 0.0}
        new[seg["id"]] = {"id": seg["id"], "page_id": page_id, "cut_id": seg["cut_id"],
                          "cells": list(seg["cells"]), "merged": rec["merged"],
                          "edge_offset_a": rec["edge_offset_a"],
                          "edge_offset_b": rec["edge_offset_b"]}
    for sid in list(state["segments"]):
        if state["segments"][sid].get("page_id") == page_id:
            del state["segments"][sid]
    state["segments"].update(new)
